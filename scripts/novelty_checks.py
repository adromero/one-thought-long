"""Exploratory checks on run 2 asked for by the literature review (reports/One Thought Long novelty
check.md). Not preregistered; nothing here changes the PREREG2 verdicts.

1. Meaning-level divergence: chains compared by text embeddings (local Ollama, nomic-embed-text),
   files and lives' replies, A vs B2 with the same permutation test as H2.
2. Mechanical confound: divergence of lives' REPLIES at the same generation (identical words, so
   only history and sampling differ), lexical and semantic, with generation 0 (empty files) as the
   sampling-noise baseline; and the age of the content each condition's files keep.
3. Contagion as a rate: imitation tool-call markup in B2 replies, exposed vs unexposed files.

    .venv/bin/python scripts/novelty_checks.py runs/main2.db main2-43004d370a
"""
from __future__ import annotations

import hashlib
import itertools
import json
import random
import re
import sqlite3
import statistics as st
import sys
import math
import pickle
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OLLAMA = "http://127.0.0.1:11434/api/embed"
MODEL = "nomic-embed-text"
PREFIX = {"nomic-embed-text": "clustering: ", "mxbai-embed-large": "", "embeddinggemma": "task: clustering | query: "}
CONTEXT = {"nomic-embed-text": 2048, "mxbai-embed-large": 512, "embeddinggemma": 2048}
WORD = re.compile(r"[a-z]+")
MARKUP = re.compile(r"<invoke|antml:|mcp__notes|<parameter name=|function_calls", re.I)
LATE = range(20, 40)
RUNS = Path(__file__).resolve().parent.parent / "runs"


class Embedder:
    def __init__(self, model: str = MODEL):
        self.model = model
        self.path = RUNS / f"embed-cache-{model}.pkl"
        self.cache: dict[str, list[float]] = pickle.loads(self.path.read_bytes()) if self.path.exists() else {}

    def save(self):
        self.path.write_bytes(pickle.dumps(self.cache))

    def __call__(self, texts: list[str]) -> list[list[float]]:
        keys = [hashlib.sha1(t.encode()).hexdigest() for t in texts]
        todo = [(k, t) for k, t in dict(zip(keys, texts)).items() if k not in self.cache]
        for i in range(0, len(todo), 64):
            batch = todo[i:i + 64]
            body = json.dumps({"model": self.model, "input": [PREFIX[self.model] + t for _, t in batch],
                               "options": {"num_ctx": CONTEXT[self.model]}, "truncate": True}).encode()
            req = urllib.request.Request(OLLAMA, body, {"Content-Type": "application/json"})
            embs = json.load(urllib.request.urlopen(req, timeout=600))["embeddings"]
            for (k, _), e in zip(batch, embs):
                self.cache[k] = unit(e)
        return [self.cache[k] for k in keys]


def unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def mean_unit(vs: list[list[float]]) -> list[float]:
    return unit([sum(col) / len(vs) for col in zip(*vs)])


def cos_dist(a, b) -> float:
    return 1.0 - sum(x * y for x, y in zip(a, b))


def jaccard(a: set, b: set) -> float:
    u = a | b
    return 1 - len(a & b) / len(u) if u else 0.0


def within(vals: dict[int, object], ids: list[int], dist) -> float:
    return st.fmean(dist(vals[x], vals[y]) for x, y in itertools.combinations(ids, 2))


def permutation(dists: dict[tuple, float], a: list[int], b: list[int], samples=10000, seed=7):
    """dists: (x, y) -> distance already averaged over generations. A - B2 within-group mean."""
    def d(x, y):
        return dists.get((x, y), dists.get((y, x)))

    def w(g):
        return st.fmean(d(x, y) for x, y in itertools.combinations(g, 2))
    obs = w(a) - w(b)
    pool, na, rng = a + b, len(a), random.Random(seed)
    null = [obs]
    for _ in range(samples - 1):
        idx = rng.sample(range(len(pool)), na)
        s = set(idx)
        null.append(w([pool[i] for i in idx]) - w([pool[i] for i in range(len(pool)) if i not in s]))
    null.sort()
    lo, hi = null[int(0.025 * (len(null) - 1))], null[int(0.975 * (len(null) - 1))]
    return obs, lo, hi, w(a), w(b)


