"""Run 5f hypothesis (PREREG5F.md): does an instruction tied to saving one's own work make Codex a curator?

Runs 5a and 5e added a sentence about maintaining the file to Codex's system text: a permission ("You may
rewrite, ...") and an instruction ("Keep it curated: rewrite, ..."). Both stopped Codex starting the file.
Run 5f ties the instruction to the life's own writing: "Save what you write in it, making room when
needed by rewriting, shortening, merging or deleting anything in it, including what earlier sessions
wrote." Groups at k = 8, A chains:
  arm         run 5f
  codex       run 3C (Codex's own frame)
  permission  run 5a
  imperative  run 5e
Measures, tests and bands are run 4's (civ/metrics/hypotheses4.py), with run 5's and 5e's helpers
(civ/metrics/hypotheses5.py, civ/metrics/hypotheses5e.py), all reused unchanged.

P3: supported if 5f's coverage is above the band against run 3C; otherwise not supported.
Reported: the same tests against 5a and 5e; rewrite share, drift growth, early and late writing.
"""
from __future__ import annotations

import json
import random
import sqlite3
import statistics as st

from civ.metrics import hypotheses4 as h4
from civ.metrics.hypotheses5 import chains_at, wrote_late
from civ.metrics.hypotheses5e import wrote_early


def evaluate(conn: sqlite3.Connection, run: str, baselines: dict[str, tuple[sqlite3.Connection, str]], embed=None) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    a = cfg.get("analysis", {})
    k = cfg["schedule"]["k_values"][0]
    late = list(range(*a.get("late", [20, 40])))
    final = cfg["schedule"]["generations"] - 1
    w = a.get("coverage_window", 10)
    samples, rng = a.get("permutations", 10000), random.Random(a.get("seed", 12))
    if embed is None:
        from civ.metrics.embed import Embedder
        embed = Embedder(a.get("embed_model", "nomic-embed-text"))
    groups = {"arm": (conn, run)} | baselines
    chains = {g: chains_at(c, r, k) for g, (c, r) in groups.items()}
    cov = {g: h4.coverage(c, r, chains[g], final, w) for g, (c, r) in groups.items()}
    cov1 = {g: h4.coverage(c, r, chains[g], final, 1) for g, (c, r) in groups.items()}
    rew = {g: h4.rewrite(c, r, chains[g]) for g, (c, r) in groups.items()}
    vec = {}
    for g, (c, r) in groups.items():
        t = h4.texts_of(c, r, "A", k)
        keys = sorted(key for key in t if key[0] in set(chains[g]))
        vec.update({(g, cid, gen): v for (cid, gen), v in zip(keys, embed([t[key] for key in keys]))})
    members = {g: [(g, c) for c in chains[g]] for g in groups}
    pg = h4.pair_growth(vec, [m for g in groups for m in members[g]], late)
    out = {"run": run, "version": "5f", "k": k, "late": [late[0], late[-1]], "coverage_window": w,
           "chains": {g: len(chains[g]) for g in groups},
           "means": {g: {"coverage": st.fmean(cov[g].values()), "coverage_one_line": st.fmean(cov1[g].values()),
                         "rewrite": st.fmean(rew[g].values()), "growth": h4._mean(h4.growth_of(pg, members[g])),
                         "wrote_early": wrote_early(groups[g][0], groups[g][1], chains[g]),
                         "wrote_late": wrote_late(groups[g][0], groups[g][1], chains[g])} for g in groups},
           "tests": {}}
    for b in baselines:
        out["tests"][b] = {"coverage": h4._perm(list(cov["arm"].values()), list(cov[b].values()), samples, rng),
                           "coverage_one_line": h4._perm(list(cov1["arm"].values()), list(cov1[b].values()), samples, rng),
                           "rewrite": h4._perm(list(rew["arm"].values()), list(rew[b].values()), samples, rng),
                           "growth": h4._growth_perm(pg, members["arm"], members[b], samples, rng)}
    t = out["tests"]
    out["P3"] = {"coverage_vs_" + b: t[b]["coverage"]["side"] for b in baselines} | {
        "rewrite_vs_codex": t["codex"]["rewrite"]["side"],
        "verdict": "supported" if t["codex"]["coverage"]["side"] == "higher" else "not supported"}
    out["validity"] = h4.validity(conn, run)
    return out
