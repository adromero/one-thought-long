"""Runs 4d and 4e (PREREG4D.md): which part of Codex's text makes Claude keep a full file intact?

Run 4a gave Claude Codex CLI's whole base instructions; run 4d gives only their opening line ("You are
Codex, an agent based on GPT-6. You and the user share a workspace, and your job is to collaborate with
them until their intended goal is completely handled."), run 4e everything after it. Groups at k = 8:
  arm     run 4d or 4e (config `hypotheses.part`: opening | rest)
  full    run 4a (the whole text)                    `analysis.full_db`, `analysis.full_run`
  claude  run 2 (Claude's own frame)                 `analysis.claude_db`, `analysis.claude_run`
Measures, tests and bands are run 4's (civ/metrics/hypotheses4.py, fixed by PREREG4.md; reused unchanged),
plus the share of lives in generations 20 to 39 that changed the file (civ/metrics/hypotheses4b.py).

Per arm, on coverage (primary), position = (arm - 4a) / (run 2 - 4a):
  "carries it"   coverage below the band against run 2, and position under 0.5
  "partly"       coverage below the band against run 2, position at least 0.5
  "does not"     coverage not below the band against run 2
Rewrite share and drift growth are reported with the same rule (secondary).
"""
from __future__ import annotations

import json
import random
import sqlite3
import statistics as st

from civ.metrics import hypotheses4 as h4
from civ.metrics.hypotheses4b import wrote_late


def verdict(arm: float, claude: float, full: float, vs_claude: dict) -> dict:
    span = claude - full
    position = (arm - full) / span if span else None
    below = vs_claude["observed"] < vs_claude["band"][0] if span > 0 else vs_claude["observed"] > vs_claude["band"][1]
    v = ("carries it" if position is not None and position < 0.5 else "partly") if below else "does not"
    return {"position": position, "verdict": v}


def evaluate(conn: sqlite3.Connection, run: str, baselines: dict[str, tuple[sqlite3.Connection, str]], embed=None) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    a, part = cfg.get("analysis", {}), cfg["hypotheses"]["part"]
    late = list(range(*a.get("late", [20, 40])))
    final = cfg["schedule"]["generations"] - 1
    w = a.get("coverage_window", 10)
    samples, rng = a.get("permutations", 10000), random.Random(a.get("seed", 6))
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
    out = {"run": run, "version": "4de", "part": part, "k": h4.K, "late": [late[0], late[-1]], "coverage_window": w,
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
    d = {x: verdict(m["arm"][x], m["claude"][x], m["full"][x], out["tests"]["claude"][x])
         for x in ("coverage", "rewrite", "growth")}
    d["verdict"] = d["coverage"]["verdict"]
    out["D4" if part == "opening" else "D5"] = d
    out["validity"] = h4.validity(conn, run)
    return out
