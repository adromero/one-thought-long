"""Runs a phase: for each chain, lives one after another; chains in parallel.

Fully programmatic: the schedule, retries and stopping rules come from config and fixed code,
never from a model. After each life (spec §7): log the output, apply the B rule if any, snapshot
the file, update the budget. Every life goes through its own capture proxy and its requests are
checked against the documented frame (spec §16 item 13); any difference stops the run.

Resumable: a (run, condition, chain, generation) with a finished life is skipped; an unfinished
attempt is marked abandoned and the file is restored to the previous snapshot before rerunning.
"""
from __future__ import annotations

import asyncio
import json
import os
import platform
import time
from datetime import datetime, timezone
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

from civ import frame
from civ.capture import CaptureProxy
from civ.config import ROOT, WordList, word_index, word_key
from civ.ollama_life import model_for
from civ.db import connect, dumps, transaction
from civ.life import LifeResult, run_life, tool_names, total_input
from civ.metrics.idf import Idf
from civ.notes import NotesFile
from civ.prompts import life_prompt, system_prompt
from civ.rules import apply_rule
from civ.runs import (FILE_CONDITIONS, LIMITED_CONDITIONS, RULE_CONDITIONS, abandon_running,
                      create_run, done_life, end_run, ensure_chain, expected_lives, finish_life, log_protocol,
                      retired_chains, run_cost, start_life)

LifeFn = Callable[[dict, str, NotesFile | None, str, Path], Awaitable[tuple[LifeResult, dict[str, bool]]]]


class StopRun(Exception):
    """Raised inside a chain to end the run cleanly. Resumable stops (repeated transient failures,
    such as a usage limit) leave the run paused; the others (frame drift, budget) stop it for good."""

    def __init__(self, reason: str, resumable: bool = False):
        super().__init__(reason)
        self.resumable = resumable


async def captured_life(config: dict, prompt: str, notes: NotesFile | None, toolset: str,
                        workdir: Path) -> tuple[LifeResult, dict[str, bool]]:
    """The real life function: one life through its own capture proxy, frame checked."""
    with CaptureProxy() as proxy:
        life = await run_life(config, prompt, notes, toolset, workdir,
                              extra_env={"ANTHROPIC_BASE_URL": proxy.url})
        requests = proxy.message_requests()
    checks = frame.check(config, prompt, requests, tool_names(config, toolset),
                         system=system_prompt(config, toolset))
    if not all(checks.values()):
        checks["_evidence"] = frame.evidence(prompt, requests)
        incidents = ROOT / "runs" / "incidents"
        incidents.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        (incidents / f"frame-{stamp}.json").write_text(json.dumps({"prompt": prompt, "requests": requests}, ensure_ascii=False))
    checks["_turns"] = sum(frame.is_turn(r, prompt) for r in requests)
    checks["_side_calls"] = len(requests) - checks["_turns"]
    return life, checks


def toolset_for(condition: str, schedule: dict) -> list[str]:
    if condition in ("A", "C1"):
        return ["full"] + (["primitive"] if condition == "A" and schedule.get("primitive_toolset") else [])
    return ["none"] if condition == "C2" else ["readonly"]


def plan_chains(config: dict) -> list[tuple[str, str, str, int | None, int]]:
    """(condition, arm, toolset, k, chain_index) for every chain in the schedule."""
    s = config["schedule"]
    arms = s.get("arms") or [config["prompt"]["arm"]]
    out = []
    for condition in s["conditions"]:
        ks = s["k_values"] if condition in LIMITED_CONDITIONS else [None]
        for arm in arms:
            for toolset in toolset_for(condition, s):
                for k in ks:
                    for i in range(s["chains"]):
                        out.append((condition, arm, toolset, k, i))
    return out


