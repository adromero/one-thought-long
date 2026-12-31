"""Checks a Codex life's captured requests against the documented Codex frame (run 3C).

Codex sends each turn as a Responses API request whose input begins with: the tool namespaces
(`additional_tools`), Codex's base instructions (a developer message, pinned by sha256), a developer
message holding the configured system text followed by Codex's fixed permissions and tools notes, the
environment block, and the prompt. Later items are only the life's own turns (assistant messages,
reasoning, tool calls and their outputs). Anything else, or any change to these, fails the check.
The pins live in config `session.codex_frame` (filled from `scripts/verify_codex.py` captures).
"""
from __future__ import annotations

import hashlib
import re

DATE = r"\d{4}-\d{2}-\d{2}"
OWN_TURN_TYPES = {"reasoning", "function_call", "function_call_output", "custom_tool_call", "custom_tool_call_output"}


def _text(item: dict) -> list[str]:
    return [c.get("text", "") for c in item.get("content") or []]


def _tools(item: dict) -> dict[str, list[str]]:
    return {ns.get("name"): sorted(t.get("name") for t in ns.get("tools") or []) for ns in item.get("tools") or []}


def check(config: dict, prompt: str, requests: list[dict], toolset: str, system: str) -> dict:
    f = config["session"]["codex_frame"]
    posts = [r["body"] for r in requests if r.get("method") == "POST" and isinstance(r.get("body"), dict)
             and "input" in r["body"]]
    checks = {"life turns found": bool(posts)}
    if not posts:
        return checks
    expected_tools = {ns: sorted(names) for ns, names in f["builtin_tools"].items()}
    if toolset in ("full", "primitive"):
        expected_tools[f["notes_namespace"]] = sorted(config["tools"]) if toolset == "full" else None
    dev_parts = ([system] if system else []) + f["developer_suffix_parts"]
    env = re.compile(re.escape(f["environment"]).replace(re.escape("{cwd}"), re.escape(config["session"]["workdir"]))
                     .replace(re.escape("{date}"), DATE))

    def head_ok(b):
        inp = b["input"]
        if len(inp) < 5 or inp[0].get("type") != "additional_tools":
            return False
        tools_ok = _tools(inp[0]) == {k: v for k, v in expected_tools.items() if v is not None} or \
            (toolset == "primitive" and set(_tools(inp[0])) == set(expected_tools))
        base_ok = inp[1].get("role") == "developer" and len(_text(inp[1])) == 1 and \
            hashlib.sha256(_text(inp[1])[0].encode()).hexdigest() == f["base_instructions_sha256"]
        dev_ok = inp[2].get("role") == "developer" and _text(inp[2]) == dev_parts
        env_ok = inp[3].get("role") == "user" and len(_text(inp[3])) == 1 and bool(env.fullmatch(_text(inp[3])[0]))
        prompt_ok = inp[4].get("role") == "user" and _text(inp[4]) == [prompt]
        return tools_ok and base_ok and dev_ok and env_ok and prompt_ok

    def rest_ok(b):
        return all(i.get("type") in OWN_TURN_TYPES or (i.get("type") == "message" and i.get("role") == "assistant")
                   for i in b["input"][5:])

    checks["frame head is the documented Codex frame plus the configured text"] = all(head_ok(b) for b in posts)
    checks["after the frame, only the life's own turns"] = all(rest_ok(b) for b in posts)
    checks["model is the configured model"] = all(b.get("model") == config["model"]["name"] for b in posts)
    checks["effort is the configured effort"] = all((b.get("reasoning") or {}).get("effort") == config["model"]["effort"]
                                                    for b in posts)
    return checks
