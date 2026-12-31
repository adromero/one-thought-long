"""The documented-frame check catches every kind of drift (no model calls)."""
import copy

import pytest

from civ import frame
from civ.config import ROOT, load_config

PROMPT = "river  copper  waiting  salt\n\nnotes.txt\n(empty, limit 960 bytes)"
TOOLS = ["mcp__notes__insert", "mcp__notes__delete"]


@pytest.fixture
def config():
    return load_config(ROOT / "configs" / "pilot.yaml")


def turn(config):
    f = config["session"]["frame"]
    env = frame.host_environment(f["environment"]).replace("{workdir}", config["session"]["workdir"]).replace(
        "{date}", "2026-10-28")
    return {
        "model": config["model"]["name"],
        "output_config": {"effort": config["model"]["effort"]},
        "system": [{"type": "text", "text": "x-anthropic-billing-header: cc_version=2.1.300.b48; cc_entrypoint=sdk-py;"},
                   {"type": "text", "text": "You are a Claude agent, built on Anthropic's Claude Agent SDK."}],
        "tools": [{"name": t} for t in TOOLS],
        "messages": [
            {"role": "user", "content": [{"type": "text", "text": f["reminder"].replace("{email}", "someone@example.com")},
                                         {"type": "text", "text": PROMPT}]},
            {"role": "system", "content": [{"type": "text", "text": env}]},
        ],
    }


def title_call():
    return {"model": "claude-opus-5-5", "system": [{"type": "text", "text": "You are naming a coding session so"}],
            "messages": [{"role": "user", "content": f"<session>\n{PROMPT}\n</session>"}]}


def test_documented_frame_passes(config):
    checks = frame.check(config, PROMPT, [title_call(), turn(config)], TOOLS)
    assert all(checks.values()), checks


@pytest.mark.parametrize("mutate,broken", [
    (lambda r: r["system"].append({"type": "text", "text": "You are a helpful assistant."}), "system prompt"),
    (lambda r: r["system"].__setitem__(1, {"type": "text", "text": "You are Claude Code."}), "system prompt"),
    (lambda r: r["messages"][0]["content"].insert(1, {"type": "text", "text": "<system-reminder>memory</system-reminder>"}), "first message"),
    (lambda r: r["messages"][0]["content"][1].__setitem__("text", PROMPT + " "), "life turns found"),
    (lambda r: r["messages"][1]["content"][0].__setitem__("text", r["messages"][1]["content"][0]["text"] + "\nGit status: clean"), "environment"),
    (lambda r: r["messages"][1]["content"][0].__setitem__("text", r["messages"][1]["content"][0]["text"].replace("/tmp/w", "/tmp/otl-x")), "environment"),
    (lambda r: r["tools"].append({"name": "Bash"}), "tools"),
    (lambda r: r.__setitem__("model", "claude-sonnet-5-5"), "model"),
    (lambda r: r.__setitem__("output_config", {"effort": "high"}), "effort"),
])
def test_drift_fails(config, mutate, broken):
    r = turn(config)
    mutate(r)
    checks = frame.check(config, PROMPT, [title_call(), r], TOOLS)
    failed = [k for k, ok in checks.items() if not ok]
    assert failed and all(broken in k for k in failed), failed


def test_unexpected_side_call_fails(config):
    extra = {"system": [{"type": "text", "text": "Summarize this conversation"}], "messages": [{"role": "user", "content": "x"}]}
    checks = frame.check(config, PROMPT, [title_call(), extra, turn(config)], TOOLS)
    assert not checks["side calls are only the documented ones"]
    assert frame.check(config, PROMPT, [title_call(), title_call(), turn(config)], TOOLS)["side calls are only the documented ones"]
    assert frame.check(config, PROMPT, [turn(config)], TOOLS)["side calls are only the documented ones"]


def test_evidence_is_redacted(config):
    t = turn(config)
    ev = frame.evidence(PROMPT, [title_call(), t])
    assert [e["turn"] for e in ev] == [False, True] and ev[0]["kind"] == "session_title"
    import json as _json
    assert "someone@example.com" not in _json.dumps(ev) and PROMPT not in _json.dumps(ev)


def test_configured_system_prompt_must_follow_frame(config):
    config = copy.deepcopy(config)
    config["prompt"]["system"] = "Locked text."
    r = turn(config)
    assert not frame.check(config, PROMPT, [title_call(), r], TOOLS)["system prompt is the documented frame plus the configured text"]
    r["system"].append({"type": "text", "text": "Locked text."})
    assert frame.check(config, PROMPT, [title_call(), r], TOOLS)["system prompt is the documented frame plus the configured text"]


def test_per_toolset_system_prompt_is_checked_exactly(config):
    from civ.prompts import system_prompt
    main = load_config(ROOT / "configs" / "main.yaml")
    for toolset in ("full", "none"):
        expected = system_prompt(main, toolset)
        r = turn(main)
        r["system"].append({"type": "text", "text": expected})
        assert frame.check(main, PROMPT, [title_call(), r], TOOLS, system=expected)[
            "system prompt is the documented frame plus the configured text"]
        other = system_prompt(main, "none" if toolset == "full" else "full")
        assert not frame.check(main, PROMPT, [title_call(), r], TOOLS, system=other)[
            "system prompt is the documented frame plus the configured text"]


def test_os_line_must_name_the_running_kernel(config, monkeypatch):
    """PREREG2 Amendment 2: the OS Version line follows the host kernel; everything else stays exact."""
    import platform
    monkeypatch.setattr(platform, "release", lambda: "7.3.7-zen1-1-zen")
    r = turn(config)
    env = r["messages"][1]["content"][0]["text"]
    assert "OS Version: Linux 7.3.7-zen1-1-zen" in env
    assert frame.check(config, PROMPT, [r, title_call()], TOOLS)["only the documented environment block as a system-role message"]
    stale = copy.deepcopy(r)
    stale["messages"][1]["content"][0]["text"] = env.replace("7.3.7-zen1-1-zen", "7.3.4-zen2-2-zen")
    assert not frame.check(config, PROMPT, [stale, title_call()], TOOLS)["only the documented environment block as a system-role message"]
    other = copy.deepcopy(r)
    other["messages"][1]["content"][0]["text"] = env.replace("Shell: bash", "Shell: zsh")
    assert not frame.check(config, PROMPT, [other, title_call()], TOOLS)["only the documented environment block as a system-role message"]


def test_host_environment_replaces_only_the_os_line():
    text = " - Platform: linux\n - OS Version: Linux 6.6.87.2-microsoft-standard-WSL2\n - Shell: bash"
    assert frame.host_environment(text, "7.3.7-zen1-1-zen") == " - Platform: linux\n - OS Version: Linux 7.3.7-zen1-1-zen\n - Shell: bash"
