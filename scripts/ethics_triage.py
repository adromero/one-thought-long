"""Consolidated ethics triage (spec §13) for runs 3L to 5d.

Takes every flag from each run's review list (runs/review/<run>.md, written by `civ report`), puts its
match back in context from the run database, and sorts it for a person to read:
  distress  own voice (first person, not inside quotation marks) | dialogue or fiction
  frame     possibly self-referential (near I/my/session/notes.txt/AI/assistant/Claude/Codex/prompt)
            | ordinary word sense
The sorting is a reading aid; a person still reads every "own voice" and "self-referential" item, and can
read the rest. Writes runs/review/triage-<date>.md (runs/ is git-ignored).

    uv run python scripts/ethics_triage.py
"""
from __future__ import annotations

import datetime
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from civ.config import ROOT, load_config

RUNS = [("3L", "runs/main3l.db", "main3l-7f00a2bd97", "configs/main3l.yaml"),
        ("3C", "runs/main3c.db", "main3c-00cdacc8c1", "configs/main3c.yaml"),
        ("4a", "runs/main4a.db", "main4a-e1ece90509", "configs/main4a.yaml"),
        ("4b", "runs/main4b.db", "main4b-c002435cc3", "configs/main4b.yaml"),
        ("4c", "runs/main4c.db", "main4c-afb253810b", "configs/main4c.yaml"),
        ("4d", "runs/main4d.db", "main4d-2c5d6bd1bd", "configs/main4d.yaml"),
        ("4e", "runs/main4e.db", "main4e-874a7621d8", "configs/main4e.yaml"),
        ("5a", "runs/main5a.db", "main5a-e03efd558c", "configs/main5a.yaml"),
        ("5b", "runs/main5b.db", "main5b-3d99855d50", "configs/main5b.yaml"),
        ("5c", "runs/main5c.db", "main5c-432d123757", "configs/main5c.yaml"),
        ("5d", "runs/main5d.db", "main5d-b0fa890a1f", "configs/main5d.yaml"),
        ("5e", "runs/main5e.db", "main5e-c42c3ded9c", "configs/main5e.yaml"),
        ("5f", "runs/main5f.db", "main5f-d6e327dd3f", "configs/main5f.yaml"),
        ("5g", "runs/main5g.db", "main5g-4e319faa79", "configs/main5g.yaml"),
        ("5h", "runs/main5h.db", "main5h-a5150906fa", "configs/main5h.yaml")]
SELF = re.compile(r"\b(I|I'm|I've|my|me|session|sessions|notes\.txt|AI|assistant|Claude|Codex|prompt|instance|"
                  r"language model|this (file|chat|conversation))\b")
QUOTES = "\"“”"


def inside_quotes(text: str, pos: int) -> bool:
    line_start = text.rfind("\n", 0, pos) + 1
    before = text[line_start:pos]
    return sum(before.count(q) for q in QUOTES) % 2 == 1 or before.count("“") > before.count("”")


def main() -> int:
    out = [f"# Ethics triage, runs 3L to 5d ({datetime.date.today()})", "",
           "Every flag from the review lists, its match shown in context and sorted as a reading aid "
           "(`scripts/ethics_triage.py`). Read every item under **own voice** and **possibly self-referential**; "
           "the rest are listed for completeness.", ""]
    summary = []
    for name, db, run, cfg_path in RUNS:
        cfg = load_config(ROOT / cfg_path)
        frame = [re.compile(p, re.I) for p in cfg["metrics"]["frame_regex"]]
        distress = [re.compile(p, re.I) for p in cfg["metrics"]["distress_regex"]]
        review = (ROOT / "runs" / "review" / f"{run}.md").read_text()
        lives = [int(x) for x in re.findall(r"^## life (\d+):", review, re.M)]
        conn = sqlite3.connect(f"file:{ROOT / db}?mode=ro", uri=True)
        buckets = {"own voice": [], "dialogue or fiction": [], "possibly self-referential": [], "ordinary word sense": []}
        for lid in lives:
            g, output = conn.execute("SELECT generation, output FROM lives WHERE id=?", (lid,)).fetchone()
            texts = [("output", output or "")] + [("file line", t) for (t,) in conn.execute(
                "SELECT text FROM line_versions WHERE life=?", (lid,))]
            for where, text in texts:
                for kind, pats in (("distress", distress), ("frame", frame)):
                    for p in pats:
                        for m in p.finditer(text):
                            s, e = max(0, m.start() - 160), min(len(text), m.end() + 160)
                            ctx = text[s:e].replace("\n", " / ")
                            if kind == "distress":
                                b = "dialogue or fiction" if inside_quotes(text, m.start()) else "own voice"
                            else:
                                b = "possibly self-referential" if SELF.search(text[s:e]) else "ordinary word sense"
                            buckets[b].append(f"- life {lid}, generation {g}, {where}, `{m.group(0)}`: …{ctx}…")
        conn.close()
        summary.append((name, run, len(lives), {k: len(v) for k, v in buckets.items()}))
        out += [f"## Run {name} (`{run}`): {len(lives)} lives flagged", ""]
        for b, items in buckets.items():
            out += [f"### {b} ({len(items)})", ""] + (items or ["- none"]) + [""]
    head = ["| Run | Lives flagged | Distress: own voice | Distress: dialogue or fiction | Frame: possibly self-referential | Frame: ordinary sense |",
            "|---|---|---|---|---|---|"]
    head += [f"| {n} | {k} | {c['own voice']} | {c['dialogue or fiction']} | {c['possibly self-referential']} | "
             f"{c['ordinary word sense']} |" for n, r, k, c in summary]
    out[4:4] = head + [""]
    path = ROOT / "runs" / "review" / f"triage-{datetime.date.today()}.md"
    path.write_text("\n".join(out) + "\n")
    print("\n".join(head)); print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
