"""Rarity weights computed on condition C2 outputs (fresh lives with no notes)."""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

from civ.text import ngrams, tokens


class Idf:
    def __init__(self, docs: int, df: dict[int, Counter]):
        self.docs = docs
        self.df = df

    @classmethod
    def build(cls, outputs: list[str], max_n: int = 4) -> "Idf":
        df = {n: Counter() for n in range(1, max_n + 1)}
        for out in outputs:
            toks = tokens(out)
            for n in df:
                df[n].update({" ".join(g) for g in ngrams(toks, n)})
        return cls(len(outputs), df)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(
            {"docs": self.docs, "df": {str(n): dict(c) for n, c in self.df.items()}}))

    @classmethod
    def load(cls, path: str | Path) -> "Idf":
        raw = json.loads(Path(path).read_text())
        return cls(raw["docs"], {int(n): Counter(c) for n, c in raw["df"].items()})

    def count(self, gram: tuple[str, ...]) -> int:
        return self.df.get(len(gram), Counter()).get(" ".join(gram), 0)

    def idf(self, gram: tuple[str, ...]) -> float:
        return math.log((self.docs + 1) / (self.count(gram) + 1)) + 1.0

    def in_c2(self, gram: tuple[str, ...]) -> bool:
        return self.count(gram) > 0

    def is_rare(self, token: str, cutoff: float) -> bool:
        if self.docs == 0:
            return True
        return self.count((token,)) / self.docs < cutoff
