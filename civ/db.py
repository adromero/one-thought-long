"""SQLite storage. Log tables are append-only, enforced by triggers."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,                 -- toy | pilot | main
    config_hash TEXT NOT NULL,
    words_hash TEXT NOT NULL,
    git_commit TEXT,
    prereg_hash TEXT,
    config_json TEXT NOT NULL,
    started TEXT NOT NULL,
    ended TEXT,
    status TEXT NOT NULL                -- running | done | paused | stopped
);

CREATE TABLE IF NOT EXISTS chains (
    id INTEGER PRIMARY KEY,
    run TEXT NOT NULL REFERENCES runs(id),
    condition TEXT NOT NULL,            -- A B1 B2 B3 C1 C2
    arm TEXT NOT NULL,                  -- notask | task
    toolset TEXT NOT NULL,              -- full | primitive | none | readonly
    k INTEGER,                          -- size multiple; NULL when unlimited or no file
    size_limit INTEGER,                 -- bytes; NULL when unlimited or no file
    chain_index INTEGER NOT NULL,
    seed INTEGER NOT NULL,
    UNIQUE (run, condition, arm, toolset, k, chain_index)
);

CREATE TABLE IF NOT EXISTS lives (
    id INTEGER PRIMARY KEY,
    run TEXT NOT NULL REFERENCES runs(id),
    chain INTEGER NOT NULL REFERENCES chains(id),
    generation INTEGER NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 0,
    words TEXT NOT NULL,                -- JSON list
    prompt TEXT NOT NULL,               -- exact user prompt, including the rendered file
    system_prompt TEXT NOT NULL,
    output TEXT,                        -- final text output (the hidden log)
    transcript TEXT,                    -- JSON
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd REAL,
    status TEXT NOT NULL,               -- running | done | abandoned | failed
    started TEXT NOT NULL,
    ended TEXT,
    UNIQUE (chain, generation, attempt)
);

CREATE TABLE IF NOT EXISTS lines (
    id INTEGER PRIMARY KEY,
    chain INTEGER NOT NULL REFERENCES chains(id),
    born_life INTEGER NOT NULL REFERENCES lives(id)
);

CREATE TABLE IF NOT EXISTS line_versions (
    id INTEGER PRIMARY KEY,
    line INTEGER NOT NULL REFERENCES lines(id),
    life INTEGER NOT NULL REFERENCES lives(id),
    text TEXT NOT NULL,
    parent_version_ids TEXT NOT NULL,   -- JSON list
    created_seq INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS ops (
    id INTEGER PRIMARY KEY,
    life INTEGER NOT NULL REFERENCES lives(id),
    seq INTEGER NOT NULL,
    actor TEXT NOT NULL,                -- life | rule
    tool TEXT NOT NULL,
    args TEXT NOT NULL,                 -- JSON
    result TEXT NOT NULL,
    accepted INTEGER NOT NULL,
    positions_before TEXT,              -- JSON
    positions_after TEXT,               -- JSON
    text_before TEXT,                   -- JSON list
    text_after TEXT,                    -- JSON list
    version_ids_before TEXT,            -- JSON list
    version_ids_after TEXT,             -- JSON list
    UNIQUE (life, seq)
);

-- Working state of each chain's file. Not a log: rebuilt from snapshots on resume.
CREATE TABLE IF NOT EXISTS chain_state (
    chain INTEGER PRIMARY KEY REFERENCES chains(id),
    version_ids TEXT NOT NULL           -- JSON ordered list
);

CREATE TABLE IF NOT EXISTS snapshots (
    chain INTEGER NOT NULL REFERENCES chains(id),
    generation INTEGER NOT NULL,
    life INTEGER NOT NULL REFERENCES lives(id),
    version_ids TEXT NOT NULL,          -- JSON ordered list
    bytes INTEGER NOT NULL,
    PRIMARY KEY (chain, generation)
);

CREATE TABLE IF NOT EXISTS metrics (
    run TEXT NOT NULL,
    condition TEXT NOT NULL,
    chain INTEGER NOT NULL,
    generation INTEGER NOT NULL,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (run, chain, generation, name)
);

CREATE TABLE IF NOT EXISTS line_metrics (
    run TEXT NOT NULL,
    chain INTEGER NOT NULL,
    line INTEGER NOT NULL,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (run, line, name)
);

CREATE TABLE IF NOT EXISTS version_metrics (
    run TEXT NOT NULL,
    chain INTEGER NOT NULL,
    version INTEGER NOT NULL,
    generation INTEGER NOT NULL,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (run, version, generation, name)
);

CREATE TABLE IF NOT EXISTS citations (
    run TEXT NOT NULL,
    chain INTEGER NOT NULL,
    citing_line INTEGER NOT NULL,
    cited_line INTEGER NOT NULL,
    token TEXT NOT NULL,
    PRIMARY KEY (run, citing_line, cited_line, token)
);

CREATE TABLE IF NOT EXISTS comparisons (
    run TEXT NOT NULL,
    name TEXT NOT NULL,                 -- e.g. divergence_permutation
    a TEXT NOT NULL,                    -- condition
    b TEXT NOT NULL,                    -- condition
    k INTEGER,
    observed REAL NOT NULL,
    band_lo REAL NOT NULL,
    band_hi REAL NOT NULL,
    p REAL NOT NULL,
    detail TEXT NOT NULL,               -- JSON
    PRIMARY KEY (run, name, a, b, k)
);

CREATE TABLE IF NOT EXISTS frame_checks (
    life INTEGER PRIMARY KEY REFERENCES lives(id),
    passed INTEGER NOT NULL,
    checks TEXT NOT NULL,               -- JSON {check name: bool}; request bodies are never stored
    turns INTEGER NOT NULL,
    side_calls INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS protocol_log (
    id INTEGER PRIMARY KEY,
    run TEXT NOT NULL,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,                 -- decision | incident | environment | pause | chunk
    text TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_lives_chain ON lives(chain, generation);
CREATE INDEX IF NOT EXISTS ix_versions_line ON line_versions(line);
CREATE INDEX IF NOT EXISTS ix_ops_life ON ops(life);
CREATE INDEX IF NOT EXISTS ix_metrics_name ON metrics(run, name);
"""

APPEND_ONLY = ("ops", "line_versions", "lines", "snapshots", "protocol_log", "frame_checks")

TRIGGERS = "\n".join(
    f"""
CREATE TRIGGER IF NOT EXISTS {t}_no_update BEFORE UPDATE ON {t}
BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END;
CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t}
BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END;
"""
    for t in APPEND_ONLY
) + """
CREATE TRIGGER IF NOT EXISTS lives_no_delete BEFORE DELETE ON lives
BEGIN SELECT RAISE(ABORT, 'lives is append-only'); END;
CREATE TRIGGER IF NOT EXISTS lives_frozen BEFORE UPDATE ON lives
WHEN OLD.status IN ('done', 'abandoned', 'failed')
BEGIN SELECT RAISE(ABORT, 'finished lives are immutable'); END;
"""


def connect(path: str | Path, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    else:
        conn = sqlite3.connect(str(path), isolation_level=None)
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        conn.executescript(TRIGGERS)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection, attempts: int = 10):
    for i in range(attempts):
        try:
            conn.execute("BEGIN IMMEDIATE")
            break
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) or i == attempts - 1:
                raise
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
