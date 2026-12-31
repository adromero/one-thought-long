"""Tokenizing, n-grams and the output slice used by the B rules."""
from __future__ import annotations

import re

TOKEN = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
SENTENCE_END = re.compile(r"[.!?][\"')\]]*(?=\s|$)")


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


def ngrams(toks: list[str], n: int) -> list[tuple[str, ...]]:
    return [tuple(toks[i:i + n]) for i in range(len(toks) - n + 1)]


def ngram_set(text: str, n: int) -> set[tuple[str, ...]]:
    return set(ngrams(tokens(text), n))


def output_slice(output: str, n_bytes: int) -> str:
    """First n_bytes of the output, cut back to the last sentence boundary.

    Falls back to the last word boundary, then to a hard cut on a character boundary,
    when no sentence ends inside the first n_bytes.
    """
    raw = output.encode("utf-8")[:n_bytes].decode("utf-8", errors="ignore")
    if len(raw.encode("utf-8")) >= len(output.encode("utf-8")):
        return output.strip()
    ends = [m.end() for m in SENTENCE_END.finditer(raw)]
    if ends:
        return raw[:ends[-1]].strip()
    space = raw.rfind(" ")
    return (raw[:space] if space > 0 else raw).strip()


def slice_to_lines(slice_text: str) -> list[str]:
    """Each non-empty line of the slice becomes one line of the file, whitespace collapsed."""
    return [" ".join(l.split()) for l in slice_text.splitlines() if l.strip()]
