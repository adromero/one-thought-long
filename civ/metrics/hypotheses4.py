"""Run 4 hypotheses (PREREG4.md): is the curation style the model's or its harness instructions'?

Two arms, each its own run and database, compared with existing baselines at k = 8 (A chains, run 2's
words at every generation, 40 generations):
  4a  Claude with Codex CLI's base instructions ahead of its system line (Max plan, Agent SDK)
      baselines: Claude's own frame (run 2, `analysis.claude_db`) and Codex's own frame (run 3C,
      `analysis.codex_db`)
  4c  Codex with its own base instructions minus the two caution passages (ChatGPT plan, codex exec)
      baseline: Codex's own frame (run 3C)

Per chain:
  coverage   share of the chain's lives 0..39 identifiable in its file at generation 39: some window of
             `analysis.coverage_window` consecutive lines holds 3 of the life's 4 words (primary; the
             one-line test of runs 2 and 3C is reported alongside)
  rewrite    share of the chain's accepted file operations that are not inserts (edit, merge, delete, move)
  growth     the chain's mean meaning distance to the other chains of its group, averaged over the late
             window, minus the same at generation 0 (texts: an A life's contribution, as C2 in run 3C;
             nomic-embed-text, cosine distance)

Tests: difference of group means against a permutation null over group labels (`analysis.permutations`
samples, seed `analysis.seed`), two-sided 95% band.

D1 (4a) primary: coverage. "model" if 4a's mean exceeds the Codex baseline's beyond the band AND its
   position between the baselines, (4a - Codex) / (Claude - Codex), is at least 0.5; "intermediate" if
   above the band with position under 0.5; "instructions" otherwise. Growth and rewrite share are
   reported with the same rule (secondary).
D2 (4c): the caution passages do not cause Codex's preserving. Supported if neither coverage nor rewrite
   share of 4c is above the band against run 3C; falsified if either is. Growth is reported.
Validity: frame checks (the orchestrator's systematic-failure rules), and the share of the lives' file
   operations that the file answered with an error at most 20% (over-limit refusals are not errors).
"""
from __future__ import annotations

import itertools
import json
import random
import sqlite3
import statistics as st

from civ.metrics.explore import Explorer, has_word, tokens
from civ.metrics.hypotheses3c import _cos, texts_of
from civ.runs import retired_chains

K = 8
NEED = 3


def windowed(toks: list[set[str]], words: list[str], w: int | None) -> bool:
    """Some window of w consecutive lines (the whole file if None) holds NEED of the words."""
    if not toks:
        return False
    hits = [{x for x in words if has_word(t, x)} for t in toks]
    w = len(toks) if w is None else w
    return any(len(set().union(*hits[i:i + w])) >= NEED for i in range(max(1, len(toks) - w + 1)))


def chains_of(conn: sqlite3.Connection, run: str) -> list[int]:
    gone = retired_chains(conn, run)
    return [r[0] for r in conn.execute("SELECT id FROM chains WHERE run=? AND condition='A' AND k=? ORDER BY "
                                       "chain_index", (run, K)) if r[0] not in gone]


def coverage(conn: sqlite3.Connection, run: str, chains: list[int], final: int, w: int | None) -> dict[int, float]:
    ex = Explorer(conn, run)
    out = {}
    for c in chains:
        if (c, final) not in ex.snap:
            continue
        toks = [tokens(t) for t in ex.file(c, final)]
        lives = [j for j in range(final + 1) if (c, j) in ex.words]
        out[c] = st.fmean(windowed(toks, ex.words[(c, j)], w) for j in lives)
    return out


def rewrite(conn: sqlite3.Connection, run: str, chains: list[int]) -> dict[int, float]:
    out = {}
    for c in chains:
        tools = [t for (t,) in conn.execute("SELECT o.tool FROM ops o JOIN lives l ON l.id=o.life WHERE l.run=? AND "
                                            "l.chain=? AND l.status='done' AND o.actor='life' AND o.accepted=1", (run, c))]
        out[c] = sum(t != "insert" for t in tools) / len(tools) if tools else 0.0
    return out


def _perm(va: list[float], vb: list[float], samples: int, rng: random.Random) -> dict:
    pool, na = va + vb, len(va)
    obs = st.fmean(va) - st.fmean(vb)
    null = []
    for _ in range(samples):
        idx = set(rng.sample(range(len(pool)), na))
        null.append(st.fmean(pool[i] for i in idx) - st.fmean(pool[i] for i in range(len(pool)) if i not in idx))
    null.sort()
    lo, hi = null[int(0.025 * (samples - 1))], null[int(0.975 * (samples - 1))]
    return {"observed": obs, "band": [lo, hi], "side": "higher" if obs > hi else "lower" if obs < lo else "no difference"}


def pair_growth(vec: dict, chains: list, late: list[int]) -> dict:
    """{(x, y): mean late-window distance minus generation-0 distance} for every pair of chains. A chain's
    growth within a group is the mean of this over the group's other chains (equal to the mean late
    distance minus the generation-0 distance when every chain has every generation, as in complete runs)."""
    out = {}
    for x, y in itertools.combinations(chains, 2):
        lv = [_cos(vec[(*x, g)], vec[(*y, g)]) for g in late if (*x, g) in vec and (*y, g) in vec]
        if lv and (*x, 0) in vec and (*y, 0) in vec:
            out[(x, y)] = out[(y, x)] = st.fmean(lv) - _cos(vec[(*x, 0)], vec[(*y, 0)])
    return out


def growth_of(pg: dict, group: list) -> dict:
    res = {}
    for i in group:
        ds = [pg[(i, j)] for j in group if j != i and (i, j) in pg]
        res[i] = st.fmean(ds) if ds else None
    return res


