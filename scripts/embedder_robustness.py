"""Does the run-2 meaning-level divergence result depend on which embedding model measures it?
(Exploratory; the Platonic Representation Hypothesis predicts different models agree on the
relations between texts.) For three local embedders it recomputes A - B2 semantic divergence of
files and of replies (generations 20 to 39, plus the generation-0 baseline for replies), and the
Spearman correlation between embedders of every chain-pair distance.

    .venv/bin/python scripts/embedder_robustness.py runs/main2.db main2-43004d370a
"""
from __future__ import annotations

import itertools
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from novelty_checks import LATE, Embedder, cos_dist, mean_unit, permutation

MODELS = ["nomic-embed-text", "mxbai-embed-large", "embeddinggemma"]


def ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for t in range(i, j + 1):
            r[order[t]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a: list[float], b: list[float]) -> float:
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return cov / (va * vb)


def main() -> int:
    db, run = sys.argv[1], sys.argv[2]
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    retired = {json.loads(t)["chain"] for (t,) in c.execute(
        "SELECT text FROM protocol_log WHERE run=? AND kind='retire'", (run,))}
    chains = {r[0]: (r[1], r[2]) for r in c.execute("SELECT id, condition, k FROM chains WHERE run=?", (run,))}
    out = {(ch, g): o or "" for ch, g, o in c.execute(
        "SELECT chain, generation, output FROM lives WHERE run=? AND status='done'", (run,))}
    vers = dict(c.execute("SELECT v.id, v.text FROM line_versions v JOIN lines l ON l.id=v.line "
                          "JOIN chains ch ON ch.id=l.chain WHERE ch.run=?", (run,)))
    snaps = {(ch, g): json.loads(v) for ch, g, v in c.execute(
        "SELECT s.chain, s.generation, s.version_ids FROM snapshots s JOIN chains ch ON ch.id=s.chain "
        "WHERE ch.run=?", (run,))}
    report, pairdists = {}, {}
    for model in MODELS:
        emb = Embedder(model)
        report[model] = {}
        for k in (2, 4, 8):
            A = sorted(x for x, (cond, kk) in chains.items() if cond == "A" and kk == k and x not in retired)
            B = sorted(x for x, (cond, kk) in chains.items() if cond == "B2" and kk == k)
            res = {}
            for label, gens, files in (("files_late", LATE, True), ("replies_g0", [0], False),
                                       ("replies_late", LATE, False)):
                d = {}
                for g in gens:
                    if files:
                        vec = {x: mean_unit(emb([vers[v] for v in snaps[(x, g)]])) for x in A + B
                               if snaps.get((x, g))}
                    else:
                        ids = [x for x in A + B if (x, g) in out]
                        vec = dict(zip(ids, emb([out[(x, g)] for x in ids])))
                    for x, y in itertools.combinations(A + B, 2):
                        if x in vec and y in vec:
                            d[(x, y)] = d.get((x, y), 0.0) + cos_dist(vec[x], vec[y]) / len(gens)
                obs, lo, hi, wa, wb = permutation(d, A, B)
                res[label] = {"A_minus_B2": round(obs, 4), "band": [round(lo, 4), round(hi, 4)],
                              "within_A": round(wa, 4), "within_B2": round(wb, 4), "above_band": obs > hi}
                pairdists[(model, k, label)] = [d[p] for p in sorted(d)]
            emb.save()
            report[model][f"k={k}"] = res
    agree = {}
    for k in (2, 4, 8):
        for label in ("files_late", "replies_late"):
            for m1, m2 in itertools.combinations(MODELS, 2):
                agree[f"k={k} {label} {m1} vs {m2}"] = round(
                    spearman(pairdists[(m1, k, label)], pairdists[(m2, k, label)]), 3)
    report["spearman_between_embedders"] = agree
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
