"""A life's contribution (run 3L): what it wrote, wherever it wrote it.

Some models put their writing in the file and reply "Done."; others reply at length and barely touch
the file; some paste the tool's result (the rendered file) back into their reply. So a life's
contribution is its reply with pasted tool results, tool-call markup and bare tool messages removed,
followed by the text of every line version the life itself created.
"""
from __future__ import annotations

import re
import sqlite3

_RENDER = re.compile(r"(?ms)^notes\.txt\n.*?^\((?:empty[^)\n]*|\d+(?: of \d+)? bytes used)\)[ \t]*$\n?"
                     r"(?:^(?:\d+ bytes remaining\.?|No byte limit\.?)[ \t]*$\n?)?")
_FOOTER = re.compile(r"(?m)^[ \t]*(?:\(\d+(?: of \d+)? bytes used\)|\d+ bytes remaining\.?|No byte limit\.?)[ \t]*$")
_MARKUP = re.compile(r"(?m)^[ \t]*\[TOOL_CALLS\].*$|(?s:<tool_call>.*?</tool_call>)")
_TOOL_MESSAGE = re.compile(r"(?m)^(?:Done\.|Error: [^\n]*|Rejected: [^\n]*)[ \t]*$")


def clean_reply(text: str | None) -> str:
    t = text or ""
    t = _MARKUP.sub("", t)
    t = _RENDER.sub("", t)
    t = _FOOTER.sub("", t)
    t = _TOOL_MESSAGE.sub("", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def contribution(conn: sqlite3.Connection, life: int, output: str | None) -> str:
    written = [r[0] for r in conn.execute("SELECT text FROM line_versions WHERE life=? ORDER BY created_seq", (life,))]
    return "\n".join(p for p in [clean_reply(output), *written] if p.strip())