def _mean(d: dict) -> float:
    return st.fmean(v for v in d.values() if v is not None)


def _growth_perm(pg: dict, a: list, b: list, samples: int, rng: random.Random) -> dict:
    """Mean growth of a minus b, each chain's distances taken within its own group; labels permuted."""
    ma, mb = _mean(growth_of(pg, a)), _mean(growth_of(pg, b))
    pool, null = a + b, []
    for _ in range(samples):
        s = set(rng.sample(range(len(pool)), len(a)))
        ga, gb = [pool[i] for i in s], [pool[i] for i in range(len(pool)) if i not in s]
        null.append(_mean(growth_of(pg, ga)) - _mean(growth_of(pg, gb)))
    null.sort()
    lo, hi = null[int(0.025 * (samples - 1))], null[int(0.975 * (samples - 1))]
    obs = ma - mb
    return {"observed": obs, "band": [lo, hi], "side": "higher" if obs > hi else "lower" if obs < lo else "no difference",
            "mean_a": ma, "mean_b": mb}


def _verdict_d1(arm: float, claude: float, codex: float, vs_codex: dict) -> dict:
    span = claude - codex
    position = (arm - codex) / span if span else None
    above = vs_codex["observed"] > vs_codex["band"][1] if span > 0 else vs_codex["observed"] < vs_codex["band"][0]
    verdict = ("model" if position is not None and position >= 0.5 else "intermediate") if above else "instructions"
    return {"position": position, "verdict": verdict}


def validity(conn: sqlite3.Connection, run: str) -> dict:
    n, errors = conn.execute("SELECT COUNT(*), SUM(o.result LIKE 'Error%') FROM ops o JOIN lives l ON l.id=o.life "
                             "WHERE l.run=? AND l.status='done' AND o.actor='life'", (run,)).fetchone()
    checked, passed = conn.execute("SELECT COUNT(*), COALESCE(SUM(f.passed), 0) FROM frame_checks f JOIN lives l "
                                   "ON l.id=f.life WHERE l.run=?", (run,)).fetchone()
    env = {t for (t,) in conn.execute("SELECT text FROM protocol_log WHERE run=? AND kind='environment'", (run,))}
    share = 1 - (errors or 0) / n if n else None
    return {"tool_ops": n, "tool_valid_share": share, "frame_checked": checked, "frame_passed": passed,
            "distinct_environments": len(env), "valid": share is not None and share >= 0.8 and len(env) <= 1}


def evaluate(conn: sqlite3.Connection, run: str, baselines: dict[str, tuple[sqlite3.Connection, str]],
             embed=None, version: str | None = None) -> dict:
    """`version` overrides the config's hypotheses.version (dry runs on earlier runs only)."""
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    a, version = cfg.get("analysis", {}), version or cfg["hypotheses"]["version"]
    late = list(range(*a.get("late", [20, 40])))
    final = cfg["schedule"]["generations"] - 1
    w = a.get("coverage_window", 10)
    samples, rng = a.get("permutations", 10000), random.Random(a.get("seed", 4))
    if embed is None:
        from civ.metrics.embed import Embedder
        embed = Embedder(a.get("embed_model", "nomic-embed-text"))

    groups = {"arm": (conn, run)} | baselines
    chains = {g: chains_of(c, r) for g, (c, r) in groups.items()}
    cov = {g: coverage(c, r, chains[g], final, w) for g, (c, r) in groups.items()}
    cov1 = {g: coverage(c, r, chains[g], final, 1) for g, (c, r) in groups.items()}
    rew = {g: rewrite(c, r, chains[g]) for g, (c, r) in groups.items()}
    vec = {}
    for g, (c, r) in groups.items():
        t = texts_of(c, r, "A", K)
        keys = sorted(key for key in t if key[0] in set(chains[g]))
        vec.update({(g, cid, gen): v for (cid, gen), v in zip(keys, embed([t[key] for key in keys]))})
    members = {g: [(g, c) for c in chains[g]] for g in groups}
    pg = pair_growth(vec, [m for g in groups for m in members[g]], late)

    out = {"run": run, "version": version, "k": K, "late": [late[0], late[-1]], "coverage_window": w,
           "chains": {g: len(chains[g]) for g in groups},
           "means": {g: {"coverage": st.fmean(cov[g].values()), "coverage_one_line": st.fmean(cov1[g].values()),
                         "rewrite": st.fmean(rew[g].values())} for g in groups}}
    tests = {}
    for b in baselines:
        tests[b] = {"coverage": _perm(list(cov["arm"].values()), list(cov[b].values()), samples, rng),
                    "coverage_one_line": _perm(list(cov1["arm"].values()), list(cov1[b].values()), samples, rng),
                    "rewrite": _perm(list(rew["arm"].values()), list(rew[b].values()), samples, rng),
                    "growth": _growth_perm(pg, members["arm"], members[b], samples, rng)}
    out["tests"] = tests
    for g in groups:
        out["means"][g]["growth"] = _mean(growth_of(pg, members[g]))

    if version == "4a":
        m = out["means"]
        out["D1"] = {measure: _verdict_d1(m["arm"][measure], m["claude"][measure], m["codex"][measure],
                                          tests["codex"][measure])
                     for measure in ("coverage", "growth", "rewrite")}
        out["D1"]["verdict"] = out["D1"]["coverage"]["verdict"]
    elif version == "4c":
        t = tests["codex"]
        out["D2"] = {"coverage": t["coverage"]["side"], "rewrite": t["rewrite"]["side"], "growth": t["growth"]["side"],
                     "verdict": "falsified" if "higher" in (t["coverage"]["side"], t["rewrite"]["side"]) else "supported"}
    out["validity"] = validity(conn, run)
    return out
