"""Run one life and print exactly what the model received: system prompt, tool list, first user
message and session settings, captured from the real API requests. Checks them against the
spec and exits non-zero if anything was added. The JSON report is saved under runs/verify/ and
is stored with every run.

    uv run python scripts/verify_session.py --config configs/pilot.yaml [--toolset full|primitive|none]

Makes real model calls (one life). Under session.auth = max this uses the Claude Code login.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ import frame
from civ.capture import CaptureProxy
from civ.config import ROOT, WordList, load_config
from civ.db import connect
from civ.life import run_life, tool_names, tools_for, total_input
from civ.notes import NotesFile
from civ.prompts import life_prompt, system_prompt
from civ.runs import create_run, ensure_chain, finish_life, start_life


def text_of(blocks) -> str:
    if isinstance(blocks, str):
        return blocks
    return "\n".join(b.get("text", f"<{b.get('type')} block>") for b in blocks or [])


def rule(title: str) -> None:
    print(f"\n=== {title} " + "=" * max(0, 76 - len(title)))


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/pilot.yaml")
    ap.add_argument("--toolset", default="full", choices=["full", "primitive", "none"])
    ap.add_argument("--arm", choices=["notask", "task"])
    ap.add_argument("--env", action="append", default=[], metavar="KEY=VALUE",
                    help="diagnostics only: extra CLI environment on top of session.env (not a valid verification)")
    args = ap.parse_args()
    config = load_config(ROOT / args.config)
    words = WordList(config["words"]["path"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = ROOT / "runs" / "verify"
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="otl-verify-") as tmp:
        tmp = Path(tmp)
        conn = connect(tmp / "verify.db")
        run_id = create_run(conn, config, words, run_id=f"verify-{stamp}")
        condition = "A" if args.toolset != "none" else "C2"
        chain = ensure_chain(conn, run_id, condition, args.arm or config["prompt"]["arm"], args.toolset,
                             config["schedule"]["k_values"][-1], 0, config)
        notes = NotesFile(conn, chain["id"], chain["size_limit"], config) if condition == "A" else None
        life_words = words.draw(run_id, 0, 0, config["words"]["per_life"])
        prompt = life_prompt(config, life_words, notes.render() if notes else None, args.arm)
        life_id = start_life(conn, run_id, chain["id"], 0, life_words, prompt, system_prompt(config, args.toolset))
        if notes:
            notes.begin_life(life_id)
        workdir = Path(config["session"]["workdir"])
        with CaptureProxy() as proxy:
            extra = dict(kv.split("=", 1) for kv in args.env)
            if "CLAUDE_CODE_SILENT_TURN_REMINDER" in extra and extra["CLAUDE_CODE_SILENT_TURN_REMINDER"] == "":
                config["session"]["env"].pop("CLAUDE_CODE_SILENT_TURN_REMINDER", None)
                extra.pop("CLAUDE_CODE_SILENT_TURN_REMINDER")
            life = await run_life(config, prompt, notes, args.toolset, workdir,
                                  extra_env={**extra, "ANTHROPIC_BASE_URL": proxy.url})
        finish_life(conn, life_id, life.output, life.transcript, total_input(life), life.output_tokens,
                    life.cost_usd, status="done" if not life.is_error else "failed")
        ops = [dict(r) for r in conn.execute("SELECT seq, tool, args, accepted, result FROM ops WHERE life=?",
                                             (life_id,))]
        leftover = sorted(p.name for p in workdir.iterdir()) if workdir.exists() else []
        file_after = notes.render() if notes else None
        requests = proxy.message_requests()

    expected_tools = sorted(tool_names(config, args.toolset))
    if not requests:
        print("No Messages API request was captured; the CLI did not go through the proxy.")
        return 2
    checks = frame.check(config, prompt, requests, expected_tools, system=system_prompt(config, args.toolset))
    turns = [r for r in requests if frame.is_turn(r, prompt)]
    side = [r for r in requests if not frame.is_turn(r, prompt)]
    if not turns:
        print("No captured request holds the prompt as a block; cannot identify the life's turns.")
        return 2
    first = turns[0]
    system_text = text_of(first.get("system"))
    sent_tools = sorted(t.get("name") for t in first.get("tools") or [])
    user_blocks = first["messages"][0].get("content")
    user_text = text_of(user_blocks)
    checks["working directory left empty"] = leftover == []
    init = life.init or {}
    checks["CLI reports no built-in tools"] = sorted(init.get("tools", [])) == expected_tools
    checks["CLI used the configured working directory"] = init.get("cwd") == config["session"]["workdir"]

    rule("SETTINGS (CLI init frame)")
    for k in ("model", "permissionMode", "apiKeySource", "cwd", "tools", "mcp_servers", "slash_commands",
              "skills", "plugins", "agents", "output_style"):
        print(f"{k}: {json.dumps(init.get(k))}")
    rule(f"SIDE CALLS ({len(side)})")
    for r in side:
        print(f"model {r.get('model')}, system starts: {text_of(r.get('system'))[:160]!r}")
        print(f"   carries the prompt text: {prompt in json.dumps(r.get('messages'), ensure_ascii=False)}")
    rule(f"REQUEST PARAMETERS (first of {len(turns)} life turns)")
    for k, v in first.items():
        if k not in ("system", "tools", "messages"):
            print(f"{k}: {json.dumps(v)}")
    rule(f"SYSTEM PROMPT ({len(system_text)} chars, {len(first.get('system') or [])} blocks)")
    print(system_text if system_text else "(empty)")
    rule(f"TOOLS ({len(sent_tools)})")
    for t in first.get("tools") or []:
        print(f"{t.get('name')}: {t.get('description')}")
        print(f"    input_schema: {json.dumps(t.get('input_schema'))}")
    rule(f"FIRST USER MESSAGE ({len(user_blocks) if isinstance(user_blocks, list) else 1} blocks)")
    print(re.sub(frame.EMAIL, "<email>", user_text))
    for m in first.get("messages", [])[1:]:
        if m.get("role") == "system":
            rule("SYSTEM-ROLE MESSAGE")
            print(text_of(m.get("content")))
    rule("LIFE")
    print(f"turns {life.num_turns}, stop {life.stop_reason}, result {life.subtype}, "
          f"tokens in {life.input_tokens} / out {life.output_tokens} / cache read {life.cache_read_tokens} "
          f"/ cache write {life.cache_creation_tokens}, reported cost ${life.cost_usd} "
          f"({'notional under Max-plan auth' if config['session']['auth'] == 'max' else 'API'}), "
          f"{len(turns)} life turns + {len(side)} side calls")
    print(f"ops: {[(o['tool'], bool(o['accepted'])) for o in ops]}")
    if file_after is not None:
        print("file after the life:\n" + file_after)
    print("output (the hidden log):\n" + (life.output or "(no text)"))
    rule("CHECKS")
    for name, ok in checks.items():
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")

    report = {"stamp": stamp, "config": args.config, "toolset": args.toolset, "prompt": prompt,
              "checks": checks, "init": init, "requests": requests, "ops": ops,
              "output": life.output, "transcript": life.transcript,
              "usage": {"input": life.input_tokens, "output": life.output_tokens,
                        "cache_read": life.cache_read_tokens, "cache_write": life.cache_creation_tokens,
                        "cost_usd": life.cost_usd}}
    path = out_dir / f"verify-{stamp}-{args.toolset}.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\nreport: {path.relative_to(ROOT)}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
