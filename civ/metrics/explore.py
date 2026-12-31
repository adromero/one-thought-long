"""Exploratory measures for designing the next run (not preregistered for main-978a23baca).

The locked measures count verbatim n-grams against lives' replies, so a file that keeps a
one-line catalogue entry for every past life scores as having lost them. These measures ask
instead whether each past life can still be identified in the file, and how much of the file is
still as its author wrote it.

- reference: life j is referenced in a file if some line contains at least `need` of j's four
  drawn words, or j's title (the first line of its reply, if short, without a leading article).
  Catalogues often shrink an entry to its title. A title is used only if no other life in the
  chain has the same one, so generic titles ("Four Words") cannot match many lives. Coverage(g) is the share of the chain's lives 0..g referenced in its file at g.
  Null coverage uses the words drawn at the same generation by a different chain, which that
  chain's lives never saw; it estimates how often the test fires by chance.
- density: referenced lives per KB of file. Catalogues hold many lives in few bytes.
- edit fidelity: share of a line's word 4-grams found in the text of its root versions (the
  versions it descends from that have no parents), byte-weighted over the file. Text written
  once and left alone scores 1, whoever wrote it; text rewritten after it was written scores less.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from functools import lru_cache

WORD = re.compile(r"[a-z]+")
TITLE_WORD = re.compile(r"[a-z0-9]+")
SUFFIXES = ("", "s", "es", "ed", "d", "ing", "er", "ers", "ly")


def tokens(text: str) -> set[str]:
    return set(WORD.findall(text.lower()))


def has_word(toks: set[str], word: str) -> bool:
    w = word.lower()
    return any(w + s in toks for s in SUFFIXES) or (w.endswith("e") and w[:-1] + "ing" in toks)


def referenced(line_tokens: list[set[str]], words: list[str], need: int = 3) -> bool:
    return any(sum(has_word(t, w) for w in words) >= need for t in line_tokens)


def norm(text: str) -> str:
    return " ".join(TITLE_WORD.findall(text.lower()))


def title_of(output: str | None) -> str | None:
    for raw in (output or "").splitlines():
        t = norm(raw)
        if not t:
            continue
        t = re.sub(r"^(the|a|an) ", "", t)
        return t if 2 <= len(t.split()) <= 8 and len(t) >= 8 else None
    return None


def grams(text: str, n: int = 4) -> set[tuple[str, ...]]:
    w = WORD.findall(text.lower())
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


class Explorer:
    def __init__(self, conn: sqlite3.Connection, run: str):
        self.conn, self.run = conn, run
        self.versions = {r[0]: (r[1], json.loads(r[2])) for r in conn.execute(
            "SELECT v.id, v.text, v.parent_version_ids FROM line_versions v JOIN lines l ON l.id=v.line "
            "JOIN chains c ON c.id=l.chain WHERE c.run=?", (run,))}
        self.snap = {(r[0], r[1]): json.loads(r[2]) for r in conn.execute(
            "SELECT s.chain, s.generation, s.version_ids FROM snapshots s JOIN chains c ON c.id=s.chain "
            "WHERE c.run=?", (run,))}
        self.words = {(r[0], r[1]): json.loads(r[2]) for r in conn.execute(
            "SELECT chain, generation, words FROM lives WHERE run=? AND status='done'", (run,))}
        self.titles = {(r[0], r[1]): title_of(r[2]) for r in conn.execute(
            "SELECT chain, generation, output FROM lives WHERE run=? AND status='done'", (run,))}
        seen = defaultdict(int)
        for (chain, _), t in self.titles.items():
            if t is not None:
                seen[(chain, t)] += 1
        self.titles = {key: (t if t is not None and seen[(key[0], t)] == 1 else None)
                       for key, t in self.titles.items()}
        self.chains = {r[0]: dict(zip(("id", "condition", "k", "index"), r)) for r in conn.execute(
            "SELECT id, condition, k, chain_index FROM chains WHERE run=?", (run,))}

    @lru_cache(maxsize=None)
    def roots(self, vid: int) -> frozenset[int]:
        parents = self.versions[vid][1]
        if not parents:
            return frozenset([vid])
        return frozenset().union(*(self.roots(p) for p in parents))

    def file(self, chain: int, g: int) -> list[str]:
        return [self.versions[v][0] for v in self.snap.get((chain, g), [])]

    def coverage(self, chain: int, g: int, need: int = 3, null_chain: int | None = None) -> float | None:
        lines = self.file(chain, g)
        if not lines:
            return None if (chain, g) not in self.snap else 0.0
        source = null_chain if null_chain is not None else chain
        hits = self._hits(lines, source, g, need)
        return sum(hits) / len(hits) if hits else None

    def _hits(self, lines: list[str], source: int, g: int, need: int) -> list[bool]:
        toks = [tokens(t) for t in lines]
        normed = [" " + norm(t) + " " for t in lines]
        out = []
        for j in range(g + 1):
            if (source, j) not in self.words:
                continue
            title = self.titles.get((source, j))
            out.append(referenced(toks, self.words[(source, j)], need)
                       or (title is not None and any(f" {title} " in n for n in normed)))
        return out

    def density(self, chain: int, g: int, need: int = 3) -> float | None:
        lines = self.file(chain, g)
        size = sum(len(t.encode()) + 1 for t in lines)
        if not size:
            return None
        return sum(self._hits(lines, chain, g, need)) / (size / 1000)

    def edit_fidelity(self, chain: int, g: int) -> float | None:
        num = den = 0.0
        for v in self.snap.get((chain, g), []):
            text = self.versions[v][0]
            gr = grams(text)
            if not gr:
                continue
            root_grams = set().union(*(grams(self.versions[r][0]) for r in self.roots(v)))
            weight = len(text.encode())
            num += weight * len(gr & root_grams) / len(gr)
            den += weight
        return num / den if den else None


def summarise(conn: sqlite3.Connection, run: str, generations=(9, 19, 29, 39), need: int = 3) -> dict:
    ex = Explorer(conn, run)
    by_group = defaultdict(list)
    for ch in ex.chains.values():
        if ch["condition"] == "C2":
            continue
        by_group[(ch["condition"], ch["k"])].append(ch)
    out = {}
    for (cond, k), chains in sorted(by_group.items(), key=lambda x: (x[0][0], x[0][1] or 0)):
        rows = {}
        for g in generations:
            cov, null, dens, edit = [], [], [], []
            for ch in chains:
                other = next(c for c in chains if c["index"] == (ch["index"] + 1) % len(chains))
                cov.append(ex.coverage(ch["id"], g, need))
                null.append(ex.coverage(ch["id"], g, need, null_chain=other["id"]))
                dens.append(ex.density(ch["id"], g, need))
                edit.append(ex.edit_fidelity(ch["id"], g))
            mean = lambda xs: (sum(x for x in xs if x is not None) / len([x for x in xs if x is not None])
                               if any(x is not None for x in xs) else None)
            rows[g] = {"coverage": mean(cov), "null_coverage": mean(null), "density": mean(dens),
                       "edit_fidelity": mean(edit)}
        out[f"{cond} k={k}"] = rows
    return out
