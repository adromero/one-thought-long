"""Run 4b hypothesis (PREREG4B.md): do Codex's caution passages stop Claude rewriting a full file?

Run 4b is run 4a (Claude with Codex CLI's base instructions ahead of its system line) with the two caution
passages removed from that text, the same removals as run 4c. Groups at k = 8, A chains:
  arm     run 4b
  full    run 4a (Codex's whole text)            `analysis.full_db`, `analysis.full_run`
  claude  run 2 (Claude's own frame)             `analysis.claude_db`, `analysis.claude_run`
Measures, tests and bands are run 4's (civ/metrics/hypotheses4.py, fixed by PREREG4.md; reused unchanged).
Also reported: the share of lives in generations 20 to 39 that changed the file.

D3 primary: coverage. Position = (4b - 4a) / (run 2 - 4a).
  "the passages"     4b's coverage is above the band against 4a and the position is at least 0.5
  "partly"           above the band, position under 0.5
  "not the passages" otherwise
Rewrite share and drift growth are reported with the same rule (secondary).
"""
from __future__ import annotations

import json
import random
import sqlite3
import statistics as st

from civ.metrics import hypotheses4 as h4

LABELS = {"model": "the passages", "intermediate": "partly", "instructions": "not the passages"}


def wrote_late(conn: sqlite3.Connection, run: str, chains: list[int], first: int = 20, last: int = 39) -> float:
    q = ",".join("?" * len(chains))
    rows = conn.execute(f"SELECT l.id, (SELECT COUNT(*) FROM ops o WHERE o.life=l.id AND o.accepted=1 AND o.actor='life') "
                        f"FROM lives l WHERE l.run=? AND l.status='done' AND l.generation BETWEEN ? AND ? AND l.chain IN ({q})",
                        (run, first, last, *chains)).fetchall()
    return sum(n > 0 for _, n in rows) / len(rows) if rows else None


def evaluate(conn: sqlite3.Connection, run: str, baselines: dict[str, tuple[sqlite3.Connection, str]], embed=None) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    a = cfg.get("analysis", {})
    late = list(range(*a.get("late", [20, 40])))
    final = cfg["schedule"]["generations"] - 1
    w = a.get("coverage_window", 10)
    samples, rng = a.get("permutations", 10000), random.Random(a.get("seed", 5))
    if embed is None:
        from civ.metrics.embed import Embedder
        embed = Embedder(a.get("embed_model", "nomic-embed-text"))
    groups = {"arm": (conn, run)} | baselines
    chains = {g: h4.chains_of(c, r) for g, (c, r) in groups.items()}
    cov = {g: h4.coverage(c, r, chains[g], final, w) for g, (c, r) in groups.items()}
    cov1 = {g: h4.coverage(c, r, chains[g], final, 1) for g, (c, r) in groups.items()}
    rew = {g: h4.rewrite(c, r, chains[g]) for g, (c, r) in groups.items()}
    vec = {}
    for g, (c, r) in groups.items():
        t = h4.texts_of(c, r, "A", h4.K)
        keys = sorted(key for key in t if key[0] in set(chains[g]))
        vec.update({(g, cid, gen): v for (cid, gen), v in zip(keys, embed([t[key] for key in keys]))})
    members = {g: [(g, c) for c in chains[g]] for g in groups}
    pg = h4.pair_growth(vec, [m for g in groups for m in members[g]], late)
    out = {"run": run, "version": "4b", "k": h4.K, "late": [late[0], late[-1]], "coverage_window": w,
           "chains": {g: len(chains[g]) for g in groups},
           "means": {g: {"coverage": st.fmean(cov[g].values()), "coverage_one_line": st.fmean(cov1[g].values()),
                         "rewrite": st.fmean(rew[g].values()), "growth": h4._mean(h4.growth_of(pg, members[g])),
                         "wrote_late": wrote_late(groups[g][0], groups[g][1], chains[g])} for g in groups},
           "tests": {}}
    for b in baselines:
        out["tests"][b] = {"coverage": h4._perm(list(cov["arm"].values()), list(cov[b].values()), samples, rng),
                           "coverage_one_line": h4._perm(list(cov1["arm"].values()), list(cov1[b].values()), samples, rng),
                           "rewrite": h4._perm(list(rew["arm"].values()), list(rew[b].values()), samples, rng),
                           "growth": h4._growth_perm(pg, members["arm"], members[b], samples, rng)}
    m = out["means"]
    d3 = {}
    for measure in ("coverage", "rewrite", "growth"):
        v = h4._verdict_d1(m["arm"][measure], m["claude"][measure], m["full"][measure], out["tests"]["full"][measure])
        d3[measure] = {"position": v["position"], "verdict": LABELS[v["verdict"]]}
    d3["verdict"] = d3["coverage"]["verdict"]
    out["D3"] = d3
    out["validity"] = h4.validity(conn, run)
    return out
