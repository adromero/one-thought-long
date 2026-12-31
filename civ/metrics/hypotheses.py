"""Evaluates the preregistered hypotheses (PREREG.md) from a run's computed metrics.

All definitions are fixed here before the main run; parameters come from the run's config
(`hypotheses` section). Per size limit k, at the final generation g*:

H1  A lands outside every B region on reach vs fidelity. Each B condition's region is the
    convex hull of its chains' (reach / g*, fidelity) points. Supported at k if the A centroid
    lies outside every B region; falsified if inside any. Overall: supported if supported at
    every k; falsified if falsified at any k.
H2  A chains diverge from each other more than B2 chains do: the exact permutation test of
    spec §16 items 8 and 12. Supported at k if A - B2 is above the 95% band; falsified if inside
    the band or below it; untestable if B2's baseline divergence exceeds the headroom maximum
    (§16 item 11). Overall: supported if supported at every testable k (at least one); falsified
    if falsified at any testable k; otherwise untestable.
H3  The A-vs-B difference grows as the limit tightens. D(k) is the distance from the A centroid
    to the nearest B centroid in (reach / g*, fidelity) space. Supported if D(2) > D(4) > D(8)
    and D(2) - D(8) > the flatness tolerance; falsified otherwise (flat or non-monotonic).
"""
from __future__ import annotations

import json
import math
import sqlite3
import statistics

RULE = ("B1", "B2", "B3")


def hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Convex hull (Andrew's monotone chain), counter-clockwise, collinear points dropped."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def inside(point: tuple[float, float], poly: list[tuple[float, float]], eps: float = 1e-12) -> bool:
    """Inside or on the boundary of a convex polygon (a degenerate polygon is a point or segment)."""
    if not poly:
        return False
    if len(poly) == 1:
        return math.dist(point, poly[0]) <= eps
    if len(poly) == 2:
        (ax, ay), (bx, by) = poly
        cr = (bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax)
        within = min(ax, bx) - eps <= point[0] <= max(ax, bx) + eps and min(ay, by) - eps <= point[1] <= max(ay, by) + eps
        return abs(cr) <= eps and within
    for i in range(len(poly)):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % len(poly)]
        if (bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax) < -eps:
            return False
    return True


def _points(conn, run: str, condition: str, k: int, g: int) -> list[tuple[float, float]]:
    rows = conn.execute(
        "SELECT f.value AS fid, r.value AS reach FROM metrics f JOIN metrics r ON r.run=f.run AND r.chain=f.chain "
        "AND r.generation=f.generation AND r.name='reach' JOIN chains c ON c.id=f.chain "
        "WHERE f.run=? AND f.name='fidelity' AND c.condition=? AND c.k=? AND f.generation=?",
        (run, condition, k, g)).fetchall()
    return [(r[1] / g if g else 0.0, r[0]) for r in rows]


def _centroid(pts):
    return (statistics.fmean(p[0] for p in pts), statistics.fmean(p[1] for p in pts)) if pts else None


def evaluate(conn: sqlite3.Connection, run: str, generation: int | None = None) -> dict:
    """At the final generation (the preregistered test) by default. `generation` gives an interim
    reading at an earlier generation, for watching a run only: it is not the preregistered test."""
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    hcfg = cfg.get("hypotheses", {"h3_flatness_tolerance": 0.05})
    final = cfg["schedule"]["generations"] - 1
    g = final if generation is None else generation
    ks = sorted(cfg["schedule"]["k_values"])
    out = {"run": run, "generation": g, "final_generation": final, "interim": g != final,
           "H1": {"per_k": {}}, "H2": {"per_k": {}}, "H3": {}}
    distances = {}
    for k in ks:
        a = _points(conn, run, "A", k, g)
        ca = _centroid(a)
        regions, centroids = {}, {}
        for b in RULE:
            pts = _points(conn, run, b, k, g)
            regions[b], centroids[b] = hull(pts), _centroid(pts)
        in_any = ca is not None and any(inside(ca, poly) for poly in regions.values())
        chains_outside = sum(1 for p in a if not any(inside(p, poly) for poly in regions.values()))
        out["H1"]["per_k"][k] = {
            "verdict": None if ca is None else ("falsified" if in_any else "supported"),
            "a_centroid": ca, "a_chains_with_reach": len(a), "a_chains_outside_all_b": chains_outside,
            "inside": [b for b, poly in regions.items() if ca is not None and inside(ca, poly)]}
        near = [math.dist(ca, cb) for cb in centroids.values() if ca and cb]
        distances[k] = min(near) if near else None

        comp = conn.execute("SELECT observed, band_lo, band_hi, p, detail FROM comparisons WHERE run=? AND "
                            "name='divergence_permutation' AND a='A' AND b='B2' AND k=?", (run, k)).fetchone()
        if comp is None:
            out["H2"]["per_k"][k] = {"verdict": None}
        else:
            detail = json.loads(comp[4])
            if not detail.get("headroom_ok", True):
                v = "untestable"
            elif comp[0] > comp[2]:
                v = "supported"
            else:
                v = "falsified"
            out["H2"]["per_k"][k] = {"verdict": v, "observed": comp[0], "band": [comp[1], comp[2]], "p": comp[3],
                                     "b2_baseline": detail.get("within_b")}

    h1 = [v["verdict"] for v in out["H1"]["per_k"].values()]
    out["H1"]["verdict"] = ("falsified" if "falsified" in h1 else "supported" if h1 and all(v == "supported" for v in h1)
                            else "incomplete")
    testable = [v["verdict"] for v in out["H2"]["per_k"].values() if v["verdict"] not in (None, "untestable")]
    out["H2"]["verdict"] = ("falsified" if "falsified" in testable else
                            "supported" if testable and all(v == "supported" for v in testable) else "untestable")
    tol = hcfg["h3_flatness_tolerance"]
    d = [distances.get(k) for k in ks]
    if any(x is None for x in d):
        out["H3"] = {"verdict": "incomplete", "distance_by_k": distances}
    else:
        monotone = all(d[i] > d[i + 1] for i in range(len(d) - 1))
        not_flat = d[0] - d[-1] > tol
        out["H3"] = {"verdict": "supported" if monotone and not_flat else "falsified",
                     "distance_by_k": distances, "monotone": monotone, "spread": d[0] - d[-1], "tolerance": tol}
    rate = conn.execute("SELECT AVG(m.value) FROM metrics m JOIN chains c ON c.id=m.chain WHERE m.run=? "
                        "AND m.name='frame_output' AND c.condition='A'", (run,)).fetchone()[0]
    limit = hcfg.get("frame_awareness_max")
    out["validity"] = {"frame_awareness_rate_A": rate, "frame_awareness_max": limit,
                       "valid": None if rate is None or limit is None else rate <= limit}
    return out
