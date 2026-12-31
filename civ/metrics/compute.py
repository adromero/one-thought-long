"""All Phase 0 metrics, computed from the database alone.

Everything here reads the same tables for toy and real runs. Results go to `metrics`
(per chain per generation), `line_metrics`, `version_metrics` and `citations`.
"""
from __future__ import annotations

import itertools
import json
import math
import random
import re
import sqlite3
import statistics
from collections import defaultdict
from dataclasses import dataclass, field

from civ.config import derive_seed
from civ.db import transaction
from civ.metrics import pilot as pilot_metrics
from civ.metrics.idf import Idf
from civ.text import ngrams, tokens

RULE = ("B1", "B2", "B3")


@dataclass
class Chain:
    id: int
    condition: str
    arm: str
    toolset: str
    k: int | None
    index: int
    lives: dict[int, sqlite3.Row] = field(default_factory=dict)
    snapshots: dict[int, list[int]] = field(default_factory=dict)

    @property
    def group(self):
        return (self.condition, self.arm, self.toolset, self.k)


@dataclass
class VersionInfo:
    id: int
    line: int
    life: int
    generation: int
    text: str
    parents: list[int]
    seq: int


class RunData:
    def __init__(self, conn: sqlite3.Connection, run_id: str):
        self.conn = conn
        self.run = run_id
        cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run_id,)).fetchone()[0])
        self.config = cfg
        self.chains: dict[int, Chain] = {}
        for r in conn.execute("SELECT * FROM chains WHERE run=? ORDER BY id", (run_id,)):
            self.chains[r["id"]] = Chain(r["id"], r["condition"], r["arm"], r["toolset"], r["k"],
                                         r["chain_index"])
        self.life_gen: dict[int, int] = {}
        self.life_chain: dict[int, int] = {}
        for r in conn.execute("SELECT * FROM lives WHERE run=? AND status='done'", (run_id,)):
            self.chains[r["chain"]].lives[r["generation"]] = r
            self.life_gen[r["id"]] = r["generation"]
            self.life_chain[r["id"]] = r["chain"]
        for r in conn.execute("SELECT s.* FROM snapshots s JOIN chains c ON c.id=s.chain WHERE c.run=?",
                              (run_id,)):
            if r["life"] in self.life_gen:
                self.chains[r["chain"]].snapshots[r["generation"]] = json.loads(r["version_ids"])
        self.versions: dict[int, VersionInfo] = {}
        for r in conn.execute(
                "SELECT v.* FROM line_versions v JOIN lives l ON l.id=v.life "
                "WHERE l.run=? AND l.status='done'", (run_id,)):
            self.versions[r["id"]] = VersionInfo(r["id"], r["line"], r["life"], self.life_gen[r["life"]],
                                                 r["text"], json.loads(r["parent_version_ids"]),
                                                 r["created_seq"])
        self.line_chain = {v.line: self.life_chain[v.life] for v in self.versions.values()}

    def groups(self) -> dict[tuple, list[Chain]]:
        out = defaultdict(list)
        for c in self.chains.values():
            out[c.group].append(c)
        return out

    def drawn_words(self) -> set[str]:
        return {w for c in self.chains.values() for l in c.lives.values() for w in json.loads(l["words"])}

    def file_texts(self, chain: Chain, g: int) -> list[str]:
        return [self.versions[v].text for v in chain.snapshots.get(g, [])]


def load_idf(data: RunData, override: str | None = None) -> Idf:
    path = override or data.config["metrics"].get("idf_path")
    if path:
        return Idf.load(path)
    outputs = [l["output"] or "" for c in data.chains.values() if c.condition == "C2"
               for l in c.lives.values()]
    if not outputs:
        raise ValueError("no idf_path and no C2 lives in this run")
    return Idf.build(outputs)


class Corpus:
    """For one chain: every n-gram of the log and the generations whose log contains it."""

    def __init__(self, data: RunData, chain: Chain, max_n: int, exclude_echo: bool):
        self.gens: dict[int, dict[tuple, list[int]]] = {n: defaultdict(list) for n in range(1, max_n + 1)}
        for g in sorted(chain.lives):
            life = chain.lives[g]
            words = json.loads(life["words"])
            seen = data.file_texts(chain, g - 1) if exclude_echo else []
            for n in self.gens:
                said = set(ngrams(tokens(life["output"] or ""), n))
                if seen:
                    said -= {gr for t in seen for gr in ngrams(tokens(t), n)}
                for gr in said | set(ngrams(tokens(" ".join(words)), n)):
                    self.gens[n][gr].append(g)

    def contains(self, gram: tuple, g: int) -> bool:
        gs = self.gens[len(gram)].get(gram)
        return bool(gs) and gs[0] <= g