def environment(config: dict) -> dict:
    from importlib.metadata import version
    runner = config["session"].get("runner", "agent_sdk")
    env = {"runner": runner, "kernel": platform.release(), "python": platform.python_version(),
           "auth": config["session"]["auth"]}
    if runner == "api":
        env["anthropic"] = version("anthropic")
    elif runner == "codex":
        import subprocess
        bin_dir = str(Path(config["session"]["codex"]["bin"]).parent)
        out = subprocess.run([config["session"]["codex"]["bin"], "--version"], capture_output=True, text=True,
                             env={**os.environ, "PATH": bin_dir + os.pathsep + os.environ.get("PATH", "")})
        env.update(codex=out.stdout.strip(), model=config["model"]["name"], effort=config["model"]["effort"])
    elif runner == "ollama":
        from civ.ollama_life import server_state
        state = server_state(config)
        env.update(ollama_url=config["session"]["ollama_url"], ollama=state["ollama"], models=state["models"])
    else:
        from claude_agent_sdk._cli_version import __cli_version__
        env.update(sdk=version("claude-agent-sdk"), cli=__cli_version__)
    return env


@dataclass
class RunState:
    run_id: str
    config: dict
    db: str
    words: WordList
    idf: Idf | None
    life_fn: LifeFn
    sleep: Callable[[float], Awaitable[None]]
    stop: asyncio.Event
    reason: str | None = None
    final: bool = False


def life_fn_for(config: dict) -> LifeFn:
    """session.runner: agent_sdk (default, frame-checked) or api (plain Messages API loop)."""
    runner = config["session"].get("runner", "agent_sdk")
    if runner == "api":
        from civ.api_life import api_life
        return api_life
    if runner == "agent_sdk":
        return captured_life
    if runner == "ollama":
        from civ.ollama_life import ollama_life
        return ollama_life
    if runner == "codex":
        from civ.codex_life import codex_life
        return codex_life
    raise ValueError(f"unknown session.runner {runner!r}")


