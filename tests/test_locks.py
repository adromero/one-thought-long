import fcntl
import sqlite3
import subprocess
import sys
import threading
import time

from civ.config import ROOT
from civ.db import transaction
from civ.locks import chunk_running, wait_for_refresh


def test_transaction_waits_out_a_long_writer(tmp_path):
    db = tmp_path / "t.db"
    a = sqlite3.connect(db, isolation_level=None, check_same_thread=False)
    a.execute("PRAGMA journal_mode=WAL")
    a.execute("CREATE TABLE t(x)")
    b = sqlite3.connect(db, isolation_level=None)
    b.execute("PRAGMA busy_timeout=100")
    a.execute("BEGIN IMMEDIATE")
    threading.Timer(0.5, lambda: a.execute("COMMIT")).start()
    with transaction(b):
        b.execute("INSERT INTO t VALUES(1)")
    assert b.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1


def test_refresh_skips_while_a_chunk_holds_the_run_lock(tmp_path):
    control = tmp_path / "control"
    control.mkdir()
    (tmp_path / "main.db").write_bytes(b"")
    lock = open(control / "run.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert chunk_running(control)
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "refresh_metrics.py"), str(tmp_path / "main.db")],
                             capture_output=True, text=True, check=True).stdout
        assert "a chunk is running" in out
    finally:
        lock.close()
    assert not chunk_running(control)


def test_chunk_start_waits_for_a_refresh(tmp_path):
    held = open(tmp_path / "metrics.lock", "w")
    fcntl.flock(held, fcntl.LOCK_EX)
    threading.Timer(0.4, held.close).start()
    t0 = time.monotonic()
    wait_for_refresh(tmp_path)
    assert time.monotonic() - t0 >= 0.35
