"""One life: a fresh, never-resumed Claude Agent SDK session.

The life gets the locked system prompt (may be empty), the prompt built from config, and only
the notes tools its toolset allows, served in-process as an SDK MCP server. Built-in tools,
settings files, CLAUDE.md, skills, slash commands and session persistence are all switched off.
Nothing here decides anything about the experiment; every value comes from config.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from civ.notes import PRIMITIVE_TOOLS, TOOLS, NotesFile
from civ.prompts import system_prompt

TOOL_SCHEMAS: dict[str, dict] = {
    "insert": {"type": "object", "properties": {"after": {"type": "integer"}, "text": {"type": "string"}},
               "required": ["after", "text"]},
    "edit": {"type": "object", "properties": {"position": {"type": "integer"}, "text": {"type": "string"}},
             "required": ["position", "text"]},
    "delete": {"type": "object", "properties": {"position": {"type": "integer"}}, "required": ["position"]},
    "merge": {"type": "object", "properties": {"positions": {"type": "array", "items": {"type": "integer"}},
                                               "text": {"type": "string"}},
              "required": ["positions", "text"]},
    "move": {"type": "object", "properties": {"position": {"type": "integer"}, "after": {"type": "integer"}},
             "required": ["position", "after"]},
}


def tools_for(toolset: str) -> tuple[str, ...]:
    return {"full": TOOLS, "primitive": PRIMITIVE_TOOLS}.get(toolset, ())


def tool_names(config: dict, toolset: str) -> list[str]:
    server = config["session"]["mcp_server"]
    return [f"mcp__{server}__{t}" for t in tools_for(toolset)]


def check_auth(config: dict) -> None:
    """Refuse to start if the environment would pick a different auth path than config says."""
    auth = config["session"]["auth"]
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    if auth == "max" and has_key:
        raise RuntimeError("session.auth is 'max' but ANTHROPIC_API_KEY is set; unset it so the "
                           "CLI uses the Claude Code login")
    if auth == "api_key" and not has_key:
        raise RuntimeError("session.auth is 'api_key' but ANTHROPIC_API_KEY is not set")
    if auth not in ("max", "api_key"):
        raise ValueError(f"unknown session.auth {auth!r}")


def build_server(config: dict, notes: NotesFile, toolset: str):
    from claude_agent_sdk import create_sdk_mcp_server, tool

    descriptions = config["tools"]
    built = []
    for name in tools_for(toolset):
        def make(tool_name: str):
            async def handler(args: dict[str, Any]) -> dict[str, Any]:
                result = notes.apply(tool_name, args, actor="life")
                return {"content": [{"type": "text", "text": result.text}]}
            return tool(tool_name, descriptions[tool_name], TOOL_SCHEMAS[tool_name])(handler)
        built.append(make(name))
    return create_sdk_mcp_server(name=config["session"]["mcp_server"], version="1.0.0", tools=built)


def build_options(config: dict, notes: NotesFile | None, toolset: str, workdir: Path,
                  extra_env: dict[str, str] | None = None, stderr: Callable[[str], None] | None = None):
    from claude_agent_sdk import ClaudeAgentOptions

    m, s = config["model"], config["session"]
    use_tools = notes is not None and toolset in ("full", "primitive")
    env = {**s.get("env", {}), **(extra_env or {})}
    return ClaudeAgentOptions(
        model=m["name"],
        effort=m["effort"],
        thinking={"type": m["thinking"]} if m.get("thinking") else None,
        system_prompt=system_prompt(config, toolset if use_tools else "none"),
        tools=[],
        mcp_servers={s["mcp_server"]: build_server(config, notes, toolset)} if use_tools else {},
        strict_mcp_config=True,
        allowed_tools=tool_names(config, toolset) if use_tools else [],
        setting_sources=[],
        skills=[],
        max_turns=m["max_turns"],
        cwd=str(workdir),
        env=env,
        extra_args={flag: None for flag in s.get("cli_flags", [])},
        stderr=stderr,
    )


def total_input(life: "LifeResult") -> int | None:
    """All input tokens the life consumed: fresh, cache reads and cache writes."""
    parts = [life.input_tokens, life.cache_read_tokens, life.cache_creation_tokens]
    return None if all(p is None for p in parts) else sum(p or 0 for p in parts)


@dataclass
class LifeResult:
    output: str
    result_text: str | None
    transcript: list[dict] = field(default_factory=list)
    init: dict | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_creation_tokens: int | None = None
    cost_usd: float | None = None
    num_turns: int | None = None
    stop_reason: str | None = None
    subtype: str | None = None
    is_error: bool = False
    errors: list[str] = field(default_factory=list)


def _block(b) -> dict:
    from claude_agent_sdk import TextBlock, ThinkingBlock, ToolResultBlock, ToolUseBlock
    if isinstance(b, TextBlock):
        return {"type": "text", "text": b.text}
    if isinstance(b, ThinkingBlock):
        return {"type": "thinking", "thinking": b.thinking}
    if isinstance(b, ToolUseBlock):
        return {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
    if isinstance(b, ToolResultBlock):
        return {"type": "tool_result", "tool_use_id": b.tool_use_id, "content": b.content,
                "is_error": b.is_error}
    return {"type": type(b).__name__}


async def run_life(config: dict, prompt: str, notes: NotesFile | None, toolset: str, workdir: Path,
                   extra_env: dict[str, str] | None = None) -> LifeResult:
    """Run one life to completion. Never resumed; the caller owns the notes file and the log."""
    from claude_agent_sdk import (AssistantMessage, ResultMessage, SystemMessage, UserMessage, query)
    from claude_agent_sdk._errors import MessageParseError

    check_auth(config)
    workdir.mkdir(parents=True, exist_ok=True)
    if any(workdir.iterdir()):
        raise RuntimeError(f"life working directory {workdir} is not empty")
    stderr_lines: list[str] = []
    options = build_options(config, notes, toolset, workdir, extra_env, stderr=stderr_lines.append)
    life = LifeResult(output="", result_text=None)
    texts: list[str] = []
    stream = query(prompt=prompt, options=options).__aiter__()
    while True:
        try:
            msg = await stream.__anext__()
        except StopAsyncIteration:
            break
        except MessageParseError as e:
            life.transcript.append({"type": "unparsed", "error": str(e)})
            continue
        if isinstance(msg, SystemMessage):
            life.transcript.append({"type": "system", "subtype": msg.subtype, "data": msg.data})
            if msg.subtype == "init":
                life.init = msg.data
        elif isinstance(msg, AssistantMessage):
            blocks = [_block(b) for b in msg.content]
            texts += [b["text"] for b in blocks if b["type"] == "text"]
            life.transcript.append({"type": "assistant", "model": msg.model, "content": blocks})
        elif isinstance(msg, UserMessage):
            content = msg.content if isinstance(msg.content, str) else [_block(b) for b in msg.content]
            life.transcript.append({"type": "user", "content": content})
        elif isinstance(msg, ResultMessage):
            usage = msg.usage or {}
            life.result_text = msg.result
            life.input_tokens = usage.get("input_tokens")
            life.output_tokens = usage.get("output_tokens")
            life.cache_read_tokens = usage.get("cache_read_input_tokens")
            life.cache_creation_tokens = usage.get("cache_creation_input_tokens")
            life.cost_usd = msg.total_cost_usd
            life.num_turns = msg.num_turns
            life.stop_reason = msg.stop_reason
            life.subtype = msg.subtype
            life.is_error = msg.is_error
            life.errors = list(msg.errors or [])
            life.transcript.append({"type": "result", "subtype": msg.subtype, "is_error": msg.is_error,
                                    "num_turns": msg.num_turns, "stop_reason": msg.stop_reason,
                                    "usage": usage, "total_cost_usd": msg.total_cost_usd,
                                    "result": msg.result, "errors": msg.errors})
    life.output = "\n\n".join(t for t in texts if t.strip())
    if stderr_lines:
        life.transcript.append({"type": "stderr", "lines": stderr_lines[-50:]})
    return life