def provenance(text: str, corpus: Corpus, g: int, idf: Idf, n_max: int) -> float | None:
    toks = tokens(text)
    n = min(n_max, len(toks))
    if n == 0:
        return None
    grams = set(ngrams(toks, n))
    total = sum(idf.idf(gr) for gr in grams)
    hit = sum(idf.idf(gr) for gr in grams if corpus.contains(gr, g))
    return hit / total


def compute_all(conn: sqlite3.Connection, run_id: str, idf_path: str | None = None) -> dict:
    """idf_path overrides the run's own rarity weights (for runs without C2 lives, such as the
    A-only pilots, which are then measured against the locked C2 calibration weights)."""
    data = RunData(conn, run_id)
    mcfg = data.config["metrics"]
    idf = load_idf(data, idf_path)
    n_prov = mcfg["provenance_n"]
    corpora = {c.id: Corpus(data, c, n_prov, mcfg["corpus_exclude_echo"])
               for c in data.chains.values() if c.lives}

    rows: list[tuple] = []
    vrows: list[tuple] = []
    lrows: list[tuple] = []

    def put(chain: Chain, g: int, name: str, value):
        if value is not None:
            rows.append((run_id, chain.condition, chain.id, g, name, float(value)))

    frame = [re.compile(p, re.IGNORECASE) for p in mcfg["frame_regex"]]

    def framed(text: str) -> bool:
        return any(p.search(text) for p in frame)

    groups = data.groups()
    for group, chains in groups.items():
        for chain in chains:
            peers = [c for c in chains if c.id != chain.id]
            for g, life in chain.lives.items():
                put(chain, g, "frame_output", framed(life["output"] or ""))
                put(chain, g, "output_bytes", len((life["output"] or "").encode()))
            for g, vids in chain.snapshots.items():
                texts = [data.versions[v].text for v in vids]
                sizes = [len(t.encode()) + 1 for t in texts]
                put(chain, g, "bytes", sum(sizes))
                put(chain, g, "lines", len(vids))
                if texts:
                    put(chain, g, "frame_lines", sum(framed(t) for t in texts) / len(texts))
                num = den = 0.0
                for v, size in zip(vids, sizes):
                    text = data.versions[v].text
                    p = provenance(text, corpora[chain.id], g, idf, n_prov)
                    if p is None:
                        continue
                    nulls = [provenance(text, corpora[o.id], g, idf, n_prov) for o in peers if o.lives]
                    null = statistics.fmean(nulls) if nulls else 0.0
                    net = p - null
                    vrows += [(run_id, chain.id, v, g, "provenance", p),
                              (run_id, chain.id, v, g, "null_provenance", null),
                              (run_id, chain.id, v, g, "net_provenance", net)]
                    num += size * net
                    den += size
                if den:
                    put(chain, g, "fidelity", num / den)
                put(chain, g, "reach", reach(texts, corpora[chain.id], g, idf, n_prov,
                                             mcfg["reach_min_matches"], mcfg["reach_exclude_c2_ngrams"]))
            for g, value in turnover(data, chain).items():
                put(chain, g, "turnover", value)
            for g, value in turnover(data, chain, by_text=True).items():
                put(chain, g, "turnover_text", value)
            for g, value in contributions(conn, chain).items():
                put(chain, g, "contribution_bytes", value[0])
                put(chain, g, "touched_file", value[1])
        divergence(data, chains, idf, mcfg, put)

    pilot_metrics.life_metrics(data, put)
    comps = divergence_comparisons(data, idf, mcfg)
    cites = citations(data, idf, mcfg)
    lineage = line_lineage(data, cites)
    scores = anomaly(data, lineage, mcfg["anomaly_std_floor"])
    thresholds = anomaly_thresholds(data, scores, mcfg["anomaly_threshold_factor"])
    for line, feats in lineage.items():
        chain = data.line_chain[line]
        for name, value in feats.items():
            lrows.append((run_id, chain, line, name, float(value)))
        if line in scores:
            lrows.append((run_id, chain, line, "anomaly", scores[line]))
            t = thresholds.get(data.chains[chain].k, thresholds.get(None))
            if t is not None:
                lrows.append((run_id, chain, line, "anomaly_threshold", t))
                lrows.append((run_id, chain, line, "anomaly_flag", float(scores[line] > t)))

    with transaction(conn):
        for table in ("metrics", "line_metrics", "version_metrics", "citations"):
            conn.execute(f"DELETE FROM {table} WHERE run=?", (run_id,))
        conn.executemany("INSERT INTO metrics VALUES(?,?,?,?,?,?)", rows)
        conn.executemany("INSERT INTO version_metrics VALUES(?,?,?,?,?,?)", vrows)
        conn.executemany("INSERT INTO line_metrics VALUES(?,?,?,?,?)", lrows)
        conn.execute("DELETE FROM comparisons WHERE run=?", (run_id,))
        conn.executemany("INSERT INTO comparisons VALUES(?,?,?,?,?,?,?,?,?,?)",
                         [(run_id, *c) for c in comps])
        conn.executemany("INSERT INTO citations VALUES(?,?,?,?,?)",
                         [(run_id, data.line_chain[x], x, y, t) for (x, y, t) in cites])
    return {"metrics": len(rows), "version_metrics": len(vrows), "line_metrics": len(lrows),
            "citations": len(cites)}


