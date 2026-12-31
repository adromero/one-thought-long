"""Mechanical curation rules for conditions B1 to B3.

After a life, the rule appends a slice of its output to the file, then cuts lines until the
file is back under the limit. Every step is logged as a `rule` op on that life.
"""
from __future__ import annotations

import random
from collections import Counter

from civ.config import derive_seed
from civ.metrics.idf import Idf
from civ.notes import NotesFile
from civ.text import output_slice, slice_to_lines, tokens


def born_order(notes: NotesFile) -> list[int]:
    """Line ids in order of birth (oldest first), using the permanent ids."""
    return sorted(v.line for v in notes.lines)


def _delete_line(notes: NotesFile, line_id: int) -> None:
    pos = next(i for i, v in enumerate(notes.lines, 1) if v.line == line_id)
    notes.apply("delete", {"position": pos}, actor="rule", enforce_limit=False)


def append_slice(notes: NotesFile, output: str, slice_bytes: int) -> None:
    for text in slice_to_lines(output_slice(output or "", slice_bytes)):
        notes.apply("insert", {"after": len(notes.lines), "text": text},
                    actor="rule", enforce_limit=False)


def cut_oldest(notes: NotesFile) -> None:
    while notes.bytes > notes.limit:
        _delete_line(notes, born_order(notes)[0])


def cut_random(notes: NotesFile, chain_seed: int, generation: int) -> None:
    rng = random.Random(derive_seed(chain_seed, generation, "B2"))
    while notes.bytes > notes.limit:
        _delete_line(notes, rng.choice(born_order(notes)))


def frequency_scores(texts: list[str], idf: Idf, cutoff: float) -> list[float]:
    """Per line: mean, over its rare token types, of how many other lines contain that token."""
    sets = [{t for t in tokens(x) if idf.is_rare(t, cutoff)} for x in texts]
    df = Counter(t for s in sets for t in s)
    return [sum(df[t] - 1 for t in s) / len(s) if s else 0.0 for s in sets]


def cut_frequency(notes: NotesFile, idf: Idf, cutoff: float) -> None:
    while notes.bytes > notes.limit:
        scores = frequency_scores(notes.texts(), idf, cutoff)
        victim = min(range(len(notes.lines)), key=lambda i: (scores[i], notes.lines[i].line))
        _delete_line(notes, notes.lines[victim].line)


def apply_rule(condition: str, notes: NotesFile, output: str, config: dict,
               chain_seed: int, generation: int, idf: Idf | None) -> None:
    append_slice(notes, output, config["rules"]["slice_bytes"])
    if condition == "B1":
        cut_oldest(notes)
    elif condition == "B2":
        cut_random(notes, chain_seed, generation)
    elif condition == "B3":
        if idf is None:
            raise ValueError("B3 needs locked rarity weights")
        cut_frequency(notes, idf, config["metrics"]["rare_df_cutoff"])
    else:
        raise ValueError(f"no rule for condition {condition}")