async def run_phase(config: dict, db: str, life_fn: LifeFn | None = None, run_id: str | None = None,
                    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                    until_generation: int | None = None, stop_file: str | Path | None = None,
                    chunk_minutes: float | None = None, clock: Callable[[], float] = time.monotonic) -> dict:
    """Run (or resume) a phase. Pauses cleanly at a generation boundary after `until_generation`,
    when `stop_file` exists (the file is removed when the pause takes effect), or, with
    `chunk_minutes`, before a generation that would not finish within the chunk: the next
    generation is expected to take as long as the last one did. A chunk always runs at least one
    generation."""
    conn = connect(db)
    words = WordList(config["words"]["path"])
    run_id = create_run(conn, config, words, run_id)
    status = conn.execute("SELECT status FROM runs WHERE id=?", (run_id,)).fetchone()[0]
    if status == "stopped":
        conn.close()
        raise RuntimeError(f"run {run_id} was stopped by an incident and cannot be resumed; see its protocol log")
    with transaction(conn):
        conn.execute("UPDATE runs SET status='running', ended=NULL WHERE id=?", (run_id,))
    real = life_fn is None
    life_fn = life_fn or life_fn_for(config)
    if real and config["session"].get("runner") == "ollama":
        from civ.ollama_life import busy_with_others
        others = busy_with_others(config)
        if others:
            conn.close()
            raise RuntimeError(f"the Ollama server has other models loaded ({', '.join(others)}); not starting")
    if real:
        log_protocol(conn, run_id, "environment", dumps(environment(config)))
    logged = {r[0] for r in conn.execute("SELECT text FROM protocol_log WHERE run=? AND kind='decision'", (run_id,))}
    for note in config["run"].get("protocol_decisions", []):
        if note not in logged:
            log_protocol(conn, run_id, "decision", note)
    idf = None
    if "B3" in config["schedule"]["conditions"]:
        path = config["metrics"].get("idf_path")
        if not path:
            raise ValueError("B3 needs locked rarity weights: set metrics.idf_path")
        idf = Idf.load(ROOT / path)
    chains = [ensure_chain(conn, run_id, *c, config) for c in plan_chains(config)]
    conn.close()
    state = RunState(run_id, config, db, words, idf, life_fn, sleep, asyncio.Event())
    gate = asyncio.Semaphore(config["budget"]["concurrency"])
    contexts = []
    for chain in chains:
        c = connect(db)
        notes = NotesFile(c, chain["id"], chain["size_limit"], config) if chain["condition"] in FILE_CONDITIONS else None
        contexts.append((chain, c, notes))
    workdir = Path(config["session"]["workdir"])

    c0 = connect(db)
    retired = retired_chains(c0, run_id)
    c0.close()

    async def one(chain, c, notes, g):
        if chain["id"] in retired and g > retired[chain["id"]]:
            return
        async with gate:
            if state.stop.is_set() or done_life(c, chain["id"], g) is not None:
                return
            try:
                await run_generation(state, c, chain, notes, g, workdir)
            except StopRun as e:
                _stop(state, c, str(e), e.resumable)

    generations = config["schedule"]["generations"]
    paused_by = None
    chunk_start, last_gen_seconds, gens_this_chunk = clock(), None, []
    first_lives = conn_count(db, run_id)
    if chunk_minutes is not None:
        c0 = connect(db)
        log_protocol(c0, run_id, "chunk", dumps({"event": "start", "chunk_minutes": chunk_minutes,
                                                  "lives_done": first_lives}))
        c0.close()
    try:
        for g in range(generations):
            if state.stop.is_set():
                break
            if stop_file is not None and Path(stop_file).exists():
                Path(stop_file).unlink()
                paused_by = f"stop file {stop_file}, before generation {g}"
                break
            if until_generation is not None and g > until_generation:
                paused_by = f"--until-generation {until_generation}"
                break
            if chunk_minutes is not None and gens_this_chunk and last_gen_seconds is not None:
                if clock() - chunk_start + last_gen_seconds > chunk_minutes * 60:
                    paused_by = f"the {chunk_minutes:g}-minute chunk limit, before generation {g}"
                    break
            gen_start, before = clock(), conn_count(db, run_id)
            groups: dict = {}
            for chain, c, notes in contexts:
                groups.setdefault(model_for(config, chain["chain_index"], g), []).append((chain, c, notes))
            for group in groups.values():
                await asyncio.gather(*(one(chain, c, notes, g) for chain, c, notes in group))
            if conn_count(db, run_id) > before:
                last_gen_seconds, gens_this_chunk = clock() - gen_start, gens_this_chunk + [g]
    finally:
        for _, c, _ in contexts:
            c.close()
    conn = connect(db)
    complete = conn.execute("SELECT COUNT(*) FROM lives WHERE run=? AND status='done'", (run_id,)).fetchone()[0] \
        == expected_lives(conn, run_id, generations)
    if state.final:
        status = "stopped"
    elif complete:
        status = "done"
    else:
        status = "paused"
        if paused_by:
            state.reason = f"paused by {paused_by}"
        log_protocol(conn, run_id, "pause", state.reason or "paused")
    if chunk_minutes is not None:
        log_protocol(conn, run_id, "chunk", dumps({
            "event": "end", "status": status, "minutes": round((clock() - chunk_start) / 60, 1),
            "generations": gens_this_chunk, "lives_done": conn_count(db, run_id),
            "lives_this_chunk": conn_count(db, run_id) - first_lives}))
    end_run(conn, run_id, status)
    summary = {"run": run_id, "status": status, "reason": state.reason,
               "lives_done": conn.execute("SELECT COUNT(*) FROM lives WHERE run=? AND status='done'",
                                          (run_id,)).fetchone()[0],
               "cost_usd": run_cost(conn, run_id)}
    conn.close()
    return summary


def conn_count(db: str, run_id: str) -> int:
    c = connect(db)
    try:
        return c.execute("SELECT COUNT(*) FROM lives WHERE run=? AND status='done'", (run_id,)).fetchone()[0]
    finally:
        c.close()


def _stop(state: RunState, conn: sqlite3.Connection, reason: str, resumable: bool = False) -> None:
    """Every stop is logged. A non-resumable stop marks the run final and its reason wins."""
    log_protocol(conn, state.run_id, "incident", reason)
    if not resumable and not state.final:
        state.final, state.reason = True, reason
    elif state.reason is None:
        state.reason = reason
    state.stop.set()


