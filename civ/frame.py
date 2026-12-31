"""Checks a life's captured API requests against the documented frame (spec §16 item 13).

The CLI adds fixed content to every life: two system-prompt lines, a reminder carrying the
login's email, an environment block, and one side call that titles the session. These were
accepted and documented; anything else, or any change to them, fails the check. The one exception
is the OS Version line of the environment block, which must name the kernel the host is running,
whatever the config pins (PREREG2 Amendment 2), as the date names the day.
"""
from __future__ import annotations

import re

EMAIL = r"[^\s@]+@[^\s@]+"
DATE = r"\d{4}-\d{2}-\d{2}"
SIDE_CALL_MARKERS = {"session_title": "You are naming a coding session"}


def _blocks(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    return [b.get("text", f"<{b.get('type')} block>") for b in content or []]


def _template(text: str, **fields: str) -> re.Pattern:
    """Exact text except for {placeholders}, which become the given regexes."""
    out, last = [], 0
    for m in re.finditer(r"\{(\w+)\}", text):
        out.append(re.escape(text[last:m.start()]))
        out.append(fields[m.group(1)])
        last = m.end()
    out.append(re.escape(text[last:]))
    return re.compile("".join(out), re.DOTALL)


def host_environment(text: str, release: str | None = None) -> str:
    """The configured environment block with its OS Version line set to the running kernel (PREREG2
    Amendment 2). The kernel is part of the host, like the date: each chunk logs it, and every chain
    at a generation runs in the same chunk, so all conditions see the same line."""
    import platform
    running = release or platform.release()
    return re.sub(r"(OS Version: Linux )\S+", lambda m: m.group(1) + running, text, count=1)


def is_turn(request: dict, prompt: str) -> bool:
    """A life's own turn holds the prompt as one block of its first message."""
    msgs = request.get("messages") or []
    return bool(msgs) and prompt in _blocks(msgs[0].get("content"))


def check(config: dict, prompt: str, requests: list[dict], expected_tools: list[str],
          system: str | None = None) -> dict[str, bool]:
    """`system` is the life's configured system prompt (prompts.system_prompt); defaults to
    prompt.system."""
    frame = config["session"]["frame"]
    turns = [r for r in requests if is_turn(r, prompt)]
    side = [r for r in requests if not is_turn(r, prompt)]
    checks: dict[str, bool] = {"life turns found": bool(turns)}
    if not turns:
        return checks

    system_patterns = [re.compile(p) for p in frame["system_blocks"]]
    configured = config["prompt"]["system"] if system is None else system
    reminder = _template(frame["reminder"], email=EMAIL)
    environment = _template(host_environment(frame["environment"]), workdir=re.escape(config["session"]["workdir"]),
                            date=DATE)

    def system_ok(r: dict) -> bool:
        blocks = _blocks(r.get("system"))
        extra = blocks[len(system_patterns):]
        return (len(blocks) >= len(system_patterns)
                and all(p.fullmatch(b) for p, b in zip(system_patterns, blocks))
                and extra == ([configured] if configured else []))

    def first_message_ok(r: dict) -> bool:
        blocks = _blocks(r["messages"][0].get("content"))
        return len(blocks) == 2 and bool(reminder.fullmatch(blocks[0])) and blocks[1] == prompt

    def system_messages_ok(r: dict) -> bool:
        sys_msgs = [m for m in r.get("messages", []) if m.get("role") == "system"]
        return len(sys_msgs) == 1 and all(environment.fullmatch(b) for b in _blocks(sys_msgs[0].get("content")))

    expected_side = set(frame.get("side_calls", []))
    side_kinds = [side_kind(r) for r in side]
    checks["system prompt is the documented frame plus the configured text"] = all(system_ok(r) for r in turns)
    checks["first message is the documented reminder plus exactly the prompt"] = all(first_message_ok(r) for r in turns)
    checks["only the documented environment block as a system-role message"] = all(system_messages_ok(r) for r in turns)
    checks["tools are exactly the notes tools"] = all(
        sorted(t.get("name") for t in r.get("tools") or []) == sorted(expected_tools) for r in turns)
    checks["model is the configured model"] = all(r.get("model") == config["model"]["name"] for r in turns)
    checks["effort is the configured effort"] = all(
        (r.get("output_config") or {}).get("effort") == config["model"]["effort"] for r in turns)
    checks["side calls are only the documented ones"] = all(k in expected_side for k in side_kinds)
    return checks


def side_kind(request: dict) -> str:
    system = "\n".join(_blocks(request.get("system")))
    return next((k for k, marker in SIDE_CALL_MARKERS.items() if marker in system), "unknown")


def evidence(prompt: str, requests: list[dict]) -> list[dict]:
    """A redacted description of every request, stored when a frame check fails: whether it was a
    life turn or a side call, its kind, the start of its system text and its message roles. The
    account email is replaced; nothing else from the life's content is kept."""
    out = []
    for r in requests:
        system = re.sub(EMAIL, "<email>", "\n".join(_blocks(r.get("system"))))
        out.append({"turn": is_turn(r, prompt), "kind": None if is_turn(r, prompt) else side_kind(r),
                    "system_start": system[:240], "roles": [m.get("role") for m in r.get("messages", [])],
                    "tools": len(r.get("tools") or [])})
    return out