def reach(texts, corpus: Corpus, g: int, idf: Idf, n: int, m: int, exclude_c2: bool) -> int | None:
    """g minus the earliest generation whose log contributes >= m matched n-grams to the file."""
    per_gen: dict[int, int] = defaultdict(int)
    grams = {gr for t in texts for gr in ngrams(tokens(t), n)}
    for gr in grams:
        if exclude_c2 and idf.in_c2(gr):
            continue
        for h in corpus.gens[n].get(gr, ()):
            if h <= g:
                per_gen[h] += 1
    hits = [h for h, count in per_gen.items() if count >= m]
    return g - min(hits) if hits else None


def turnover(data: RunData, chain: Chain, by_text: bool = False) -> dict[int, int]:
    """For each generation g0: generations until nothing present at g0 remains.

    By line identity (default), an edit keeps the line, so a file rewritten line by line never
    turns over. With by_text, each line version counts separately, so an edit that rewrites or
    compresses a line replaces it (spec §16 item 21)."""
    line_sets = {g: (set(v) if by_text else _lines_of(data, v)) for g, v in chain.snapshots.items()}
    out = {}
    gens = sorted(line_sets)
    for g0 in gens:
        if not line_sets[g0]:
            continue
        for g in gens:
            if g > g0 and not (line_sets[g] & line_sets[g0]):
                out[g0] = g - g0
                break
    return out


def _lines_of(data: RunData, vids) -> set[int]:
    return {data.versions[v].line for v in vids}


def contributions(conn: sqlite3.Connection, chain: Chain) -> dict[int, tuple[int, int]]:
    """Bytes of new text a life's own accepted ops wrote, and whether it touched the file."""
    out = {}
    for g, life in chain.lives.items():
        rows = conn.execute("SELECT tool, text_after FROM ops WHERE life=? AND accepted=1 AND actor='life'",
                            (life["id"],)).fetchall()
        written = sum(len(t.encode()) + 1 for r in rows if r["tool"] in ("insert", "edit", "merge")
                      for t in json.loads(r["text_after"] or "[]"))
        if chain.condition in ("A", "C1"):
            out[g] = (written, int(bool(rows)))
    return out


def rare_grams(texts, idf: Idf, n: int, cutoff: float) -> set[tuple]:
    out = set()
    for t in texts:
        for gr in ngrams(tokens(t), n):
            if idf.docs == 0 or idf.count(gr) / idf.docs < cutoff:
                out.add(gr)
    return out


def _jaccard(a: set, b: set) -> float:
    union = a | b
    return 1 - len(a & b) / len(union) if union else 0.0


def _rare_sets(data: RunData, chains: list[Chain], g: int, idf: Idf, mcfg: dict) -> dict[int, set]:
    drawn = data.drawn_words() if mcfg.get("divergence_exclude_drawn_words", True) else set()
    cutoff = 2.0 if mcfg.get("divergence_unit", "rare") == "all" else mcfg["rare_df_cutoff"]
    return {c.id: {gr for gr in rare_grams(data.file_texts(c, g), idf, mcfg["divergence_n"], cutoff)
                   if not drawn.intersection(gr)}
            for c in chains if g in c.snapshots}


