"""One life through the OpenAI Codex CLI (`codex exec`), signed in with a ChatGPT plan (run 3C).

The life gets the same prompt, configured system text (as Codex `developer_instructions`) and notes
tools as the Claude and local runs. The notes tools come from `civ/notes_mcp.py`, a stdio MCP server
on the run database, pre-approved and exposed directly (not deferred, not through code mode). Codex's
own extras are switched off as far as this CLI allows (`session.codex.disable`, sub-agents, skills);
what remains is pinned in `session.codex_frame` and checked on every life through a loopback capture
proxy (`civ/capture.py`, request bodies only, never headers). The user's own Codex config, rules and
skills are not loaded, and no session is saved. Refuses to run if OPENAI_API_KEY is set: lives use the
ChatGPT plan sign-in only.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from civ.life import LifeResult
from civ.notes import NotesFile
from civ.prompts import system_prompt


def _toml_str(s: str) -> str:
    return json.dumps(s)


def command(config: dict, prompt: str, notes: NotesFile | None, toolset: str, system: str,
            provider_url: str | None = None) -> list[str]:
    s, cx, m = config["session"], config["session"]["codex"], config["model"]
    cmd = [cx["bin"], "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules",
           "--skip-git-repo-check", "-s", "read-only", "-m", m["name"], "-C", s["workdir"]]
    for feature in cx["disable"]:
        cmd += ["--disable", feature]
    if cx.get("model_instructions_file"):
        from civ.prompts import text_file
        from civ.config import ROOT
        text_file(cx["model_instructions_file"], cx["model_instructions_sha256"])
        cmd += ["-c", f"model_instructions_file={_toml_str(str(Path(cx.get('root') or ROOT) / cx['model_instructions_file']))}"]
    cmd += ["-c", "agents.enabled=false", "-c", "skills.include_instructions=false", "-c", "skills.bundled.enabled=false",
            "-c", 'approval_policy="never"', "-c", f"model_reasoning_effort={_toml_str(m['effort'])}",
            "-c", f"developer_instructions={_toml_str(system)}"]
    if notes is not None and toolset in ("full", "primitive"):
        db = notes.conn.execute("PRAGMA database_list").fetchone()[2]
        args = ["-m", "civ.notes_mcp", "--db", db, "--config", cx["config_path"], "--chain", str(notes.chain),
                "--life", str(notes.life), "--toolset", toolset]
        ns = config["session"]["mcp_server"]
        cmd += ["-c", f"mcp_servers.{ns}.command={_toml_str(cx['python'])}",
                "-c", f"mcp_servers.{ns}.args={json.dumps(args)}",
                "-c", f"mcp_servers.{ns}.cwd={_toml_str(cx['root'])}",
                "-c", f'mcp_servers.{ns}.omit_tools_from=["deferred", "code_mode"]',
                "-c", f'mcp_servers.{ns}.default_tools_approval_mode="approve"']
    if provider_url:
        cmd += ["-c", 'model_providers.capture.name="openai"', "-c", f"model_providers.capture.base_url={_toml_str(provider_url)}",
                "-c", 'model_providers.capture.wire_api="responses"', "-c", "model_providers.capture.requires_openai_auth=true",
                "-c", 'model_provider="capture"']
    return cmd + [prompt]


def parse_events(stdout: str) -> tuple[LifeResult, list[str]]:
    life = LifeResult(output="", result_text=None)
    texts, errors, usage, turns = [], [], {"input": 0, "cached": 0, "output": 0, "reasoning": 0}, 0
    for line in stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = ev.get("item") or {}
        if ev.get("type") == "item.completed":
            life.transcript.append(item)
            if item.get("type") == "agent_message" and (item.get("text") or "").strip():
                texts.append(item["text"])
            if item.get("type") == "mcp_tool_call":
                turns += 1
        elif ev.get("type") == "turn.completed":
            u = ev.get("usage") or {}
            usage["input"] += u.get("input_tokens") or 0
            usage["cached"] += u.get("cached_input_tokens") or 0
            usage["output"] += u.get("output_tokens") or 0
            usage["reasoning"] += u.get("reasoning_output_tokens") or 0
        elif ev.get("type") in ("error", "turn.failed"):
            errors.append(json.dumps(ev)[:500])
    life.output = "\n\n".join(texts)
    life.result_text = texts[-1] if texts else None
    life.input_tokens, life.output_tokens = usage["input"] - usage["cached"], usage["output"]
    life.cache_read_tokens = usage["cached"]
    life.num_turns = turns
    life.cost_usd = None
    life.transcript.append({"type": "result", "usage": usage, "runner": "codex", "errors": errors})
    return life, errors


async def codex_life(config: dict, prompt: str, notes: NotesFile | None, toolset: str, workdir: Path,
                     capture: bool | None = None) -> tuple[LifeResult, dict]:
    if os.environ.get("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is set: Codex lives must use the ChatGPT plan sign-in; unset it")
    from civ import frame_codex
    from civ.capture import CaptureProxy
    use_tools = notes is not None and toolset in ("full", "primitive")
    toolset = toolset if use_tools else "none"
    system = system_prompt(config, toolset)
    capture = config["session"]["codex"].get("capture", True) if capture is None else capture
    Path(config["session"]["workdir"]).mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
    env["PATH"] = str(Path(config["session"]["codex"]["bin"]).parent) + os.pathsep + env.get("PATH", "")

    async def run(provider_url):
        proc = await asyncio.create_subprocess_exec(
            *command(config, prompt, notes if use_tools else None, toolset, system, provider_url),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=config["session"]["codex"].get("timeout_s", 1200))
        except asyncio.TimeoutError:
            proc.kill()
            raise TimeoutError("codex exec timed out")
        return proc.returncode, out.decode(), err.decode()

    if capture:
        with CaptureProxy(config["session"]["codex"]["upstream"]) as proxy:
            code, out, err = await run(proxy.url + config["session"]["codex"]["base_path"])
            requests = list(proxy.requests)
    else:
        code, out, err = await run(None)
        requests = []
    if use_tools:
        notes.reload()
    life, errors = parse_events(out)
    if code != 0 or errors:
        life.is_error, life.subtype = True, "error_during_execution"
        life.errors = errors or [err.strip()[-500:]]
    checks = frame_codex.check(config, prompt, requests, toolset, system) if capture and not life.is_error \
        else {"life turns found": True}
    checks["_turns"] = life.num_turns
    checks["_side_calls"] = 0
    return life, checks
