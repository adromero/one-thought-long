"""Run 3C hypotheses (PREREG3C.md): run 2's design on OpenAI Codex, compared with Claude's run 2.

Texts: an A life's contribution (its reply with pasted tool results removed, plus the line versions it
wrote: civ/metrics/contribution.py); a B2 life's cleaned reply (B lives cannot write to the file).
Embedded with a local model (`analysis.embed_model`), cosine distance. Late window: `analysis.late`.
Permutation tests use `analysis.permutations` samples and seed `analysis.seed`. Distances are computed
once and reused across permutations.

C1  per k: mean final-generation coverage of A chains minus B2 chains (reference.py's
    coverage_permutation) above its 95% band. Supported if above at every k.
C2  per k: each chain's mean distance to the other chains of its condition grows from generation 0 to
    the late window; statistic = mean growth of A chains minus mean growth of B2 chains; null = condition
    labels permuted among the k's chains. Supported at k if above the null's 97.5th percentile; C2 holds
    if supported at every k.
C3  per k, two-sided: Codex A chains against Claude's run-2 A chains at the same k (same words at every
    generation). Statistic = mean distance between a Codex and a Claude chain minus mean distance between
    two Codex chains, late window; null = model labels permuted in the pooled chains. "model pulls harder"
    if above the band, "input pulls harder" if below, otherwise "no difference". Reported as found.
"""
from __future__ import annotations

import itertools
import json
import random
import sqlite3
import statistics as st

from civ.metrics.contribution import clean_reply, contribution


def _cos(a, b) -> float:
    return 1.0 - sum(x * y for x, y in zip(a, b))


def texts_of(conn: sqlite3.Connection, run: str, condition: str, k: int) -> dict[tuple[int, int], str]:
    """{(chain_id, generation): text} for done lives of a condition and size limit."""
    out = {}
    for lid, cid, g, o in conn.execute("SELECT l.id, c.id, l.generation, l.output FROM lives l JOIN chains c ON c.id=l.chain "
                                       "WHERE l.run=? AND l.status='done' AND c.condition=? AND c.k=?", (run, condition, k)):
        out[(cid, g)] = (contribution(conn, lid, o) if condition == "A" else clean_reply(o)) or " "
    return out


def _band(null: list[float]) -> tuple[float, float]:
    null = sorted(null)
    n = len(null) - 1
    return null[int(0.025 * n)], null[int(0.975 * n)]


