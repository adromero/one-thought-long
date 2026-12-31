"""File locks that keep a chunk of the main run and the metrics refresh from writing at once.

A chunk holds `run.lock` for its whole sitting. The metrics refresh holds `metrics.lock` while it
recomputes, and skips if a chunk is running; a chunk that starts during a refresh waits for it.
Both take the refresh lock before looking at the other, so neither can miss the other.
"""
from __future__ import annotations

import fcntl
from pathlib import Path


def chunk_running(control: Path) -> bool:
    lock = control / "run.lock"
    if not lock.exists():
        return False
    with open(lock, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


def wait_for_refresh(control: Path) -> None:
    """Block until no metrics refresh is writing (a refresh takes a few minutes on a big run)."""
    with open(control / "metrics.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        fcntl.flock(f, fcntl.LOCK_UN)
