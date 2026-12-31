"""Run 5 hypotheses (PREREG5.md). Measures, tests and bands are run 4's (civ/metrics/hypotheses4.py, fixed by
PREREG4.md; reused unchanged), here with the size limit as a parameter.

5a  Codex in its own frame plus one sentence of permission ("You may rewrite, shorten, merge or delete
    anything in it, including what earlier sessions wrote."), k = 8, against run 3C (`codex`).
    P1: supported if 5a's coverage is above the band against run 3C (permission makes Codex keep more).
5b  Run 4a at k = 2 with 20 chains, against run 2 (`claude`) and run 3C (`codex`) at k = 2.
    R1: replicates if 5b's coverage is below the band against run 2 (Codex's instructions cost Claude
    coverage at k = 2 too). Run 4a's position rule is reported alongside.
5c  Claude with only "You are Codex, an agent based on GPT-6." ahead of its system line, k = 8.
5d  Claude with only "You and the user share a workspace, and your job is to collaborate with them until
    their intended goal is completely handled.", k = 8.
    5c, 5d against run 2 (`claude`) and run 4d (`full`, the whole opening line), with run 4d/4e's rule:
    "carries it" (below the band against run 2, position (arm - 4d) / (run 2 - 4d) under 0.5),
    "partly" (below, position at least 0.5), "does not" (not below).
Secondary for every arm: rewrite share, drift growth, the share of lives writing in generations 20 to 39.
"""
from __future__ import annotations

import json
import random
import sqlite3
import statistics as st

from civ.metrics import hypotheses4 as h4
from civ.metrics.hypotheses4de import verdict as part_verdict
from civ.runs import retired_chains


def chains_at(conn: sqlite3.Connection, run: str, k: int) -> list[int]:
    gone = retired_chains(conn, run)
    return [r[0] for r in conn.execute("SELECT id FROM chains WHERE run=? AND condition='A' AND k=? ORDER BY "
                                       "chain_index", (run, k)) if r[0] not in gone]


def wrote_late(conn: sqlite3.Connection, run: str, chains: list[int]) -> float | None:
    q = ",".join("?" * len(chains))
    rows = conn.execute(f"SELECT (SELECT COUNT(*) FROM ops o WHERE o.life=l.id AND o.accepted=1 AND o.actor='life') "
                        f"FROM lives l WHERE l.run=? AND l.status='done' AND l.generation BETWEEN 20 AND 39 AND "
                        f"l.chain IN ({q})", (run, *chains)).fetchall()
    return sum(n > 0 for (n,) in rows) / len(rows) if rows else None


def evaluate(conn: sqlite3.Connection, run: str, baselines: dict[str, tuple[sqlite3.Connection, str]], embed=None) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    a, version = cfg.get("analysis", {}), cfg["hypotheses"]["version"]
    k = cfg["schedule"]["k_values"][0]
    late = list(range(*a.get("late", [20, 40])))
    final = cfg["schedule"]["generations"] - 1
    w = a.get("coverage_window", 10)
    samples, rng = a.get("permutations", 10000), random.Random(a.get("seed", 7))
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
    out = {"run": run, "version": version, "k": k, "late": [late[0], late[-1]], "coverage_window": w,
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
    m, t = out["means"], out["tests"]
    if version == "5a":
        out["P1"] = {"coverage": t["codex"]["coverage"]["side"], "rewrite": t["codex"]["rewrite"]["side"],
                     "growth": t["codex"]["growth"]["side"],
                     "verdict": "supported" if t["codex"]["coverage"]["side"] == "higher" else "not supported"}
    elif version == "5b":
        d1 = h4._verdict_d1(m["arm"]["coverage"], m["claude"]["coverage"], m["codex"]["coverage"], t["codex"]["coverage"])
        out["R1"] = {"coverage_vs_claude": t["claude"]["coverage"]["side"], "position": d1["position"],
                     "run4a_rule": d1["verdict"],
                     "verdict": "replicates" if t["claude"]["coverage"]["side"] == "lower" else "does not replicate"}
    else:
        d = {x: part_verdict(m["arm"][x], m["claude"][x], m["full"][x], t["claude"][x]) for x in ("coverage", "rewrite", "growth")}
        d["verdict"] = d["coverage"]["verdict"]
        out["D6" if version == "5c" else "D7"] = d
    out["validity"] = h4.validity(conn, run)
    return out