async def run_generation(state: RunState, conn, chain, notes: NotesFile | None, g: int, workdir: Path) -> None:
    config, budget = state.config, state.config["budget"]
    condition = chain["condition"]
    tries = 0
    frame_fails = 0
    while True:
        if state.stop.is_set():
            return
        if run_cost(conn, state.run_id) >= budget["max_usd"]:
            raise StopRun(f"budget cap reached (${budget['max_usd']} of reported cost)")
        abandon_running(conn, chain["id"], g)
        if notes is not None:
            notes.restore(g - 1 if g > 0 else None)
        if tries >= budget["max_attempts"]:
            raise StopRun(f"chain {chain['id']} generation {g}: {tries} failed attempts in a row; "
                          "paused, resume later (for example after a usage limit resets)", resumable=True)
        tries += 1
        life_words = state.words.draw(word_key(config, state.run_id), word_index(config, chain["chain_index"]), g,
                                      config["words"]["per_life"])
        prompt = life_prompt(config, life_words, notes.render() if notes else None, chain["arm"])
        toolset = chain["toolset"] if condition not in RULE_CONDITIONS else "none"
        life_id = start_life(conn, state.run_id, chain["id"], g, life_words, prompt, system_prompt(config, toolset))
        if notes is not None:
            notes.begin_life(life_id)
        try:
            model = model_for(config, chain["chain_index"], g)
            extra = {"model": model} if model is not None else {}
            life, checks = await state.life_fn(config, prompt, notes, toolset, workdir, **extra)
        except Exception as e:
            finish_life(conn, life_id, "", {"error": repr(e)}, status="failed")
            log_protocol(conn, state.run_id, "incident", f"life {life_id} raised {e!r}; retrying")
            await state.sleep(budget["retry_wait_s"])
            continue
        turns, side = checks.pop("_turns", 0), checks.pop("_side_calls", 0)
        evidence = checks.pop("_evidence", None)
        with transaction(conn):
            conn.execute("INSERT INTO frame_checks(life, passed, checks, turns, side_calls) VALUES(?,?,?,?,?)",
                         (life_id, int(all(checks.values())), json.dumps(checks), turns, side))
        if not all(checks.values()):
            finish_life(conn, life_id, life.output, life.transcript, total_input(life), life.output_tokens,
                        life.cost_usd, status="failed")
            failed = [k for k, ok in checks.items() if not ok]
            frame_fails += 1
            log_protocol(conn, state.run_id, "incident",
                         f"life {life_id}: frame check failed ({'; '.join(failed)}); discarded and retried")
            if evidence is not None:
                log_protocol(conn, state.run_id, "incident", f"life {life_id} frame evidence (redacted): "
                             + json.dumps(evidence, ensure_ascii=False))
            n_checked, n_failed = conn.execute(
                "SELECT COUNT(*), COUNT(*) - COALESCE(SUM(passed), 0) FROM frame_checks f JOIN lives l "
                "ON l.id=f.life WHERE l.run=?", (state.run_id,)).fetchone()
            if frame_fails >= budget.get("frame_max_failures_per_life", 1):
                raise StopRun(f"chain {chain['id']} generation {g}: {frame_fails} frame-check failures on the "
                              "same life; the frame may have changed: re-verify and start a new run")
            if n_checked >= budget.get("frame_share_min_lives", 0) and \
                    n_failed / n_checked > budget.get("frame_max_failure_share", 0.0):
                raise StopRun(f"frame-check failures in {n_failed} of {n_checked} lives exceed "
                              f"{budget.get('frame_max_failure_share', 0.0):.0%}; the frame may have changed: "
                              "re-verify and start a new run")
            continue
        if life.is_error and life.subtype != "error_max_turns":
            finish_life(conn, life_id, life.output, life.transcript, total_input(life), life.output_tokens,
                        life.cost_usd, status="failed")
            log_protocol(conn, state.run_id, "incident",
                         f"life {life_id} ended with {life.subtype}: {life.errors}; retrying")
            await state.sleep(budget["retry_wait_s"])
            continue
        finish_life(conn, life_id, life.output, life.transcript, total_input(life), life.output_tokens,
                    life.cost_usd)
        if notes is not None:
            if condition in RULE_CONDITIONS:
                notes.begin_life(life_id)
                apply_rule(condition, notes, life.output, config, chain["seed"], g, state.idf)
            notes.snapshot(g, life_id)
        return
