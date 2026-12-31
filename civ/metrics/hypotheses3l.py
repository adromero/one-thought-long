"""Run 3L hypotheses (PREREG3L.md): mixed-model chains on Workstation B. Measures use each life's contribution
(civ/metrics/contribution.py) embedded with a local model (`analysis.embed_model`, cosine distance).

Model plans come from the config (`schedule.model_plans`): single-model plans and one alternating plan.
Late window: `analysis.late` (default generations 20 to 39). Permutation tests use
`analysis.permutations` samples and a fixed seed.

L1  per single-model plan: each chain's mean distance to the plan's other chains grows from generation
    0 to the late window. Statistic: mean growth over chains; null: random sign flips of the chains'
    growths. Supported for a plan if above the null's 97.5th percentile. L1 holds if every
    single-model plan supports it.
L2  in the alternating plan: a life and the next life of the same chain (a different model) are closer
    than that life and the next lives of the plan's other chains. Statistic S: mean over chains and
    late consecutive pairs of (mean cross-chain distance - same-chain distance); null: the next
    generation's lives reassigned to chains at random, for each pair. Supported if S is above the
    null's 97.5th percentile. Reported with it: the same statistic for each single-model plan, and the
    ratio of S to their mean (1 means switching model costs a history no continuity).
L3  late-window within-plan divergence of the alternating plan against each single-model plan.
    Chain labels permuted between the two plans. "more" if above both bands, "less" if below both,
    otherwise "no difference". Two-sided; reported as found.
"""
from __future__ import annotations

import itertools
import json
import random
import sqlite3
import statistics as st

from civ.metrics.contribution import contribution
from civ.ollama_life import plan_of


def _cos(a, b) -> float:
    return 1.0 - sum(x * y for x, y in zip(a, b))


def load(conn: sqlite3.Connection, run: str) -> tuple[dict, dict, dict]:
    """(config, {(chain_index, g): contribution text}, {chain_index: plan})."""
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    texts, plans = {}, {}
    for lid, idx, g, out in conn.execute("SELECT l.id, c.chain_index, l.generation, l.output FROM lives l JOIN chains c "
                                         "ON c.id=l.chain WHERE l.run=? AND l.status='done'", (run,)):
        texts[(idx, g)] = contribution(conn, lid, out)
        plans[idx] = plan_of(cfg, idx)
    return cfg, texts, plans


def evaluate(conn: sqlite3.Connection, run: str, embed=None) -> dict:
    cfg, texts, plans = load(conn, run)
    a = cfg.get("analysis", {})
    late = list(range(*a.get("late", [20, 40])))
    samples, seed = a.get("permutations", 10000), a.get("seed", 3)
    if embed is None:
        from civ.metrics.embed import Embedder
        embed = Embedder(a.get("embed_model", "nomic-embed-text"))
    keys = sorted(texts)
    vec = dict(zip(keys, embed([texts[k] or " " for k in keys])))
    by_plan: dict[str, list[int]] = {}
    for idx, p in sorted(plans.items()):
        by_plan.setdefault(p, []).append(idx)
    mixed = [p["name"] for p in cfg["schedule"]["model_plans"] if len(set(p["models"])) > 1]
    single = [p["name"] for p in cfg["schedule"]["model_plans"] if len(set(p["models"])) == 1]
    rng = random.Random(seed)
    out = {"run": run, "late": [late[0], late[-1]], "embed_model": a.get("embed_model", "nomic-embed-text"),
           "L1": {}, "L2": {}, "L3": {}}

    def dist_to_others(i, g, chains):
        return st.fmean(_cos(vec[(i, g)], vec[(j, g)]) for j in chains if j != i and (j, g) in vec)

    for p in single:
        chains = by_plan[p]
        growth = [st.fmean(dist_to_others(i, g, chains) for g in late) - dist_to_others(i, 0, chains) for i in chains]
        obs = st.fmean(growth)
        null = sorted(st.fmean(x if rng.random() < 0.5 else -x for x in growth) for _ in range(samples))
        hi = null[int(0.975 * (samples - 1))]
        out["L1"][p] = {"mean_growth": obs, "null_hi": hi, "verdict": "supported" if obs > hi else "falsified"}
    out["L1"]["verdict"] = ("supported" if single and all(out["L1"][p]["verdict"] == "supported" for p in single)
                            else "falsified")

    def continuity(chains, perm=False):
        vals = []
        for g in late[:-1]:
            nxt = list(chains)
            if perm:
                rng.shuffle(nxt)
            mapping = dict(zip(chains, nxt))
            for i in chains:
                same = _cos(vec[(i, g)], vec[(mapping[i], g + 1)])
                cross = st.fmean(_cos(vec[(i, g)], vec[(j, g + 1)]) for j in chains if j != mapping[i])
                vals.append(cross - same)
        return st.fmean(vals)
    for p in mixed + single:
        out["L2"][p] = {"S": continuity(by_plan[p])}
    for p in mixed:
        chains = by_plan[p]
        null = sorted(continuity(chains, perm=True) for _ in range(samples))
        hi = null[int(0.975 * (samples - 1))]
        s_single = st.fmean(out["L2"][q]["S"] for q in single)
        out["L2"][p].update(null_hi=hi, ratio_to_single=out["L2"][p]["S"] / s_single if s_single else None,
                            verdict="supported" if out["L2"][p]["S"] > hi else "falsified")
    out["L2"]["verdict"] = (out["L2"][mixed[0]]["verdict"] if len(mixed) == 1 else
                            "supported" if all(out["L2"][p]["verdict"] == "supported" for p in mixed) else "falsified")

    def pair_mean(chains):
        return {(x, y): st.fmean(_cos(vec[(x, g)], vec[(y, g)]) for g in late) for x, y in itertools.combinations(chains, 2)}
    for p in mixed:
        sides = []
        for q in single:
            pool = by_plan[p] + by_plan[q]
            d = pair_mean(pool)
            dd = lambda x, y: d.get((x, y), d.get((y, x)))
            w = lambda grp: st.fmean(dd(x, y) for x, y in itertools.combinations(grp, 2))
            obs = w(by_plan[p]) - w(by_plan[q])
            n = len(by_plan[p])
            null = []
            for _ in range(samples):
                idx = rng.sample(pool, n)
                rest = [c for c in pool if c not in set(idx)]
                null.append(w(idx) - w(rest))
            null.sort()
            lo, hi = null[int(0.025 * (samples - 1))], null[int(0.975 * (samples - 1))]
            side = "more" if obs > hi else "less" if obs < lo else "none"
            sides.append(side)
            out["L3"][f"{p} vs {q}"] = {"difference": obs, "band": [lo, hi], "side": side}
        out["L3"]["verdict"] = ("more" if all(s == "more" for s in sides) else
                                "less" if all(s == "less" for s in sides) else "no difference")
    calls = {}
    for (tr,) in conn.execute("SELECT transcript FROM lives WHERE run=? AND status='done'", (run,)):
        steps = json.loads(tr or "[]")
        m = next((s["model"] for s in steps if s.get("type") == "result"), None)
        c = calls.setdefault(m, [0, 0])
        for s in steps:
            if s.get("type") == "tool":
                c[0] += 1
                c[1] += not str(s.get("result", "")).startswith("Error")
    minimum = a.get("tool_valid_min", 0.8)
    out["validity"] = {"tool_valid_share": {m: v[1] / v[0] if v[0] else None for m, v in calls.items()},
                       "tool_valid_min": minimum,
                       "valid": all(v[0] and v[1] / v[0] >= minimum for v in calls.values())}
    return out
