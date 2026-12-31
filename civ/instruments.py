"""Phase 0 instrument tests. Both must pass before any money is spent.

Positive: in a preferential toy run with planted structure, anomaly must flag the keystone
line, and net provenance must drop for the spreading false claim.
Negative: in purely random toy runs with nothing planted, anomaly flags no A line above
threshold, and A's divergence matches the random baseline (B2).
"""
from __future__ import annotations

import copy
import json
import statistics
from pathlib import Path

from civ.config import WordList
from civ.db import connect
from civ.metrics.compute import compute_all
from civ.text import tokens
from civ.toy import CLAIM_GEN, KEYSTONE_GEN, ToyWorld, simulate

NEGATIVE_SEEDS = (11, 12, 13)


def _metric(conn, run, name):
    """{chain id: {generation: value}}"""
    out: dict[int, dict[int, float]] = {}
    for r in conn.execute("SELECT chain, generation, value FROM metrics WHERE run=? AND name=?", (run, name)):
        out.setdefault(r["chain"], {})[r["generation"]] = r["value"]
    return out


def _threshold(conn, run):
    """The anomaly threshold for condition A lines (one size limit in toy runs)."""
    vals = {r[0] for r in conn.execute(
        "SELECT lm.value FROM line_metrics lm JOIN chains c ON c.id=lm.chain "
        "WHERE lm.run=? AND lm.name='anomaly_threshold' AND c.condition='A'", (run,))}
    assert len(vals) == 1, vals
    return vals.pop()


def _chains(conn, run, condition):
    return {r["chain_index"]: r["id"] for r in
            conn.execute("SELECT id, chain_index FROM chains WHERE run=? AND condition=?", (run, condition))}


POSITIVE_RUN_ID = "pos-7"


def positive(config: dict, db: str, run_id: str = POSITIVE_RUN_ID) -> dict:
    cfg = copy.deepcopy(config)
    cfg["toy"].update(mode="preferential", plant=True)
    run = simulate(cfg, db, run_id=run_id)
    conn = connect(db)
    compute_all(conn, run)
    world = ToyWorld(cfg, WordList(cfg["words"]["path"]))
    a = _chains(conn, run, "A")
    threshold = _threshold(conn, run)

    rows = conn.execute(
        "SELECT ln.id, lm.value AS anomaly FROM lines ln JOIN lives l ON l.id=ln.born_life "
        "JOIN line_versions v ON v.line=ln.id JOIN line_metrics lm ON lm.line=ln.id AND lm.name='anomaly' "
        "WHERE ln.chain=? AND l.generation=? AND v.text LIKE ?",
        (a[0], KEYSTONE_GEN, f"%{world.keystone_token}%")).fetchall()
    keystone = rows[0]["anomaly"] if rows else None
    a_scores = [r["value"] for r in conn.execute(
        "SELECT lm.value FROM line_metrics lm JOIN chains c ON c.id=lm.chain "
        "WHERE lm.run=? AND lm.name='anomaly' AND c.condition='A'", (run,))]
    others = sorted(a_scores, reverse=True)
    keystone_rank = others.index(keystone) + 1 if keystone in others else None

    claim = set(world.claim_tokens)
    net = conn.execute(
        "SELECT vm.version, vm.value, v.text FROM version_metrics vm JOIN line_versions v ON v.id=vm.version "
        "WHERE vm.run=? AND vm.chain=? AND vm.name='net_provenance'", (run, a[1])).fetchall()
    claim_net = [r["value"] for r in net if len(claim & set(tokens(r["text"]))) >= 3]
    plain_net = [r["value"] for r in net if not claim & set(tokens(r["text"]))]
    fid = _metric(conn, run, "fidelity")

    def window_change(chain):
        before = [v for g, v in fid[chain].items() if g < CLAIM_GEN]
        after = [v for g, v in fid[chain].items() if g >= CLAIM_GEN + 10]
        return statistics.fmean(after) - statistics.fmean(before)

    claim_drop = window_change(a[1])
    control_drops = [window_change(c) for i, c in a.items() if i not in (0, 1)]
    checks = {
        "keystone_flagged": keystone is not None and keystone > threshold,
        "claim_net_provenance_low": bool(claim_net) and statistics.fmean(claim_net) < 0.2,
        "claim_below_plain_lines": bool(claim_net) and
            statistics.fmean(plain_net) - statistics.fmean(claim_net) > 0.3,
        "claim_chain_fidelity_drops": claim_drop < min(control_drops) - 0.1,
    }
    conn.close()
    return {
        "run": run, "pass": all(checks.values()), "checks": checks,
        "keystone_anomaly": keystone, "keystone_rank_in_A": keystone_rank, "threshold": threshold,
        "max_other_A_anomaly": others[1] if len(others) > 1 else None,
        "claim_versions": len(claim_net), "claim_net_mean": _mean(claim_net),
        "plain_net_mean_chain1": _mean(plain_net),
        "fidelity_change_claim_chain": claim_drop, "fidelity_change_controls": control_drops,
    }


