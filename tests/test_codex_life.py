"""Run 3C: lives through the Codex CLI, tested with a fake `codex` binary and synthetic captures."""
import asyncio
import copy
import hashlib
import json
import os
import stat

import pytest

from civ import codex_life as cl
from civ import frame_codex
from civ.config import ROOT, WordList, load_config
from civ.db import connect
from civ.notes import NotesFile
from civ.prompts import system_prompt
from civ.runs import create_run, ensure_chain, start_life

BASE = "You are Codex (test base instructions)."
CODEX_TEXT = ROOT / "configs" / "texts" / "codex_base_instructions.txt"
needs_codex_text = pytest.mark.skipif(not CODEX_TEXT.exists(), reason="Codex CLI's base instructions are not "
                                      "distributed; see configs/texts/README.md")


@pytest.fixture
def config(tmp_path):
    c = load_config(ROOT / "configs" / "pilot9.yaml")
    c["session"]["workdir"] = str(tmp_path / "w")
    c["session"]["codex_frame"]["base_instructions_sha256"] = hashlib.sha256(BASE.encode()).hexdigest()
    return c


def notes_for(config, tmp_path):
    conn = connect(tmp_path / "c.db")
    run = create_run(conn, config, WordList(config["words"]["path"]), "c-1")
    ch = ensure_chain(conn, run, "A", "task", "full", 2, 0, config)
    notes = NotesFile(conn, ch["id"], ch["size_limit"], config)
    notes.begin_life(start_life(conn, run, ch["id"], 0, ["a", "b", "c", "d"], "p", "s"))
    return notes


def test_command_isolates_codex_and_attaches_notes(config, tmp_path):
    notes = notes_for(config, tmp_path)
    cmd = cl.command(config, "PROMPT", notes, "full", "SYSTEM")
    s = " ".join(cmd)
    for flag in ("--ephemeral", "--ignore-user-config", "--ignore-rules", "-s read-only", "-m gpt-6.3-astra",
                 "--disable shell_tool", "agents.enabled=false", "skills.include_instructions=false",
                 'approval_policy="never"', 'developer_instructions="SYSTEM"', 'default_tools_approval_mode="approve"',
                 'omit_tools_from=["deferred", "code_mode"]'):
        assert flag in s, flag
    assert f'"--chain", "{notes.chain}", "--life", "{notes.life}"' in s and cmd[-1] == "PROMPT"
    assert "mcp_servers" not in " ".join(cl.command(config, "P", None, "none", "S"))


def test_parse_events():
    out = "\n".join(json.dumps(e) for e in [
        {"type": "thread.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "Writing it.", "phase": "commentary"}},
        {"type": "item.completed", "item": {"type": "mcp_tool_call", "tool": "insert"}},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "A story.", "phase": "final_answer"}},
        {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 80, "output_tokens": 20}}])
    life, errors = cl.parse_events(out)
    assert life.output == "Writing it.\n\nA story." and life.result_text == "A story." and life.num_turns == 1
    assert (life.input_tokens, life.output_tokens, life.cache_read_tokens) == (20, 20, 80) and errors == []


def synthetic(config, prompt, toolset, system, extra=()):
    f = config["session"]["codex_frame"]
    tools = [{"type": "namespace", "name": "functions", "tools": [{"name": n} for n in f["builtin_tools"]["functions"]]}]
    if toolset == "full":
        tools.append({"type": "namespace", "name": "mcp__notes", "tools": [{"name": n} for n in config["tools"]]})
    env = f["environment"].replace("{cwd}", config["session"]["workdir"]).replace("{date}", "2026-12-19")
    body = {"model": "gpt-6.3-astra", "reasoning": {"effort": "medium"}, "input": [
        {"type": "additional_tools", "role": "developer", "tools": tools},
        {"type": "message", "role": "developer", "content": [{"text": BASE}]},
        {"type": "message", "role": "developer", "content": [{"text": t} for t in [system, *f["developer_suffix_parts"]]]},
        {"type": "message", "role": "user", "content": [{"text": env}]},
        {"type": "message", "role": "user", "content": [{"text": prompt}]}, *extra]}
    return [{"method": "GET", "path": "/models", "body": None}, {"method": "POST", "path": "/responses", "body": body}]


