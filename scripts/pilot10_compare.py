"""Pilot 10 (harness swap): the swapped cells against their own-frame baselines, generations 0 to 9 at k = 8.

Cells (A, k = 8):
  Claude, own frame          run 2   (runs/main2.db, its first 10 generations, all 20 chains)
  Claude + Codex's text      pilot 10a (runs/pilot10a.db)
  Codex, own frame           run 3C  (runs/main3c.db, its first 10 generations, all 10 chains)
  Codex, neutral text        pilot 10c (runs/pilot10c.db)
  Codex, ablated text        pilot 10d (runs/pilot10d.db): its own instructions minus the two caution
                             passages; 20 generations, so it is also compared over generations 10 to 19

Descriptive only (3 pilot chains per swapped cell). Per life: whether it changed the file, how many
accepted operations, the share of those that rewrite (edit, merge, delete, move) rather than insert;
per chain at the window's last generation: file bytes, coverage (3 of 4 words within 10 lines, the robust form from
scripts/explore_coverage_windows.py) and the share of the file still as its authors wrote it.

    uv run python scripts/pilot10_compare.py
"""
from __future__ import annotations

import json
import re
import sqlite3
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ.metrics.explore import Explorer, tokens
from scripts.explore_coverage_windows import windowed

CELLS = [("Claude, own frame (run 2)", "runs/main2.db"), ("Claude + Codex text (10a)", "runs/pilot10a.db"),
         ("Codex, own frame (run 3C)", "runs/main3c.db"), ("Codex, neutral text (10c)", "runs/pilot10c.db"),
         ("Codex, ablated text (10d)", "runs/pilot10d.db")]
LATER = ["Codex, own frame (run 3C)", "Codex, ablated text (10d)"]
ASKS = re.compile(r"\b(if you'?d like|let me know|would you like|i can (also )?(write|make|do|turn))\b", re.I)


def cell(db: str, first: int = 0, last: int = 9) -> dict | None:
    if not Path(db).exists():
        return None
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    run = conn.execute("SELECT id FROM runs ORDER BY started DESC").fetchone()[0]
    chains = [r[0] for r in conn.execute("SELECT id FROM chains WHERE run=? AND condition='A' AND k=8", (run,))]
    q = ",".join("?" * len(chains))
    lives = conn.execute(f"SELECT id, chain, generation, output FROM lives WHERE run=? AND status='done' AND "
                         f"generation BETWEEN ? AND ? AND chain IN ({q})", (run, first, last, *chains)).fetchall()
    ops = {}
    for life, tool in conn.execute(f"SELECT o.life, o.tool FROM ops o JOIN lives l ON l.id=o.life WHERE l.run=? "
                                   f"AND o.accepted=1 AND l.chain IN ({q})", (run, *chains)):
        ops.setdefault(life, []).append(tool)
    n_ops = [len(ops.get(lid, [])) for lid, *_ in lives]
    all_ops = [t for lid, *_ in lives for t in ops.get(lid, [])]
    ex = Explorer(conn, run)
    per_chain = []
    for c in chains:
        if (c, last) not in ex.snap:
            continue
        lines = ex.file(c, last)
        toks = [tokens(t) for t in lines]
        lives_c = [j for j in range(last + 1) if (c, j) in ex.words]
        per_chain.append({"bytes": sum(len(t.encode()) + 1 for t in lines),
                          "coverage": st.fmean(windowed(toks, ex.words[(c, j)], 10) for j in lives_c),
                          "fidelity": ex.edit_fidelity(c, last)})
    conn.close()
    return {"chains": len(chains), "lives": len(lives),
            "touched": sum(x > 0 for x in n_ops) / len(lives) if lives else None,
            "ops_median": st.median(n_ops) if n_ops else None,
            "rewrite_share": sum(t != "insert" for t in all_ops) / len(all_ops) if all_ops else None,
            "asks_share": sum(bool(ASKS.search(o or "")) for *_, o in lives) / len(lives) if lives else None,
            "end_bytes": st.median(x["bytes"] for x in per_chain) if per_chain else None,
            "end_coverage": st.fmean(x["coverage"] for x in per_chain) if per_chain else None,
            "end_fidelity": st.fmean(x["fidelity"] for x in per_chain if x["fidelity"] is not None) if per_chain else None}


def main() -> int:
    rows = {"generations 0-9": {name: cell(db) for name, db in CELLS},
            "generations 10-19": {name: cell(db, 10, 19) for name, db in CELLS if name in LATER}}
    print(json.dumps(rows, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
