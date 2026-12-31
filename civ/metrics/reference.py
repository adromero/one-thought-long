"""Reference measures for run 2 (notes/run2-design.md). Computed after compute_all, into the same
metrics and comparisons tables, for runs whose config sets `metrics.reference: true`.

Per chain and generation (metrics table):
  ref_coverage   share of the chain's lives 0..g identifiable in its file at g: some line holds at
                 least `reference_need` of a life's drawn words, or its title (explore.py)
  ref_null       the same test against words no life received (shared-words runs) or another
                 chain's words (runs without shared words); no titles
  edit_fidelity  how much of the file is still as its author wrote it (explore.py)
Per chain, once:
  catalogue      1 if ref_coverage at the final generation is at least `catalogue_coverage`, else 0
                 (stored at the final generation)
  founder_short  1 if the file after the first life that wrote in it is at most N / 2 bytes
                 (stored at that generation)
Per k (comparisons table):
  coverage_permutation  A vs B2 mean ref_coverage at the final generation, permutation band
  memory_agreement      per condition: mean pairwise Jaccard distance between the sets of
                        generations remembered, size-matched random expectation minus observed,
                        over the late generations (descriptive)
"""
from __future__ import annotations

import itertools
import json
import random
import sqlite3
import statistics

from civ.config import NULL_WORDS_INDEX, WordList, derive_seed, word_key
from civ.db import transaction
from civ.metrics.compute import _splits
from civ.metrics.explore import Explorer, referenced, tokens

NAMES = ("ref_coverage", "ref_null", "edit_fidelity", "catalogue", "founder_short")


def _jd(a: frozenset, b: frozenset) -> float:
    u = a | b
    return 1 - len(a & b) / len(u) if u else 0.0


def permutation(values_a: list[float], values_b: list[float], band: float, max_exact: int, samples: int,
                seed_parts) -> tuple[float, float, float, float]:
    """Difference of means A - B with a permutation null over chain labels: (observed, lo, hi, p)."""
    pool = values_a + values_b
    na = len(values_a)
    observed = statistics.fmean(values_a) - statistics.fmean(values_b)
    null = []
    for idx in _splits(len(pool), na, max_exact, samples, seed_parts):
        chosen = set(idx)
        ga = [pool[i] for i in idx]
        gb = [pool[i] for i in range(len(pool)) if i not in chosen]
        null.append(statistics.fmean(ga) - statistics.fmean(gb))
    null.sort()
    tail = (1 - band) / 2
    lo, hi = null[int(tail * (len(null) - 1))], null[int((1 - tail) * (len(null) - 1))]
    p = sum(abs(x) >= abs(observed) - 1e-12 for x in null) / len(null)
    return observed, lo, hi, p


