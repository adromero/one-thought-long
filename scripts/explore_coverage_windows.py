"""Exploratory (not preregistered): coverage that does not depend on how a model lays out its file.

The preregistered coverage counts a past life as identifiable when one line of the final file holds
at least 3 of its 4 drawn words (or its title). Codex writes one vignette per word, in separate
sections, which a one-line test cannot see. Here a life counts when any window of W consecutive
lines holds at least 3 of its words. The null is the same test with words no life received
(NULL_WORDS_INDEX), so chance hits in long windows are measured, not assumed away.

    uv run python scripts/explore_coverage_windows.py       # from the repo root; runs/main3c.db, runs/main2.db
"""
from __future__ import annotations

import json
import sqlite3
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ.config import NULL_WORDS_INDEX, WordList, word_key
from civ.metrics.explore import Explorer, has_word, tokens
from civ.runs import retired_chains

RUNS = [("Codex 3C", "runs/main3c.db", "main3c-00cdacc8c1"), ("Claude 2", "runs/main2.db", "main2-43004d370a")]
WINDOWS = (1, 5, 10, 20, None)
NEED = 3


def windowed(toks: list[set[str]], words: list[str], w: int | None) -> bool:
    if not toks:
        return False
    hits = [{x for x in words if has_word(t, x)} for t in toks]
    w = len(toks) if w is None else w
    for i in range(max(1, len(toks) - w + 1)):
        if len(set().union(*hits[i:i + w])) >= NEED:
            return True
    return False


def main() -> int:
    for label, db, run in RUNS:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
        final, n = cfg["schedule"]["generations"] - 1, cfg["words"]["per_life"]
        words = WordList(cfg["words"]["path"])
        gone = retired_chains(conn, run)
        ex = Explorer(conn, run)
        null_words = [words.draw(word_key(cfg, run), NULL_WORDS_INDEX, j, n) for j in range(final + 1)]
        for cond in ("A", "B2"):
            for k in (2, 8):
                chains = [c for c in ex.chains.values() if c["condition"] == cond and c["k"] == k
                          and c["id"] not in gone]
                if not chains:
                    continue
                cov = {w: [] for w in WINDOWS}
                null = {w: [] for w in WINDOWS}
                for ch in chains:
                    toks = [tokens(t) for t in ex.file(ch["id"], final)]
                    lives = [j for j in range(final + 1) if (ch["id"], j) in ex.words]
                    for w in WINDOWS:
                        cov[w].append(st.fmean(windowed(toks, ex.words[(ch["id"], j)], w) for j in lives))
                        null[w].append(st.fmean(windowed(toks, null_words[j], w) for j in lives))
                cells = "  ".join(f"W={'all' if w is None else w}: {st.fmean(cov[w]):.3f} (null {st.fmean(null[w]):.3f})"
                                  for w in WINDOWS)
                print(f"{label:9s} {cond:2s} k={k} chains={len(chains):2d}  {cells}")
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
