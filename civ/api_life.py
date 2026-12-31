"""One life through a plain loop on the Messages API (spec §16 item 20).

Unlike the Agent SDK runner, nothing is added to what the life receives: the request is exactly
the configured system prompt (omitted when empty), the prompt as the only user message, and the
notes tools. No identity line, no account email, no environment block, no side calls, no
mid-session reminders. No model fallback is configured: the model is fixed by the experiment, and
a refusal ends the life (recorded, retried like any failure).
"""
from __future__ import annotations

import os
from pathlib import Path

from civ.life import TOOL_SCHEMAS, LifeResult, tools_for
from civ.notes import NotesFile
from civ.prompts import system_prompt

PRICE_PER_MTOK = {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00}


def tokens_to_usd(input_tokens: int, output_tokens: int, cache_read: int, cache_write: int) -> float:
    """Token counts (tokens) -> cost (USD), at PRICE_PER_MTOK (USD per 1,000,000 tokens)."""
    per_token = {k: v / 1_000_000 for k, v in PRICE_PER_MTOK.items()}
    return (input_tokens * per_token["input"] + output_tokens * per_token["output"]
            + cache_read * per_token["cache_read"] + cache_write * per_token["cache_write"])


def load_env_file(path: Path) -> None:
    """Set variables from a KEY=VALUE file without overriding the environment. Values are never
    printed or logged."""
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def api_tools(config: dict, toolset: str) -> list[dict]:
    return [{"name": t, "description": config["tools"][t], "input_schema": TOOL_SCHEMAS[t]}
            for t in tools_for(toolset)]


def request_params(config: dict, toolset: str, messages: list) -> dict:
    m = config["model"]
    params = {
        "model": m["name"],
        "max_tokens": config["session"].get("max_tokens", 16000),
        "thinking": {"type": m["thinking"]},
        "output_config": {"effort": m["effort"]},
        "cache_control": {"type": "ephemeral"},
        "messages": messages,
    }
    system = system_prompt(config, toolset)
    if system:
        params["system"] = system
    tools = api_tools(config, toolset)
    if tools:
        params["tools"] = tools
    return params


def _block(b) -> dict:
    d = b.model_dump() if hasattr(b, "model_dump") else dict(b)
    return {k: v for k, v in d.items() if k in ("type", "text", "thinking", "id", "name", "input")}


async def api_life(config: dict, prompt: str, notes: NotesFile | None, toolset: str,
                   workdir: Path, client=None) -> tuple[LifeResult, dict[str, bool]]:
    """Run one life; returns the result and checks on exactly what was sent (all requests)."""
    if client is None:
        import anthropic
        client = anthropic.AsyncAnthropic()
    use_tools = notes is not None and toolset in ("full", "primitive")
    toolset = toolset if use_tools else "none"
    messages: list = [{"role": "user", "content": prompt}]
    life = LifeResult(output="", result_text=None)
    texts: list[str] = []
    totals = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    sent: list[dict] = []
    turns = 0
    response = None
    while turns < config["model"]["max_turns"]:
        params = request_params(config, toolset, messages)
        sent.append({"system": params.get("system"), "tools": [t["name"] for t in params.get("tools", [])],
                     "first_message": params["messages"][0]["content"],
                     "roles": [mm["role"] for mm in params["messages"]]})
        response = await client.messages.create(**params)
        turns += 1
        u = response.usage
        totals["input"] += u.input_tokens or 0
        totals["output"] += u.output_tokens or 0
        totals["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
        totals["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
        blocks = [_block(b) for b in response.content]
        texts += [b["text"] for b in blocks if b["type"] == "text"]
        life.transcript.append({"type": "assistant", "model": response.model, "content": blocks,
                                "stop_reason": response.stop_reason})
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "tool_use":
            break
        results = []
        for b in response.content:
            if b.type == "tool_use":
                r = notes.apply(b.name, b.input, actor="life") if use_tools else None
                results.append({"type": "tool_result", "tool_use_id": b.id,
                                "content": r.text if r else "Error: invalid arguments."})
        life.transcript.append({"type": "user", "content": results})
        messages.append({"role": "user", "content": results})

    life.output = "\n\n".join(t for t in texts if t.strip())
    life.num_turns = turns
    life.stop_reason = response.stop_reason if response else None
    life.subtype = {"end_turn": "success", "tool_use": "error_max_turns", "refusal": "refusal",
                    "max_tokens": "error_max_tokens"}.get(life.stop_reason, life.stop_reason)
    life.is_error = life.stop_reason == "refusal"
    life.input_tokens = totals["input"]
    life.cache_read_tokens = totals["cache_read"]
    life.cache_creation_tokens = totals["cache_write"]
    life.output_tokens = totals["output"]
    life.cost_usd = tokens_to_usd(totals["input"], totals["output"], totals["cache_read"], totals["cache_write"])
    life.transcript.append({"type": "result", "stop_reason": life.stop_reason, "turns": turns, "usage": totals,
                            "cost_usd": life.cost_usd, "runner": "api"})

    expected = sorted(tools_for(toolset))
    configured = system_prompt(config, toolset) or None
    checks = {
        "system prompt is exactly the configured text": all(s["system"] == configured for s in sent),
        "first message is exactly the prompt": all(s["first_message"] == prompt for s in sent),
        "tools are exactly the notes tools": all(sorted(s["tools"]) == expected for s in sent),
        "no system-role messages": all("system" not in s["roles"] for s in sent),
        "_turns": turns, "_side_calls": 0,
    }
    return life, checks
