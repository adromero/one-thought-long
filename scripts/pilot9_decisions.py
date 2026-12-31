"""Apply the pilot-9 decision rules (notes/run3-codex-plan.md, adapted now that the shell is off) to a
finished Codex pilot:
  1. at least 90% of lives finish without a service error (first attempt), and tool calls valid at
     least 80% of the time, an error from the notes file counting as invalid ("Error: ..."; an
     over-limit refusal is not invalid, as PREREG3L Amendment 1);
  2. calls to Codex's built-in tools (exec, wait, user messaging) in under 10% of lives, else review;
  3. every frame check passes.

    .venv/bin/python scripts/pilot9_decisions.py runs/pilot9.db pilot9-<id>
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

NOTES_ITEMS = {"agent_message", "mcp_tool_call", "reasoning", "result", "error"}


def decide(conn, run: str) -> dict:
    lives = conn.execute("SELECT l.status, c.condition, l.transcript FROM lives l JOIN chains c ON c.id=l.chain "
                         "WHERE l.run=?", (run,)).fetchall()
    done = [r for r in lives if r[0] == "done"]
    failed = sum(r[0] == "failed" for r in lives)
    calls = valid = builtin_lives = 0
    for _, cond, tr in done:
        steps = json.loads(tr or "[]")
        mcp = [s for s in steps if s.get("type") == "mcp_tool_call"]
        calls += len(mcp)
        for s in mcp:
            text = " ".join(c.get("text", "") for c in ((s.get("result") or {}).get("content") or []))
            valid += not text.startswith("Error") and not s.get("error")
        builtin_lives += any(s.get("type") not in NOTES_ITEMS for s in steps)
    checked, passed = conn.execute("SELECT COUNT(*), COALESCE(SUM(passed),0) FROM frame_checks f JOIN lives l ON "
                                   "l.id=f.life WHERE l.run=?", (run,)).fetchone()
    first_try = len(done) / (len(done) + failed) if done else 0.0
    r1 = first_try >= 0.9 and (calls == 0 or valid / calls >= 0.8)
    r2 = builtin_lives / len(done) < 0.1 if done else False
    r3 = checked > 0 and passed == checked
    return {"run": run, "lives_done": len(done), "failed_attempts": failed, "first_try_share": first_try,
            "notes_tool_calls": calls, "tool_valid_share": valid / calls if calls else None,
            "lives_using_builtin_tools": builtin_lives, "frame_checks": [checked, passed],
            "rule1": r1, "rule2": r2, "rule3": r3,
            "decision": "proceed" if r1 and r3 and r2 else "review" if r1 and r3 else "stop: revise before a main run"}


def main() -> int:
    db, run = sys.argv[1], sys.argv[2]
    result = decide(sqlite3.connect(f"file:{db}?mode=ro", uri=True), run)
    out = Path(__file__).resolve().parent.parent / "runs" / "review"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{run}.decisions.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
