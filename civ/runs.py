"""Run, chain and life records. Shared by the toy simulator and the real orchestrator."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from civ.config import WordList, canonical, config_hash, derive_seed, git_commit, sha256, ROOT
from civ.db import dumps, transaction

FILE_CONDITIONS = {"A", "B1", "B2", "B3", "C1"}
LIMITED_CONDITIONS = {"A", "B1", "B2", "B3"}
RULE_CONDITIONS = {"B1", "B2", "B3"}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_run(conn: sqlite3.Connection, config: dict, words: WordList, run_id: str | None = None) -> str:
    """Create a run, or resume one. Without a run id, an unfinished run (running or paused) with
    exactly this config and word list is resumed whatever the code commit: a commit that changes
    no locked input must not start a new run (spec §16 item 35). Each resume at a different commit
    is logged. A run id that exists with a different config or word list is refused."""
    commit = git_commit()
    chash = config_hash(config, words.hash, commit)
    canon = canonical(config)
    prereg = ROOT / config["run"].get("prereg", "PREREG.md")
    prereg_hash = sha256(prereg.read_bytes()) if prereg.exists() else None
    if run_id is None:
        row = conn.execute(
            "SELECT id FROM runs WHERE kind=? AND status IN ('running', 'paused') AND config_json=? "
            "AND words_hash=? ORDER BY started DESC LIMIT 1", (config["run"]["kind"], canon, words.hash)).fetchone()
        if row is not None:
            run_id = row["id"]
    run_id = run_id or f"{config['run']['id_prefix']}-{chash[:10]}"
    with transaction(conn):
        conn.execute(
            "INSERT INTO runs(id, kind, config_hash, words_hash, git_commit, prereg_hash, config_json, "
            "started, status) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
            (run_id, config["run"]["kind"], chash, words.hash, commit, prereg_hash, canon, now(), "running"),
        )
    row = conn.execute("SELECT config_json, words_hash, git_commit FROM runs WHERE id=?", (run_id,)).fetchone()
    if row["config_json"] != canon or row["words_hash"] != words.hash:
        raise RuntimeError(f"run {run_id} exists with a different config or word list; use a new run id")
    if row["git_commit"] != commit:
        resumed = {r[0] for r in conn.execute("SELECT text FROM protocol_log WHERE run=? AND kind='environment'",
                                              (run_id,))}
        note = dumps({"resumed_at_commit": commit})
        if note not in resumed:
            log_protocol(conn, run_id, "environment", note)
    return run_id


def size_limit(condition: str, k: int | None, config: dict) -> int | None:
    if condition not in LIMITED_CONDITIONS:
        return None
    fixed = config["schedule"].get("limit_bytes")
    return fixed if fixed is not None else int(round(k * config["schedule"]["contribution_bytes"]))


def ensure_chain(conn, run_id: str, condition: str, arm: str, toolset: str, k: int | None,
                 chain_index: int, config: dict) -> sqlite3.Row:
    k = k if condition in LIMITED_CONDITIONS else None
    seed = derive_seed(run_id, condition, arm, toolset, k, chain_index)
    find = ("SELECT * FROM chains WHERE run=? AND condition=? AND arm=? AND toolset=? AND k IS ? "
            "AND chain_index=?", (run_id, condition, arm, toolset, k, chain_index))
    with transaction(conn):
        if conn.execute(*find).fetchone() is None:
            conn.execute(
                "INSERT INTO chains(run, condition, arm, toolset, k, size_limit, chain_index, seed) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (run_id, condition, arm, toolset, k, size_limit(condition, k, config), chain_index,
                 seed),
            )
    return conn.execute(*find).fetchone()


def start_life(conn, run_id: str, chain: int, generation: int, words: list[str], prompt: str,
               system_prompt: str) -> int:
    with transaction(conn):
        row = conn.execute("SELECT MAX(attempt) AS a FROM lives WHERE chain=? AND generation=?",
                           (chain, generation)).fetchone()
        attempt = 0 if row["a"] is None else row["a"] + 1
        cur = conn.execute(
            "INSERT INTO lives(run, chain, generation, attempt, words, prompt, system_prompt, status, "
            "started) VALUES(?,?,?,?,?,?,?,?,?)",
            (run_id, chain, generation, attempt, dumps(words), prompt, system_prompt, "running", now()),
        )
    return cur.lastrowid


def finish_life(conn, life: int, output: str, transcript=None, input_tokens=None,
                output_tokens=None, cost_usd=None, status: str = "done") -> None:
    with transaction(conn):
        conn.execute(
            "UPDATE lives SET output=?, transcript=?, input_tokens=?, output_tokens=?, cost_usd=?, "
            "status=?, ended=? WHERE id=?",
            (output, dumps(transcript) if transcript is not None else None, input_tokens,
             output_tokens, cost_usd, status, now(), life),
        )


def done_life(conn, chain: int, generation: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM lives WHERE chain=? AND generation=? AND status='done'",
                        (chain, generation)).fetchone()


def end_run(conn, run_id: str, status: str = "done") -> None:
    with transaction(conn):
        conn.execute("UPDATE runs SET ended=?, status=? WHERE id=?", (now(), status, run_id))


def log_protocol(conn, run_id: str, kind: str, text: str) -> None:
    with transaction(conn):
        conn.execute("INSERT INTO protocol_log(run, ts, kind, text) VALUES(?,?,?,?)",
                     (run_id, now(), kind, text))


def abandon_running(conn, chain: int, generation: int) -> int:
    """Mark any unfinished attempt at (chain, generation) abandoned; returns how many."""
    with transaction(conn):
        cur = conn.execute("UPDATE lives SET status='abandoned', ended=? WHERE chain=? AND generation=? "
                           "AND status='running'", (now(), chain, generation))
    return cur.rowcount


def attempts(conn, chain: int, generation: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM lives WHERE chain=? AND generation=?",
                        (chain, generation)).fetchone()[0]


def run_cost(conn, run_id: str) -> float:
    return conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM lives WHERE run=?", (run_id,)).fetchone()[0]


def retired_chains(conn, run_id: str) -> dict[int, int]:
    """Chains retired from a run (PREREG2 Amendment 3): chain id -> the last generation it ran. Later
    generations of a retired chain are never run, and analyses at those generations leave it out."""
    import json
    out = {}
    for (text,) in conn.execute("SELECT text FROM protocol_log WHERE run=? AND kind='retire'", (run_id,)):
        d = json.loads(text)
        out[int(d["chain"])] = int(d["last_generation"])
    return out


def retire_chain(conn, run_id: str, chain: int, last_generation: int, reason: str) -> None:
    """Record, once, that a chain ends after `last_generation` (append-only protocol log)."""
    if chain in retired_chains(conn, run_id):
        return
    log_protocol(conn, run_id, "retire", dumps({"chain": chain, "last_generation": last_generation,
                                                 "reason": reason}))


def expected_lives(conn, run_id: str, generations: int) -> int:
    """Lives a finished run holds: every chain for every generation, less those retired chains skip."""
    n = conn.execute("SELECT COUNT(*) FROM chains WHERE run=?", (run_id,)).fetchone()[0]
    return n * generations - sum(generations - 1 - last for last in retired_chains(conn, run_id).values())


def chains_at(conn, run_id: str, generation: int) -> int:
    """How many chains run at a generation (all, less those retired before it)."""
    n = conn.execute("SELECT COUNT(*) FROM chains WHERE run=?", (run_id,)).fetchone()[0]
    return n - sum(1 for last in retired_chains(conn, run_id).values() if last < generation)
