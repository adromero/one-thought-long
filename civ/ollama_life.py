"""One life through a plain tool loop on an Ollama server (run 3L; notes/run3-local-mixed-plan.md).

As in `civ/api_life.py`, nothing is added to what the life receives: each request holds exactly the
configured system prompt (omitted when empty), the prompt as the only user message before the life's
own turns, and the notes tools. There is no harness frame. Thinking is switched off and the sampling
options are fixed by config. The model comes from the chain's model plan (`model_for`), so chains can
alternate models by generation. Ollama reports no cost; tokens are recorded.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from civ.api_life import api_tools
from civ.life import LifeResult, tools_for
from civ.notes import NotesFile
from civ.prompts import system_prompt


def model_for(config: dict, chain_index: int, generation: int) -> str | None:
    """The model a chain's life uses at a generation: its plan's models taken in turn by generation
    (`schedule.model_plans`: name, chains [start, stop), models). None when the config has no plans."""
    for plan in config["schedule"].get("model_plans") or []:
        start, stop = plan["chains"]
        if start <= chain_index < stop:
            return plan["models"][generation % len(plan["models"])]
    return None


def plan_of(config: dict, chain_index: int) -> str | None:
    for plan in config["schedule"].get("model_plans") or []:
        if plan["chains"][0] <= chain_index < plan["chains"][1]:
            return plan["name"]
    return None


def _post(url: str, path: str, body: dict | None = None, timeout: float = 900) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url.rstrip("/") + path, data=data, headers={"Content-Type": "application/json"},
                                 method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def server_state(config: dict) -> dict:
    """Ollama version, the digest of every planned model, and which models are loaded now."""
    url = config["session"]["ollama_url"]
    models = sorted({m for p in config["schedule"].get("model_plans") or [] for m in p["models"]})
    digests = {}
    for m in models:
        show = _post(url, "/api/show", {"model": m}, timeout=60)
        digests[m] = (show.get("details") or {}).get("digest") or show.get("digest") or \
            next((x["digest"] for x in _post(url, "/api/tags", timeout=60)["models"] if x["name"] == m), None)
    loaded = [x["name"] for x in _post(url, "/api/ps", timeout=60).get("models", [])]
    return {"ollama": _post(url, "/api/version", timeout=60).get("version"), "models": digests, "loaded": loaded}


def busy_with_others(config: dict) -> list[str]:
    """Models loaded on the server that this run did not ask for: someone else is using it."""
    planned = {m for p in config["schedule"].get("model_plans") or [] for m in p["models"]}
    return [m for m in server_state(config)["loaded"] if m not in planned]


def ollama_tools(config: dict, toolset: str) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input_schema"]}} for t in api_tools(config, toolset)]


async def ollama_life(config: dict, prompt: str, notes: NotesFile | None, toolset: str, workdir: Path,
                      model: str | None = None, post=None) -> tuple[LifeResult, dict[str, bool]]:
    """Run one life; returns the result and checks on exactly what was sent (all requests)."""
    import asyncio
    post = post or (lambda body: _post(config["session"]["ollama_url"], "/api/chat", body))
    if model is None:
        raise ValueError("ollama_life needs the chain's model (schedule.model_plans)")
    use_tools = notes is not None and toolset in ("full", "primitive")
    toolset = toolset if use_tools else "none"
    system = system_prompt(config, toolset)
    tools = ollama_tools(config, toolset)
    base = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    messages = list(base)
    s = config["session"]
    life = LifeResult(output="", result_text=None)
    texts, sent = [], []
    totals = {"input": 0, "output": 0}
    turns, done = 0, None
    while turns < config["model"]["max_turns"]:
        body = {"model": model, "messages": list(messages), "stream": False, "think": False,
                "options": dict(s.get("ollama_options") or {}), "keep_alive": s.get("keep_alive", "10m")}
        if tools:
            body["tools"] = tools
        sent.append(body)
        resp = await asyncio.to_thread(post, body)
        turns += 1
        totals["input"] += resp.get("prompt_eval_count") or 0
        totals["output"] += resp.get("eval_count") or 0
        msg = resp.get("message") or {}
        if (msg.get("content") or "").strip():
            texts.append(msg["content"])
        calls = msg.get("tool_calls") or []
        life.transcript.append({"type": "assistant", "model": resp.get("model"), "content": msg.get("content"),
                                "tool_calls": calls, "done_reason": resp.get("done_reason")})
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        done = resp.get("done_reason")
        if not calls:
            break
        for call in calls:
            fn = call.get("function") or {}
            name, args = fn.get("name"), fn.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = None
            if use_tools and name in tools_for(toolset) and isinstance(args, dict):
                text = notes.apply(name, args, actor="life").text
            else:
                text = config["messages"]["bad_args"]
            life.transcript.append({"type": "tool", "name": name, "arguments": args, "result": text})
            messages.append({"role": "tool", "content": text, "tool_name": name})

    life.output = "\n\n".join(t for t in texts if t.strip())
    life.result_text = texts[-1] if texts else None
    life.num_turns = turns
    life.stop_reason = done
    life.subtype = "success" if turns < config["model"]["max_turns"] or done == "stop" else "error_max_turns"
    life.input_tokens, life.output_tokens = totals["input"], totals["output"]
    life.cost_usd = 0.0
    life.transcript.append({"type": "result", "model": model, "turns": turns, "usage": totals, "runner": "ollama"})
    expected_tools = sorted(tools_for(toolset))
    checks = {
        "system prompt is exactly the configured text": all(
            (b["messages"][0]["content"] == system) if system else b["messages"][0]["role"] != "system" for b in sent),
        "first message is exactly the prompt": all(b["messages"][len(base) - 1] == {"role": "user", "content": prompt}
                                                   for b in sent),
        "tools are exactly the notes tools": all(
            sorted(t["function"]["name"] for t in b.get("tools", [])) == expected_tools for b in sent),
        "model is the planned model": all(b["model"] == model for b in sent),
        "thinking is off": all(b["think"] is False for b in sent),
        "_turns": turns, "_side_calls": 0,
    }
    return life, checks