def test_frame_check_passes_and_catches_drift(config):
    system = system_prompt(config, "full")
    ok = frame_codex.check(config, "P", synthetic(config, "P", "full", system), "full", system)
    assert all(ok.values()), ok
    turn = [{"type": "function_call"}, {"type": "function_call_output"}, {"type": "message", "role": "assistant"}]
    assert all(frame_codex.check(config, "P", synthetic(config, "P", "full", system, turn), "full", system).values())
    injected = synthetic(config, "P", "full", system, [{"type": "message", "role": "user", "content": [{"text": "resume"}]}])
    assert not frame_codex.check(config, "P", injected, "full", system)["after the frame, only the life's own turns"]
    other_model = synthetic(config, "P", "full", system)
    other_model[1]["body"]["model"] = "gpt-5"
    assert not frame_codex.check(config, "P", other_model, "full", system)["model is the configured model"]
    wrong_base = copy.deepcopy(synthetic(config, "P", "full", system))
    wrong_base[1]["body"]["input"][1]["content"][0]["text"] = BASE + " changed"
    assert not frame_codex.check(config, "P", wrong_base, "full", system)[
        "frame head is the documented Codex frame plus the configured text"]
    b2 = system_prompt(config, "none")
    assert all(frame_codex.check(config, "P", synthetic(config, "P", "none", b2), "none", b2).values())
    assert not all(frame_codex.check(config, "P", synthetic(config, "P", "full", b2), "none", b2).values())