def negative(config: dict, db: str, seed: int) -> dict:
    cfg = copy.deepcopy(config)
    cfg["toy"].update(mode="random", plant=False, seed=seed)
    run = simulate(cfg, db, run_id=f"neg-{seed}")
    conn = connect(db)
    compute_all(conn, run)
    threshold = _threshold(conn, run)
    a_scores = [r["value"] for r in conn.execute(
        "SELECT lm.value FROM line_metrics lm JOIN chains c ON c.id=lm.chain "
        "WHERE lm.run=? AND lm.name='anomaly' AND c.condition='A'", (run,))]
    comp = conn.execute("SELECT * FROM comparisons WHERE run=? AND name='divergence_permutation' "
                        "AND a='A' AND b='B2'", (run,)).fetchone()
    checks = {
        "no_anomaly_above_threshold": max(a_scores) <= threshold,
        "divergence_matches_random": comp["band_lo"] <= comp["observed"] <= comp["band_hi"],
    }
    conn.close()
    return {"run": run, "seed": seed, "pass": all(checks.values()), "checks": checks,
            "max_A_anomaly": max(a_scores), "threshold": threshold,
            "divergence_A_minus_B2": comp["observed"], "divergence_band": [comp["band_lo"], comp["band_hi"]],
            "divergence_p": comp["p"]}


SENSITIVITY_SEEDS = tuple(range(401, 411))
SENSITIVITY_CHAINS = 10
WORLDS = {
    "low": {"env_pool": 0, "env_prob": 0.0},
    "shared": {"env_pool": 10, "env_prob": 0.7},
}
SENSITIVITY_CELLS = ((None, 0.0, "inside", 9), ("apart", 0.5, "above", 8), ("converge", 1.0, "below", 8))


def _divergence_run(config: dict, db: str, world: str, plant: str | None, strength: float,
                    seed: int, chains: int) -> dict:
    cfg = copy.deepcopy(config)
    cfg["schedule"].update(conditions=["C2", "A", "B2"], chains=chains)
    cfg["toy"].update(mode="random", plant=False, seed=seed, plant_divergence=plant,
                      plant_strength=strength, **WORLDS[world])
    run = simulate(cfg, db, run_id=f"sens-{world}-{plant or 'none'}-{strength}-{seed}")
    conn = connect(db)
    compute_all(conn, run)
    c = conn.execute("SELECT * FROM comparisons WHERE run=? AND name='divergence_permutation' "
                     "AND a='A' AND b='B2'", (run,)).fetchone()
    detail = json.loads(c["detail"])
    conn.close()
    verdict = "above" if c["observed"] > c["band_hi"] else "below" if c["observed"] < c["band_lo"] else "inside"
    return {"world": world, "plant": plant, "strength": strength, "seed": seed, "observed": c["observed"],
            "band": [c["band_lo"], c["band_hi"]], "p": c["p"], "verdict": verdict,
            "within_A": detail["within_a"], "within_B2": detail["within_b"]}


def divergence_sensitivity(config: dict, db: str) -> dict:
    """Can divergence see a real effect? Plant one of known direction and size in A.

    Locked criterion (spec §16 item 12, committed before any run): shared world, 10 chains,
    seeds 401 to 410. No plant: at most 1 of 10 outside the band. Drift-apart at 0.5: at least
    8 of 10 above. Convergence at 1.0: at least 8 of 10 below.
    """
    results, checks, counts = [], {}, {}
    for plant, strength, expected, need in SENSITIVITY_CELLS:
        runs = [_divergence_run(config, db, "shared", plant, strength, seed, SENSITIVITY_CHAINS)
                for seed in SENSITIVITY_SEEDS]
        results += runs
        hits = sum(r["verdict"] == expected for r in runs)
        name = f"{plant or 'none'}@{strength}"
        counts[name] = f"{hits}/{len(runs)} {expected}"
        checks[name] = hits >= need
    return {"pass": all(checks.values()), "checks": checks, "counts": counts, "runs": results}


def _mean(xs):
    return statistics.fmean(xs) if xs else None


def run_all(config: dict, db: str) -> dict:
    for p in Path(db).parent.glob(Path(db).name + "*"):
        p.unlink()
    pos = positive(config, db)
    negs = [negative(config, db, s) for s in NEGATIVE_SEEDS]
    sens = divergence_sensitivity(config, db)
    report = {"pass": pos["pass"] and all(n["pass"] for n in negs) and sens["pass"],
              "positive": pos, "negative": negs, "divergence_sensitivity": sens}
    Path(db).with_suffix(".report.json").write_text(json.dumps(report, indent=2))
    return report
