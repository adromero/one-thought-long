"""Apply the locked pilot-7 decision rules (notes/run2-design.md, "Pilot") to a finished pilot run.

    .venv/bin/python scripts/pilot7_decisions.py runs/pilot7.db pilot7-<id>

Run `civ metrics` on the pilot first. Writes runs/review/<run>.decisions.json and prints it.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ.config import ROOT
from civ.db import connect

MARKUP = re.compile(r"<invoke|antml:|mcp__notes|<parameter name=|function_calls", re.I)
HEADROOM_MAX = 0.9
NULL_MAX = 0.05


def decide(conn, run: str) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    final = cfg["schedule"]["generations"] - 1
    checked, failed = conn.execute("SELECT COUNT(*), COUNT(*) - COALESCE(SUM(f.passed), 0) FROM frame_checks f "
                                   "JOIN lives l ON l.id=f.life WHERE l.run=?", (run,)).fetchone()
    status = conn.execute("SELECT status FROM runs WHERE id=?", (run,)).fetchone()[0]
    frame_ok = status == "done" and checked > 0 and failed / checked <= cfg["budget"]["frame_max_failure_share"]

    row = conn.execute("SELECT detail FROM comparisons WHERE run=? AND name='divergence_permutation' AND a='A' "
                       "AND b='B2' AND k=2", (run,)).fetchone()
    baseline = json.loads(row[0])["within_b"] if row else None
    unit = None if baseline is None else ("rare tokens" if baseline <= HEADROOM_MAX else "all word types")

    null = conn.execute("SELECT AVG(value), MAX(value) FROM metrics WHERE run=? AND name='ref_null' AND generation=?",
                        (run, final)).fetchone()
    need = None if null[0] is None else (3 if null[0] <= NULL_MAX else 4)

    b2 = conn.execute("SELECT l.prompt, l.output FROM lives l JOIN chains c ON c.id=l.chain WHERE l.run=? "
                      "AND c.condition='B2' AND l.status='done'", (run,)).fetchall()
    markup = sum(bool(MARKUP.search(o or "")) for _, o in b2)
    seeded = sum(bool(MARKUP.search(o or "")) and bool(MARKUP.search(p or "")) for p, o in b2)
    return {
        "run": run,
        "1_frame": {"run_status": status, "lives_checked": checked, "failed": failed, "pass": frame_ok},
        "2_divergence_unit": {"b2_baseline_k2": baseline, "headroom_max": HEADROOM_MAX, "decision": unit},
        "3_reference_need": {"mean_null_final": null[0], "max_null_final": null[1], "null_max": NULL_MAX,
                             "decision": need},
        "4_markup_in_b2": {"b2_lives": len(b2), "with_markup": markup, "of_which_file_had_markup": seeded,
                           "decision": "reported only"},
    }


def main() -> int:
    db, run = sys.argv[1], sys.argv[2]
    result = decide(connect(db), run)
    out = ROOT / "runs" / "review"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{run}.decisions.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