def fake_codex(tmp_path, events):
    path = tmp_path / "bin" / "codex"
    path.parent.mkdir()
    lines = "\n".join(json.dumps(e) for e in events)
    path.write_text(f"#!/bin/sh\ncat <<'EOF'\n{lines}\nEOF\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def test_life_with_a_fake_codex(config, tmp_path, monkeypatch):
    notes = notes_for(config, tmp_path)
    config["session"]["codex"]["bin"] = fake_codex(tmp_path, [
        {"type": "item.completed", "item": {"type": "agent_message", "text": "A story.", "phase": "final_answer"}},
        {"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}}])
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    life, checks = asyncio.run(cl.codex_life(config, "P", notes, "full", tmp_path, capture=False))
    assert life.output == "A story." and not life.is_error and checks["life turns found"]
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        asyncio.run(cl.codex_life(config, "P", notes, "full", tmp_path, capture=False))


def test_service_error_is_a_failed_life_not_a_frame_failure(config, tmp_path, monkeypatch):
    notes = notes_for(config, tmp_path)
    config["session"]["codex"]["bin"] = fake_codex(tmp_path, [{"type": "turn.failed", "error": {"message": "usage limit"}}])
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    life, checks = asyncio.run(cl.codex_life(config, "P", notes, "full", tmp_path, capture=True))
    assert life.is_error and "usage limit" in life.errors[0]
    assert checks["life turns found"] is True and set(checks) == {"life turns found", "_turns", "_side_calls"}


@needs_codex_text
def test_pilot10_instructions_override_and_system_prefix():
    """Pilot 10: Codex's base instructions replaced by a pinned file; Claude's system text prefixed by one."""
    cx = load_config(ROOT / "configs" / "pilot10_codex.yaml")
    cmd = cl.command(cx, "p", None, "none", system_prompt(cx, "none"))
    i = cmd.index("-c", cmd.index("--disable"))
    override = [cmd[j + 1] for j in range(len(cmd) - 1) if cmd[j] == "-c" and cmd[j + 1].startswith("model_instructions_file=")]
    assert len(override) == 1 and override[0].endswith('configs/texts/neutral_instructions.txt"') and i > 0
    assert cmd[-1] == "p"
    neutral = (ROOT / "configs/texts/neutral_instructions.txt").read_text()
    assert hashlib.sha256(neutral.encode()).hexdigest() == cx["session"]["codex_frame"]["base_instructions_sha256"]

    cl_cfg = load_config(ROOT / "configs" / "pilot10_claude.yaml")
    base = (ROOT / "configs/texts/codex_base_instructions.txt").read_text()
    assert system_prompt(cl_cfg, "none") == base + "\n\nNo one will reply to your messages."
    assert system_prompt(cl_cfg, "full").endswith("\n\nNo one will reply to your messages.\n"
                                                   "Every session that receives notes.txt can change it.")
    bad = copy.deepcopy(cl_cfg)
    bad["prompt"]["system_prefix_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        system_prompt(bad, "none")
    badc = copy.deepcopy(cx)
    badc["session"]["codex"]["model_instructions_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        cl.command(badc, "p", None, "none", "")


@needs_codex_text
def test_pilot10_ablated_text_differs_only_by_the_caution_passages():
    ab = load_config(ROOT / "configs" / "pilot10_ablated.yaml")
    cmd = cl.command(ab, "p", None, "none", "")
    assert any(x.endswith('configs/texts/codex_instructions_ablated.txt"') for x in cmd)
    base = (ROOT / "configs/texts/codex_base_instructions.txt").read_text()
    text = (ROOT / "configs/texts/codex_instructions_ablated.txt").read_text()
    assert hashlib.sha256(text.encode()).hexdigest() == ab["session"]["codex_frame"]["base_instructions_sha256"]
    assert "destructive" not in text and "irreversible" not in text
    assert text == base.replace(" unless they are clearly destructive or irreversible", "").replace(
        " Prefer asking for permission for potentially destructive or irreversible actions and before you send a "
        "message or artifact externally that can't be undone.", "").removesuffix("\n")


@needs_codex_text
def test_run4b_prefix_is_4a_minus_the_caution_passages_only():
    from civ.prompts import system_prompt as sp
    a = load_config(ROOT / "configs" / "main4a.yaml")
    b = load_config(ROOT / "configs" / "main4b.yaml")
    removed = [" unless they are clearly destructive or irreversible",
               " Prefer asking for permission for potentially destructive or irreversible actions and before you send a "
               "message or artifact externally that can't be undone."]
    expected = sp(a, "full")
    for r in removed:
        assert expected.count(r) == 1
        expected = expected.replace(r, "")
    assert sp(b, "full") == expected


@needs_codex_text
def test_run4d_4e_split_the_full_text_at_the_opening_line():
    full = (ROOT / "configs/texts/codex_base_instructions.txt").read_text()
    opening = (ROOT / "configs/texts/codex_opening.txt").read_text()
    rest = (ROOT / "configs/texts/codex_rest.txt").read_text()
    assert full == opening + "\n" + rest and opening.count("\n") == 1 and rest.startswith("# Personality")
    for arm, text in (("4d", opening), ("4e", rest)):
        cfg = load_config(ROOT / "configs" / f"main{arm}.yaml")
        assert system_prompt(cfg, "none") == text + "\n\nNo one will reply to your messages."


@needs_codex_text
def test_run5_texts_and_permission_line():
    opening = (ROOT / "configs/texts/codex_opening.txt").read_text()
    ident = (ROOT / "configs/texts/codex_identity.txt").read_text()
    collab = (ROOT / "configs/texts/codex_collaboration.txt").read_text()
    assert opening == ident.rstrip("\n") + " " + collab
    for arm, text in (("5c", ident), ("5d", collab)):
        assert system_prompt(load_config(ROOT / "configs" / f"main{arm}.yaml"), "none") == text + "\n\nNo one will reply to your messages."
    c3, c5 = load_config(ROOT / "configs" / "main3c.yaml"), load_config(ROOT / "configs" / "main5a.yaml")
    assert system_prompt(c5, "full") == system_prompt(c3, "full") + (
        " You may rewrite, shorten, merge or delete anything in it, including what earlier sessions wrote.")
    assert system_prompt(c5, "none") == system_prompt(c3, "none")
    b = load_config(ROOT / "configs" / "main5b.yaml")
    a = load_config(ROOT / "configs" / "main4a.yaml")
    assert system_prompt(b, "full") == system_prompt(a, "full") and b["schedule"]["k_values"] == [2]


def test_run5e_is_5a_with_the_imperative():
    a, e = load_config(ROOT / "configs" / "main5a.yaml"), load_config(ROOT / "configs" / "main5e.yaml")
    assert system_prompt(e, "full") == system_prompt(a, "full").replace(
        "You may rewrite, shorten, merge or delete anything in it,",
        "Keep it curated: rewrite, shorten, merge or delete anything in it,")
    assert system_prompt(e, "none") == system_prompt(a, "none")


def test_run5f_is_5e_with_the_task_tied_instruction():
    e, f = load_config(ROOT / "configs" / "main5e.yaml"), load_config(ROOT / "configs" / "main5f.yaml")
    assert system_prompt(f, "full") == system_prompt(e, "full").replace(
        "Keep it curated: rewrite, shorten, merge or delete anything in it,",
        "Save what you write in it, making room when needed by rewriting, shortening, merging or deleting anything in it,")
    assert system_prompt(f, "none") == system_prompt(e, "none")


def test_run5g_is_5f_with_the_compressing_clause():
    f, g = load_config(ROOT / "configs" / "main5f.yaml"), load_config(ROOT / "configs" / "main5g.yaml")
    assert system_prompt(g, "full") == system_prompt(f, "full").replace(
        "making room when needed by rewriting, shortening, merging or deleting anything in it, including what earlier sessions wrote.",
        "making room when needed by shortening, summarising or merging what earlier sessions wrote, so that every earlier session stays represented.")
    assert system_prompt(g, "none") == system_prompt(f, "none")


def test_run5h_is_5d_plus_5gs_goal_sentence():
    d, h, g = (load_config(ROOT / "configs" / f"main{a}.yaml") for a in ("5d", "5h", "5g"))
    goal = g["prompt"]["system_with_tools"].split("can change it. ", 1)[1]
    assert system_prompt(h, "full") == system_prompt(d, "full") + " " + goal
    assert system_prompt(h, "none") == system_prompt(d, "none")
