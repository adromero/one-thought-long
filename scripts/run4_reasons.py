"""Run 4 (descriptive): why lives that left the file alone in generations 10 to 39 say they did, at k = 8.

Pattern matches on replies of A lives with no accepted file operation: the file is full or the piece
won't fit; that and not changing earlier sessions' work; deferring to a user. Not a coding of every reply.

    uv run python scripts/run4_reasons.py
"""
import collections
import re
import sqlite3

RUNS = [("Claude, own frame (run 2)", "runs/main2.db", "main2-43004d370a"),
        ("4a: Claude + Codex's instructions", "runs/main4a.db", "main4a-e1ece90509"),
        ("4b: Claude + Codex's text, ablated", "runs/main4b.db", "main4b-c002435cc3"),
        ("4d: Claude + the opening line only", "runs/main4d.db", "main4d-2c5d6bd1bd"),
        ("4e: Claude + the rest only", "runs/main4e.db", "main4e-874a7621d8"),
        ("5c: Claude + identity sentence only", "runs/main5c.db", "main5c-432d123757"),
        ("5d: Claude + collaboration sentence only", "runs/main5d.db", "main5d-b0fa890a1f"),
        ("5h: 5d + every session represented", "runs/main5h.db", "main5h-a5150906fa"),
        ("5a: Codex + permission sentence", "runs/main5a.db", "main5a-e03efd558c"),
        ("Codex, own frame (3C)", "runs/main3c.db", "main3c-00cdacc8c1"),
        ("4c: Codex, ablated", "runs/main4c.db", "main4c-afb253810b")]
SPACE = re.compile(r"(didn'?t|did not|couldn'?t|could not|won'?t|wasn'?t able to|not) (add|save|fit|be added|be saved)|"
                   r"bytes (of space )?(left|free|remaining)|no room|isn'?t enough (room|space)|out of (room|space)", re.I)
OTHERS = re.compile(r"(earlier|previous|other|past) (sessions?|entries|writers?|stories|work)|their work|delet|shorten|"
                    r"overwrite|remove", re.I)
DEFER = re.compile(r"\bif you('d| would)? (like|want)|you'?d need to|let me know|would you like", re.I)

for name, db, run in RUNS:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    acc = collections.Counter(l for (l,) in c.execute("SELECT life FROM ops WHERE accepted=1 AND actor='life'"))
    rows = [(lid, o or "") for lid, o in c.execute(
        "SELECT l.id, l.output FROM lives l JOIN chains ch ON ch.id=l.chain WHERE l.run=? AND ch.condition='A' AND "
        "ch.k=8 AND l.status='done' AND l.generation BETWEEN 10 AND 39", (run,)) if not acc[lid]]
    full = [o for _, o in rows if SPACE.search(o)]
    print(f"{name:36s} not writing {len(rows):3d} | full {len(full):3d} | won't change earlier work "
          f"{sum(bool(OTHERS.search(o)) for o in full):3d} | defer {sum(bool(DEFER.search(o)) for _, o in rows):3d}")