def evaluate(conn: sqlite3.Connection, run: str, embed=None, compare_conn: sqlite3.Connection | None = None) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    a, h = cfg.get("analysis", {}), cfg.get("hypotheses", {})
    late = list(range(*a.get("late", [20, 40])))
    samples, rng = a.get("permutations", 10000), random.Random(a.get("seed", 3))
    if embed is None:
        from civ.metrics.embed import Embedder
        embed = Embedder(a.get("embed_model", "nomic-embed-text"))
    out = {"run": run, "late": [late[0], late[-1]], "embed_model": a.get("embed_model", "nomic-embed-text"),
           "C1": {"per_k": {}}, "C2": {"per_k": {}}, "C3": {"per_k": {}}}
    ks = sorted(cfg["schedule"]["k_values"])

    for k in ks:
        r = conn.execute("SELECT observed, band_lo, band_hi, p, detail FROM comparisons WHERE run=? AND "
                         "name='coverage_permutation' AND a='A' AND b='B2' AND k=?", (run, k)).fetchone()
        if r is None:
            out["C1"]["per_k"][k] = {"verdict": None}
        else:
            d = json.loads(r[4])
            out["C1"]["per_k"][k] = {"a_minus_b2": r[0], "band": [r[1], r[2]], "p": r[3], "mean_a": d["mean_a"],
                                     "mean_b2": d["mean_b"], "verdict": "supported" if r[0] > r[2] else "falsified"}
    v1 = [x["verdict"] for x in out["C1"]["per_k"].values()]
    out["C1"]["verdict"] = "supported" if v1 and all(x == "supported" for x in v1) else "falsified"

    def vectors(texts):
        keys = sorted(texts)
        return dict(zip(keys, embed([texts[key] for key in keys])))

    for k in ks:
        va, vb = vectors(texts_of(conn, run, "A", k)), vectors(texts_of(conn, run, "B2", k))
        vec = {**va, **vb}
        chains = {"A": sorted({c for c, _ in va}), "B2": sorted({c for c, _ in vb})}
        pool = chains["A"] + chains["B2"]
        dist = {}
        for g in [0, *late]:
            for x, y in itertools.combinations(pool, 2):
                if (x, g) in vec and (y, g) in vec:
                    dist[(x, y, g)] = dist[(y, x, g)] = _cos(vec[(x, g)], vec[(y, g)])

        def growth(i, group):
            d = lambda g: st.fmean(dist[(i, j, g)] for j in group if j != i and (i, j, g) in dist)
            return st.fmean(d(g) for g in late) - d(0)

        def stat(ga, gb):
            return st.fmean(growth(i, ga) for i in ga) - st.fmean(growth(i, gb) for i in gb)
        obs = stat(chains["A"], chains["B2"])
        null = []
        for _ in range(samples):
            s = rng.sample(pool, len(chains["A"]))
            null.append(stat(s, [c for c in pool if c not in set(s)]))
        lo, hi = _band(null)
        out["C2"]["per_k"][k] = {"growth_a": st.fmean(growth(i, chains["A"]) for i in chains["A"]),
                                 "growth_b2": st.fmean(growth(i, chains["B2"]) for i in chains["B2"]),
                                 "a_minus_b2": obs, "band": [lo, hi], "verdict": "supported" if obs > hi else "falsified"}
    v2 = [x["verdict"] for x in out["C2"]["per_k"].values()]
    out["C2"]["verdict"] = "supported" if v2 and all(x == "supported" for x in v2) else "falsified"

    other = a.get("compare_run")
    if compare_conn is not None and other:
        for k in ks:
            codex = vectors(texts_of(conn, run, "A", k))
            from civ.runs import retired_chains
            gone = retired_chains(compare_conn, other)
            claude = {("claude", c, g): v for (c, g), v in vectors(texts_of(compare_conn, other, "A", k)).items()
                      if c not in gone}
            vec = {("codex", c, g): v for (c, g), v in codex.items()} | claude
            groups = {"codex": sorted({("codex", c) for c, _ in codex}), "claude": sorted({(m, c) for m, c, _ in claude})}
            pool = groups["codex"] + groups["claude"]
            pair = {}
            for x, y in itertools.combinations(pool, 2):
                ds = [_cos(vec[(*x, g)], vec[(*y, g)]) for g in late if (*x, g) in vec and (*y, g) in vec]
                if ds:
                    pair[(x, y)] = pair[(y, x)] = st.fmean(ds)

            def sep(gc, gl):
                between = st.fmean(pair[(x, y)] for x in gc for y in gl if (x, y) in pair)
                within = st.fmean(pair[(x, y)] for x, y in itertools.combinations(gc, 2) if (x, y) in pair)
                return between - within
            obs = sep(groups["codex"], groups["claude"])
            null = []
            for _ in range(samples):
                s = rng.sample(pool, len(groups["codex"]))
                null.append(sep(s, [c for c in pool if c not in set(s)]))
            lo, hi = _band(null)
            out["C3"]["per_k"][k] = {"between_minus_within_codex": obs, "band": [lo, hi],
                                     "codex_chains": len(groups["codex"]), "claude_chains": len(groups["claude"]),
                                     "side": "model pulls harder" if obs > hi else "input pulls harder" if obs < lo
                                     else "no difference"}
        sides = {x["side"] for x in out["C3"]["per_k"].values()}
        out["C3"]["verdict"] = sides.pop() if len(sides) == 1 else "mixed"
    else:
        out["C3"]["verdict"] = None

    calls = valid = 0
    for (tr,) in conn.execute("SELECT l.transcript FROM lives l JOIN chains c ON c.id=l.chain WHERE l.run=? AND "
                              "l.status='done' AND c.condition='A'", (run,)):
        for s in json.loads(tr or "[]"):
            if s.get("type") == "mcp_tool_call":
                calls += 1
                text = " ".join(c.get("text", "") for c in ((s.get("result") or {}).get("content") or []))
                valid += not text.startswith("Error") and not s.get("error")
    minimum = h.get("tool_valid_min", 0.8)
    out["validity"] = {"tool_valid_share": valid / calls if calls else None, "tool_valid_min": minimum,
                       "valid": bool(calls) and valid / calls >= minimum}
    return out
