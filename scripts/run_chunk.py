"""Run one chunk of the main run: whole generations, pausing at the generation boundary that keeps
the sitting within the requested minutes (spec §16 item 34).

Started by nidrahc-chunk.service, which a request file triggers (runs/control/start.json, written by
the dashboard's Start button or by hand). Stopping is the stop file runs/main.db.stop, honoured at
the next generation boundary. A lock file prevents two runs on one database at once.

    .venv/bin/python scripts/run_chunk.py            # uses runs/control/start.json if present

The run is configs/main.yaml on runs/main.db unless NIDRAHC_CONFIG and NIDRAHC_RUN_DB name another
(run 2: configs/main2.yaml on runs/main2.db). Control files and the lock stay in runs/control/.
"""
from __future__ import annotations

import asyncio
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ.config import ROOT, load_config
from civ.locks import wait_for_refresh
from civ.orchestrator import run_phase
from civ.prereg import check

CONTROL = ROOT / "runs" / "control"
DB = os.environ.get("NIDRAHC_RUN_DB", "runs/main.db")
CONFIG = os.environ.get("NIDRAHC_CONFIG", "configs/main.yaml")


def main() -> int:
    CONTROL.mkdir(parents=True, exist_ok=True)
    request = CONTROL / "start.json"
    minutes = 60.0
    if request.exists():
        try:
            minutes = float(json.loads(request.read_text() or "{}").get("minutes", 60))
        except (ValueError, json.JSONDecodeError):
            pass
        request.unlink()
    lock = open(CONTROL / "run.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("a run is already in progress on this database; not starting another", file=sys.stderr)
        return 0
    if os.environ.get("ANTHROPIC_API_KEY"):
        print("refusing: ANTHROPIC_API_KEY is set, lives must use the Max plan login", file=sys.stderr)
        return 2
    cfg = load_config(ROOT / CONFIG)
    problems = check(cfg, ROOT / CONFIG)
    if problems:
        print("refusing to start a main run:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 2
    os.chdir(ROOT)
    wait_for_refresh(CONTROL)
    try:
        result = asyncio.run(run_phase(cfg, DB, stop_file=f"{DB}.stop", chunk_minutes=minutes))
    except RuntimeError as e:
        print(f"refusing to run this chunk: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result), flush=True)
    lock.close()
    subprocess.run([sys.executable, str(ROOT / "scripts" / "refresh_metrics.py"), DB], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