def compute_reference(conn: sqlite3.Connection, run_id: str) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run_id,)).fetchone()[0])
    mcfg = cfg["metrics"]
    need = mcfg.get("reference_need", 3)
    cat_cov = mcfg.get("catalogue_coverage", 0.9)
    n_bytes = cfg["schedule"]["contribution_bytes"]
    final = cfg["schedule"]["generations"] - 1
    shared = bool(cfg["words"].get("shared_across_chains"))
    words = WordList(cfg["words"]["path"])
    n_words = cfg["words"]["per_life"]
    ex = Explorer(conn, run_id)

    groups: dict[tuple, list[dict]] = {}
    for ch in ex.chains.values():
        if ch["condition"] in ("A", "B1", "B2", "B3", "C1"):
            groups.setdefault((ch["condition"], ch["k"]), []).append(ch)
    for chs in groups.values():
        chs.sort(key=lambda c: c["index"])

    rows, memsets = [], {}
    for (cond, k), chs in groups.items():
        for ch in chs:
            cid = ch["id"]
            gens = sorted(g for (c, g) in ex.snap if c == cid)
            founder_done = False
            for g in gens:
                lines = ex.file(cid, g)
                hits = ex._hits(lines, cid, g, need)
                cov = sum(hits) / len(hits) if hits else None
                memsets[(cid, g)] = frozenset(j for j, h in enumerate(hits) if h)
                toks = [tokens(t) for t in lines]
                if shared:
                    null_hits = [referenced(toks, words.draw(word_key(cfg, run_id), NULL_WORDS_INDEX, j, n_words), need)
                                 for j in range(g + 1)]
                else:
                    other = chs[(chs.index(ch) + 1) % len(chs)]["id"]
                    null_hits = [referenced(toks, ex.words[(other, j)], need)
                                 for j in range(g + 1) if (other, j) in ex.words]
                null = sum(null_hits) / len(null_hits) if null_hits else None
                for name, value in (("ref_coverage", cov), ("ref_null", null),
                                    ("edit_fidelity", ex.edit_fidelity(cid, g))):
                    if value is not None:
                        rows.append((run_id, cond, cid, g, name, float(value)))
                size = sum(len(t.encode()) + 1 for t in lines)
                if not founder_done and lines:
                    rows.append((run_id, cond, cid, g, "founder_short", float(size <= n_bytes / 2)))
                    founder_done = True
                if g == final and cov is not None:
                    rows.append((run_id, cond, cid, g, "catalogue", float(cov >= cat_cov)))

    comps = []
    band = mcfg.get("divergence_band", 0.95)
    max_exact, samples = mcfg.get("permutation_max_exact", 20000), mcfg.get("permutation_samples", 10000)
    cov_final = {r[2]: r[5] for r in rows if r[4] == "ref_coverage" and r[3] == final}
    for k in sorted({k for (_, k) in groups if k is not None}):
        a, b = groups.get(("A", k), []), groups.get(("B2", k), [])
        va = [cov_final[c["id"]] for c in a if c["id"] in cov_final]
        vb = [cov_final[c["id"]] for c in b if c["id"] in cov_final]
        if len(va) >= 2 and len(vb) >= 2:
            obs, lo, hi, p = permutation(va, vb, band, max_exact, samples, (run_id, "coverage", k))
            comps.append(("coverage_permutation", "A", "B2", k, obs, lo, hi, p,
                          json.dumps({"mean_a": statistics.fmean(va), "mean_b": statistics.fmean(vb),
                                      "n_a": len(va), "n_b": len(vb)})))
    rng = random.Random(derive_seed(run_id, "memory_agreement"))
    late_from = int((final + 1) * (1 - mcfg.get("divergence_late_share", 0.5)))
    for (cond, k), chs in groups.items():
        if len(chs) < 2:
            continue
        diffs = []
        for g in range(late_from, final + 1):
            sets = [memsets[(c["id"], g)] for c in chs if (c["id"], g) in memsets]
            if len(sets) < 2:
                continue
            obs = statistics.fmean(_jd(x, y) for x, y in itertools.combinations(sets, 2))
            exp = statistics.fmean(
                statistics.fmean(_jd(x, y) for x, y in itertools.combinations(
                    [frozenset(rng.sample(range(g + 1), len(s))) for s in sets], 2))
                for _ in range(mcfg.get("memory_null_samples", 100)))
            diffs.append(exp - obs)
        if diffs:
            comps.append(("memory_agreement", cond, cond, k, statistics.fmean(diffs), min(diffs), max(diffs), 1.0,
                          json.dumps({"generations": [late_from, final], "note": "descriptive; band is min/max"})))

    with transaction(conn):
        conn.execute(f"DELETE FROM metrics WHERE run=? AND name IN ({','.join('?' * len(NAMES))})",
                     (run_id, *NAMES))
        conn.execute("DELETE FROM comparisons WHERE run=? AND name IN ('coverage_permutation', 'memory_agreement')",
                     (run_id,))
        conn.executemany("INSERT INTO metrics VALUES(?,?,?,?,?,?)", rows)
        conn.executemany("INSERT INTO comparisons VALUES(?,?,?,?,?,?,?,?,?,?)", [(run_id, *c) for c in comps])
    return {"reference_metrics": len(rows), "reference_comparisons": len(comps)}