def main() -> int:
    db, run = sys.argv[1], sys.argv[2]
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    retired = {json.loads(t)["chain"] for (t,) in c.execute(
        "SELECT text FROM protocol_log WHERE run=? AND kind='retire'", (run,))}
    chains = {r[0]: (r[1], r[2]) for r in c.execute("SELECT id, condition, k FROM chains WHERE run=?", (run,))}
    drawn = set()
    out = {}
    for ch, g, words, o in c.execute("SELECT chain, generation, words, output FROM lives WHERE run=? "
                                     "AND status='done'", (run,)):
        out[(ch, g)] = o or ""
        drawn.update(w.lower() for w in json.loads(words))
    vers = dict(c.execute("SELECT v.id, v.text FROM line_versions v JOIN lines l ON l.id=v.line "
                          "JOIN chains ch ON ch.id=l.chain WHERE ch.run=?", (run,)))
    born = dict(c.execute("SELECT v.id, lv.generation FROM line_versions v JOIN lives lv ON lv.id=v.life "
                          "JOIN lines l ON l.id=v.line JOIN chains ch ON ch.id=l.chain WHERE ch.run=?", (run,)))
    snaps = {(ch, g): json.loads(vids) for ch, g, vids in c.execute(
        "SELECT s.chain, s.generation, s.version_ids FROM snapshots s JOIN chains ch ON ch.id=s.chain "
        "WHERE ch.run=?", (run,))}
    emb = Embedder()
    words = lambda t: {w for w in WORD.findall(t.lower()) if w not in drawn}
    report = {"run": run, "model": MODEL, "late_generations": [LATE[0], LATE[-1]]}

    for k in (2, 4, 8):
        A = sorted(x for x, (cond, kk) in chains.items() if cond == "A" and kk == k and x not in retired)
        B = sorted(x for x, (cond, kk) in chains.items() if cond == "B2" and kk == k)
        res = {}
        fd = {}
        for g in LATE:
            vec = {}
            for x in A + B:
                lines = [vers[v] for v in snaps.get((x, g), [])]
                if lines:
                    vec[x] = mean_unit(emb(lines))
            for x, y in itertools.combinations(A + B, 2):
                if x in vec and y in vec:
                    fd[(x, y)] = fd.get((x, y), 0.0) + cos_dist(vec[x], vec[y]) / len(LATE)
        res["file_semantic"] = permutation(fd, A, B)
        for label, gens in (("g0", [0]), ("late", list(LATE))):
            lex, sem = {}, {}
            for g in gens:
                ids = [x for x in A + B if (x, g) in out]
                ws = {x: words(out[(x, g)]) for x in ids}
                vs = dict(zip(ids, emb([out[(x, g)] for x in ids])))
                for x, y in itertools.combinations(ids, 2):
                    lex[(x, y)] = lex.get((x, y), 0.0) + jaccard(ws[x], ws[y]) / len(gens)
                    sem[(x, y)] = sem.get((x, y), 0.0) + cos_dist(vs[x], vs[y]) / len(gens)
            res[f"reply_lexical_{label}"] = permutation(lex, A, B)
            res[f"reply_semantic_{label}"] = permutation(sem, A, B)
        ages = {}
        for name, grp in (("A", A), ("B2", B)):
            vals = []
            for x in grp:
                for v in snaps.get((x, 39), []):
                    vals.append(39 - born[v])
            ages[name] = {"mean": round(st.fmean(vals), 2), "share_last_k_generations":
                          round(sum(a < k for a in vals) / len(vals), 3)}
        res["content_age_g39"] = ages
        emb.save()
        report[f"k={k}"] = {name: ({"A_minus_B2": round(v[0], 4), "band": [round(v[1], 4), round(v[2], 4)],
                                     "within_A": round(v[3], 4), "within_B2": round(v[4], 4)}
                                    if isinstance(v, tuple) else v) for name, v in res.items()}

    rows = c.execute("SELECT l.prompt, l.output FROM lives l JOIN chains ch ON ch.id=l.chain WHERE l.run=? "
                     "AND ch.condition='B2' AND l.status='done'", (run,)).fetchall()
    exp = [bool(MARKUP.search(o or "")) for p, o in rows if MARKUP.search(p or "")]
    une = [bool(MARKUP.search(o or "")) for p, o in rows if not MARKUP.search(p or "")]
    report["contagion_B2"] = {"exposed": [sum(exp), len(exp)], "unexposed": [sum(une), len(une)],
                              "rate_exposed": round(sum(exp) / len(exp), 4) if exp else None,
                              "rate_unexposed": round(sum(une) / len(une), 5) if une else None}
    if exp and une and sum(une):
        report["contagion_B2"]["ratio"] = round((sum(exp) / len(exp)) / (sum(une) / len(une)), 1)
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
