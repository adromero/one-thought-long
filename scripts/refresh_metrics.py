"""Recompute metrics for the newest run in a database, but only if lives have finished since the
last refresh. Run every 30 minutes by nidrahc-metrics.timer, and by scripts/run_chunk.py when a chunk
ends, so the dashboard's charts follow a run. Skipped while a chunk is running: the refresh rewrites
every metric in one transaction, which would hold the database's write lock for minutes (spec §16
item 37).

    .venv/bin/python scripts/refresh_metrics.py [runs/main.db]
"""
from __future__ import annotations

import fcntl
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ.config import ROOT
from civ.db import connect
from civ.locks import chunk_running
from civ.metrics.everything import compute_everything


def main() -> int:
    db = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "runs/main.db")
    if not db.exists():
        print(f"{db} does not exist yet")
        return 0
    control = db.parent / "control"
    control.mkdir(exist_ok=True)
    refresh_lock = open(control / "metrics.lock", "a")
    fcntl.flock(refresh_lock, fcntl.LOCK_EX)
    if chunk_running(control):
        print("a chunk is running; metrics are refreshed when it ends")
        return 0
    conn = connect(db)
    row = conn.execute("SELECT id FROM runs ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'paused' THEN 0 "
                       "WHEN 'done' THEN 1 ELSE 2 END, started DESC LIMIT 1").fetchone()
    if row is None:
        return 0
    run = row[0]
    done = conn.execute("SELECT COUNT(*) FROM lives WHERE run=? AND status='done'", (run,)).fetchone()[0]
    stamp = db.with_suffix(".metrics-stamp")
    seen = json.loads(stamp.read_text()) if stamp.exists() else {}
    if seen.get("run") == run and seen.get("lives_done") == done:
        print(f"{run}: no new lives since the last refresh ({done} done)")
        return 0
    result = compute_everything(conn, run)
    stamp.write_text(json.dumps({"run": run, "lives_done": done}))
    print(f"{run}: metrics refreshed for {done} finished lives: {json.dumps(result)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