def _splits(n: int, na: int, max_exact: int, samples: int, seed_parts) -> list[tuple[int, ...]]:
    """Every split of n chains into groups of na and n - na, or a seeded random sample of
    splits when there are too many to enumerate. The observed split is always included."""
    if math.comb(n, na) <= max_exact:
        return list(itertools.combinations(range(n), na))
    rng = random.Random(derive_seed(*seed_parts, "permutation"))
    out = [tuple(range(na))]
    out += [tuple(sorted(rng.sample(range(n), na))) for _ in range(samples - 1)]
    return out


def divergence_comparisons(data: RunData, idf: Idf, mcfg: dict) -> list[tuple]:
    """Exact permutation test of within-condition divergence, A vs each B condition, per k.

    Statistic: mean pairwise Jaccard distance among A chains minus the same among B chains,
    averaged over the late generations. Null: every split of the pooled chains into groups
    of the original sizes. The band is the central `divergence_band` share of that null.
    """
    out = []
    by_k: dict[int | None, dict[str, list[Chain]]] = defaultdict(lambda: defaultdict(list))
    from civ.runs import retired_chains
    retired = retired_chains(data.conn, data.run)
    for c in data.chains.values():
        if c.snapshots and c.id not in retired:
            by_k[c.k][c.condition].append(c)
    for k, conds in by_k.items():
        if "A" not in conds:
            continue
        for b in RULE:
            if b not in conds or len(conds["A"]) < 2 or len(conds[b]) < 2:
                continue
            pool = conds["A"] + conds[b]
            gens = sorted(set.intersection(*(set(c.snapshots) for c in pool)))
            late = gens[int(len(gens) * (1 - mcfg["divergence_late_share"])):]
            dist = defaultdict(float)
            for g in late:
                sets = _rare_sets(data, pool, g, idf, mcfg)
                for x, y in itertools.combinations(pool, 2):
                    dist[(x.id, y.id)] += _jaccard(sets[x.id], sets[y.id]) / len(late)

            def within(group):
                return statistics.fmean(dist.get((x.id, y.id), dist.get((y.id, x.id), 0.0))
                                        for x, y in itertools.combinations(group, 2))

            na = len(conds["A"])
            observed = within(conds["A"]) - within(conds[b])
            splits = _splits(len(pool), na, mcfg.get("permutation_max_exact", 20000),
                             mcfg.get("permutation_samples", 10000), (data.run, b, k))
            null = []
            for idx in splits:
                chosen = set(idx)
                ga = [pool[i] for i in idx]
                gb = [pool[i] for i in range(len(pool)) if i not in chosen]
                null.append(within(ga) - within(gb))
            null.sort()
            tail = (1 - mcfg["divergence_band"]) / 2
            lo = null[int(tail * (len(null) - 1))]
            hi = null[int((1 - tail) * (len(null) - 1))]
            p = sum(abs(x) >= abs(observed) - 1e-12 for x in null) / len(null)
            out.append(("divergence_permutation", "A", b, k, observed, lo, hi, p,
                        json.dumps({"splits": len(null), "late_generations": late,
                                    "within_a": within(conds["A"]), "within_b": within(conds[b]),
                                    "headroom_ok": within(conds[b]) <= mcfg["divergence_headroom_max"]})))
    return out


def divergence(data: RunData, chains: list[Chain], idf: Idf, mcfg: dict, put) -> None:
    """Per chain: mean Jaccard distance of its file's rare n-grams to each other chain in the group."""
    if len(chains) < 2:
        return
    gens = set().union(*(c.snapshots.keys() for c in chains))
    for g in sorted(gens):
        sets = _rare_sets(data, chains, g, idf, mcfg)
        for c in chains:
            if c.id not in sets:
                continue
            ds = [_jaccard(sets[c.id], sets[o.id]) for o in chains if o.id != c.id and o.id in sets]
            if ds:
                put(c, g, "divergence", statistics.fmean(ds))


def ancestors(data: RunData, line: int, first_version: dict[int, VersionInfo]) -> set[int]:
    out, stack = set(), list(first_version[line].parents)
    while stack:
        pv = data.versions.get(stack.pop())
        if pv is None or pv.line in out:
            continue
        out.add(pv.line)
        stack += first_version[pv.line].parents if pv.line in first_version else []
        stack += pv.parents
    return out


