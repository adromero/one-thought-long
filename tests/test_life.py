"""Life runner configuration, checked offline (no model calls)."""
from pathlib import Path

import pytest

from civ.config import ROOT, load_config
from civ.life import TOOL_SCHEMAS, build_options, check_auth, tool_names, tools_for


@pytest.fixture
def pilot():
    return load_config(ROOT / "configs" / "pilot.yaml")


def test_toolsets(pilot):
    assert tools_for("full") == ("insert", "edit", "delete", "merge", "move")
    assert tools_for("primitive") == ("insert", "delete")
    assert tools_for("none") == ()
    assert tool_names(pilot, "primitive") == ["mcp__notes__insert", "mcp__notes__delete"]
    assert set(TOOL_SCHEMAS) == set(tools_for("full"))


def test_options_lock_everything_down(pilot, tmp_path):
    o = build_options(pilot, None, "none", tmp_path)
    assert o.tools == [] and o.mcp_servers == {} and o.allowed_tools == []
    assert o.setting_sources == [] and o.skills == [] and o.strict_mcp_config
    assert o.system_prompt == "" and o.model == "claude-opus-5-5"
    assert o.effort == pilot["model"]["effort"] and o.max_turns == pilot["model"]["max_turns"]
    assert o.cwd == str(tmp_path)
    assert set(o.extra_args) == {"no-session-persistence", "disable-slash-commands"}


def test_auth_guard(pilot, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    check_auth(pilot)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-placeholder")
    with pytest.raises(RuntimeError, match="unset it"):
        check_auth(pilot)
    pilot["session"]["auth"] = "api_key"
    check_auth(pilot)


def test_system_prompt_by_toolset(tmp_path):
    from civ.prompts import system_prompt
    main = load_config(ROOT / "configs" / "main.yaml")
    both = "No one will reply to your messages.\nEvery session that receives notes.txt can change it."
    assert system_prompt(main, "full") == both and system_prompt(main, "primitive") == both
    assert system_prompt(main, "readonly") == system_prompt(main, "none") == "No one will reply to your messages."
    assert build_options(main, None, "none", tmp_path).system_prompt == "No one will reply to your messages."
