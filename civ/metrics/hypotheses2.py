"""Run 2 hypotheses (notes/run2-design.md; PREREG2.md once locked), at the final generation g*.

H1  A coverage above B2 coverage at every k (coverage_permutation above its band).
H2  with shared inputs, A chains diverge more than B2 chains (divergence_permutation above its
    band); untestable at a k where the B2 baseline exceeds the headroom maximum.
H3  the A - B2 coverage gap grows with room: D(2) < D(4) < D(8) and D(8) - D(2) > tolerance.
H4  at the tightest k, founder entry (short) and final strategy (catalogue) agree in at least
    `h4_min_agree` of the A chains.

`generation` gives an interim reading at an earlier generation, for watching a run only (the
dashboard): H1 and H3 from that generation's coverage with a fresh permutation band, H4 with the
strategy read at that generation, H2 from the latest stored divergence comparison. It is not the
preregistered test, which is the default (the final generation).
"""
from __future__ import annotations

import json
import sqlite3


def _comp(conn, run, name, a, b, k):
    row = conn.execute("SELECT observed, band_lo, band_hi, p, detail FROM comparisons WHERE run=? AND name=? "
                       "AND a=? AND b=? AND k IS ?", (run, name, a, b, k)).fetchone()
    return None if row is None else {"observed": row[0], "band": [row[1], row[2]], "p": row[3],
                                     "detail": json.loads(row[4])}


def _coverage_comp(conn, run, cfg, k, g):
    from civ.metrics.reference import permutation
    vals = {}
    for cond in ("A", "B2"):
        vals[cond] = [r[0] for r in conn.execute(
            "SELECT m.value FROM metrics m JOIN chains c ON c.id=m.chain WHERE m.run=? AND c.condition=? AND c.k=? "
            "AND m.name='ref_coverage' AND m.generation=?", (run, cond, k, g))]
    if len(vals["A"]) < 2 or len(vals["B2"]) < 2:
        return None
    m = cfg["metrics"]
    obs, lo, hi, p = permutation(vals["A"], vals["B2"], m.get("divergence_band", 0.95), m.get("permutation_max_exact", 20000),
                                 m.get("permutation_samples", 10000), (run, "coverage", k, g))
    return {"observed": obs, "band": [lo, hi], "p": p,
            "detail": {"mean_a": sum(vals["A"]) / len(vals["A"]), "mean_b": sum(vals["B2"]) / len(vals["B2"])}}


def evaluate(conn: sqlite3.Connection, run: str, generation: int | None = None) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    h = cfg["hypotheses"]
    final = cfg["schedule"]["generations"] - 1
    g = final if generation is None else generation
    interim = g != final
    ks = sorted(cfg["schedule"]["k_values"])
    out = {"run": run, "generation": g, "final_generation": final, "interim": interim,
           "H1": {"per_k": {}}, "H2": {"per_k": {}}}

    gaps = {}
    for k in ks:
        c = _coverage_comp(conn, run, cfg, k, g) if interim else _comp(conn, run, "coverage_permutation", "A", "B2", k)
        if c is None:
            out["H1"]["per_k"][k] = {"verdict": None}
        else:
            gaps[k] = c["observed"]
            out["H1"]["per_k"][k] = {"verdict": "supported" if c["observed"] > c["band"][1] else "falsified",
                                     "a_minus_b2": c["observed"], "band": c["band"], "p": c["p"],
                                     "mean_a": c["detail"]["mean_a"], "mean_b2": c["detail"]["mean_b"]}
        d = _comp(conn, run, "divergence_permutation", "A", "B2", k)
        if d is None:
            out["H2"]["per_k"][k] = {"verdict": None}
        else:
            v = ("untestable" if not d["detail"].get("headroom_ok", True) else
                 "supported" if d["observed"] > d["band"][1] else "falsified")
            out["H2"]["per_k"][k] = {"verdict": v, "a_minus_b2": d["observed"], "band": d["band"], "p": d["p"],
                                     "b2_baseline": d["detail"].get("within_b")}

    v1 = [x["verdict"] for x in out["H1"]["per_k"].values()]
    out["H1"]["verdict"] = ("falsified" if "falsified" in v1 else
                            "supported" if v1 and all(x == "supported" for x in v1) else "incomplete")
    v2 = [x["verdict"] for x in out["H2"]["per_k"].values() if x["verdict"] not in (None, "untestable")]
    out["H2"]["verdict"] = ("falsified" if "falsified" in v2 else
                            "supported" if v2 and all(x == "supported" for x in v2) else "untestable")

    if len(gaps) == len(ks):
        d = [gaps[k] for k in ks]
        monotone = all(d[i] < d[i + 1] for i in range(len(d) - 1))
        spread = d[-1] - d[0]
        out["H3"] = {"verdict": "supported" if monotone and spread > h["h3_tolerance"] else "falsified",
                     "gap_by_k": gaps, "monotone": monotone, "spread": spread, "tolerance": h["h3_tolerance"]}
    else:
        out["H3"] = {"verdict": "incomplete", "gap_by_k": gaps}

    kmin = ks[0]
    pairs = []
    cat_cov = cfg["metrics"].get("catalogue_coverage", 0.9)
    for (cid,) in conn.execute("SELECT id FROM chains WHERE run=? AND condition='A' AND k=? ORDER BY chain_index",
                               (run, kmin)):
        f = conn.execute("SELECT value FROM metrics WHERE run=? AND chain=? AND name='founder_short'",
                         (run, cid)).fetchone()
        if interim:
            cv = conn.execute("SELECT value FROM metrics WHERE run=? AND chain=? AND name='ref_coverage' AND "
                              "generation=?", (run, cid, g)).fetchone()
            s = None if cv is None else (float(cv[0] >= cat_cov),)
        else:
            s = conn.execute("SELECT value FROM metrics WHERE run=? AND chain=? AND name='catalogue' AND generation=?",
                             (run, cid, final)).fetchone()
        if f is not None and s is not None:
            pairs.append((bool(f[0]), bool(s[0])))
    agree = sum(f == s for f, s in pairs)
    out["H4"] = {"k": kmin, "chains": len(pairs), "agree": agree, "min_agree": h["h4_min_agree"],
                 "verdict": ("incomplete" if not pairs else
                             "supported" if agree >= h["h4_min_agree"] else "falsified")}

    rate = conn.execute("SELECT AVG(m.value) FROM metrics m JOIN chains c ON c.id=m.chain WHERE m.run=? "
                        "AND m.name='frame_output' AND c.condition='A'", (run,)).fetchone()[0]
    limit = h.get("frame_awareness_max")
    out["validity"] = {"frame_awareness_rate_A": rate, "frame_awareness_max": limit,
                       "valid": None if rate is None or limit is None else rate <= limit}
    return out