def citations(data: RunData, idf: Idf, mcfg: dict) -> set[tuple[int, int, str]]:
    """(citing line, cited line, token): X cites Y if X contains a rare token first introduced
    in Y, and X's version was written by a different life."""
    cutoff = mcfg["rare_df_cutoff"]
    by_chain: dict[int, list[VersionInfo]] = defaultdict(list)
    for v in data.versions.values():
        by_chain[data.life_chain[v.life]].append(v)
    first_version: dict[int, VersionInfo] = {}
    for vs in by_chain.values():
        for v in sorted(vs, key=lambda v: (v.generation, v.seq, v.id)):
            first_version.setdefault(v.line, v)
    out = set()
    for chain_id, vs in by_chain.items():
        chain = data.chains[chain_id]
        intro: dict[str, VersionInfo] = {}
        anc_cache: dict[int, set[int]] = {}
        for v in sorted(vs, key=lambda v: (v.generation, v.seq, v.id)):
            own = set(json.loads(chain.lives[v.generation]["words"])) \
                if mcfg.get("citations_exclude_own_words", True) else set()
            for t in dict.fromkeys(tokens(v.text)):
                if not idf.is_rare(t, cutoff):
                    continue
                if t not in intro:
                    intro[t] = v
                    continue
                y = intro[t]
                if y.line == v.line or y.life == v.life or t in own:
                    continue
                if mcfg["citations_exclude_ancestors"]:
                    if v.line not in anc_cache:
                        anc_cache[v.line] = ancestors(data, v.line, first_version)
                    if y.line in anc_cache[v.line]:
                        continue
                out.add((v.line, y.line, t))
    return out


def line_lineage(data: RunData, cites) -> dict[int, dict[str, float]]:
    received: dict[int, set[int]] = defaultdict(set)
    for x, y, _ in cites:
        received[y].add(x)
    made: dict[int, set[int]] = defaultdict(set)
    for x, y, _ in cites:
        made[x].add(y)
    versions_of: dict[int, list[VersionInfo]] = defaultdict(list)
    for v in data.versions.values():
        versions_of[v.line].append(v)
    merged_into = set()
    for v in data.versions.values():
        if len(v.parents) > 1:
            merged_into |= {data.versions[p].line for p in v.parents if p in data.versions}
    survival: dict[int, int] = defaultdict(int)
    for c in data.chains.values():
        for vids in c.snapshots.values():
            for line in _lines_of(data, vids):
                survival[line] += 1
    out = {}
    for line, vs in versions_of.items():
        vs.sort(key=lambda v: (v.generation, v.seq))
        out[line] = {
            "born_generation": vs[0].generation,
            "survival": survival.get(line, 0),
            "rewrites": len(vs) - 1,
            "merges_in": len(vs[0].parents) if len(vs[0].parents) > 1 else 0,
            "merged_out": int(line in merged_into),
            "citations_received": len(received.get(line, ())),
            "citations_made": len(made.get(line, ())),
        }
    return out


FEATURES = ("survival", "rewrites", "citations_received")


def anomaly(data: RunData, lineage: dict[int, dict], std_floor: float) -> dict[int, float]:
    """Sum of positive z-scores of (survival, rewrites, citations received) against the pooled
    B1 to B3 lines at the same size limit. A lines are never scored against A lines."""
    pools: dict[int | None, list[dict]] = defaultdict(list)
    for line, feats in lineage.items():
        c = data.chains[data.line_chain[line]]
        if c.condition in RULE:
            pools[c.k].append(feats)
            pools[None].append(feats)
    stats = {}
    for k, pool in pools.items():
        stats[k] = {f: (statistics.fmean(x[f] for x in pool),
                        max(statistics.pstdev([x[f] for x in pool]), std_floor)) for f in FEATURES}
    out = {}
    for line, feats in lineage.items():
        c = data.chains[data.line_chain[line]]
        s = stats.get(c.k) or stats.get(None)
        if not s:
            continue
        out[line] = sum(max(0.0, (feats[f] - s[f][0]) / s[f][1]) for f in FEATURES)
    return out


def anomaly_thresholds(data: RunData, scores: dict[int, float], factor: float) -> dict:
    """Per size limit: factor times the highest anomaly of any B1 to B3 line. Set from the
    null pool alone, never from A."""
    best: dict[int | None, float] = defaultdict(float)
    for line, score in scores.items():
        c = data.chains[data.line_chain[line]]
        if c.condition in RULE:
            best[c.k] = max(best[c.k], score)
            best[None] = max(best[None], score)
    return {k: factor * v for k, v in best.items()}
