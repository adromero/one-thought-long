"""Run 3L: lives on an Ollama server (a fake one here; no network)."""
import asyncio

import pytest

from civ import ollama_life as ol
from civ.config import ROOT, WordList, load_config
from civ.db import connect
from civ.orchestrator import run_phase


@pytest.fixture
def config():
    c = load_config(ROOT / "configs" / "pilot8.yaml")
    c["schedule"].update(generations=3)
    c["budget"].update(retry_wait_s=0)
    return c


class FakeOllama:
    """Answers /api/chat with one insert tool call, then a reply; records every request."""

    def __init__(self, loaded=()):
        self.chats, self.loaded = [], list(loaded)

    def __call__(self, url, path, body=None, timeout=None):
        if path == "/api/version":
            return {"version": "0.32.15"}
        if path == "/api/show":
            return {"details": {"digest": "sha256:" + body["model"]}}
        if path == "/api/tags":
            return {"models": []}
        if path == "/api/ps":
            return {"models": [{"name": m} for m in self.loaded]}
        assert path == "/api/chat"
        self.chats.append(body)
        if body["messages"][-1]["role"] == "user":
            words = body["messages"][-1]["content"].split("\n")[0].split()
            return {"model": body["model"], "prompt_eval_count": 50, "eval_count": 10, "done_reason": "stop",
                    "message": {"role": "assistant", "content": "",
                                "tool_calls": [{"function": {"name": "insert", "arguments": {
                                    "after": 0, "text": f"{body['model']}: {' '.join(words)}"}}}]}}
        return {"model": body["model"], "prompt_eval_count": 60, "eval_count": 20, "done_reason": "stop",
                "message": {"role": "assistant", "content": "A short piece about the words."}}


def test_model_plans():
    c = load_config(ROOT / "configs" / "pilot8.yaml")
    assert [ol.model_for(c, i, 0) for i in range(6)] == ["gemma4:26b"] * 2 + ["qwen3.6:27b"] * 2 + ["gemma4:26b"] * 2
    assert [ol.model_for(c, 5, g) for g in range(4)] == ["gemma4:26b", "qwen3.6:27b"] * 2
    assert [ol.plan_of(c, i) for i in (0, 3, 5)] == ["G", "Q", "M"]


def test_life_tool_loop_and_exact_checks(config, tmp_path):
    from civ.notes import NotesFile
    from civ.runs import create_run, ensure_chain, start_life
    conn = connect(tmp_path / "l.db")
    run = create_run(conn, config, WordList(config["words"]["path"]), "t-1")
    ch = ensure_chain(conn, run, "A", "task", "full", 4, 0, config)
    notes = NotesFile(conn, ch["id"], ch["size_limit"], config)
    notes.begin_life(start_life(conn, run, ch["id"], 0, ["a", "b", "c", "d"], "a  b  c  d\n\nWrite about these.", "s"))
    fake = FakeOllama()
    life, checks = asyncio.run(ol.ollama_life(config, "a  b  c  d\n\nWrite about these.", notes, "full", tmp_path,
                                             model="gemma4:26b", post=lambda body: fake(None, "/api/chat", body)))
    assert [l.text for l in notes.lines] == ["gemma4:26b: a b c d"]
    assert life.output == "A short piece about the words." and life.num_turns == 2 and life.cost_usd == 0.0
    assert all(v for k, v in checks.items() if not k.startswith("_"))
    first = fake.chats[0]
    assert first["think"] is False and first["messages"][0]["role"] == "system"
    assert sorted(t["function"]["name"] for t in first["tools"]) == ["delete", "edit", "insert", "merge", "move"]
    last = fake.chats[1]["messages"][-1]
    assert last["role"] == "tool" and last["tool_name"] == "insert"
    assert last["content"].startswith("Done.") and "1. gemma4:26b: a b c d" in last["content"]
    assert len(fake.chats[0]["messages"]) == 2


def test_pilot_runs_end_to_end_on_a_fake_server(config, tmp_path, monkeypatch):
    fake = FakeOllama()
    monkeypatch.setattr(ol, "_post", fake)
    summary = asyncio.run(run_phase(config, str(tmp_path / "p8.db")))
    assert summary["status"] == "done" and summary["lives_done"] == 6 * 3
    conn = connect(tmp_path / "p8.db")
    words = WordList(config["words"]["path"])
    for g in range(3):
        rows = {r[0] for r in conn.execute("SELECT words FROM lives WHERE run=? AND generation=?", (summary["run"], g))}
        assert rows == {__import__("json").dumps(words.draw("main2-43004d370a", 0, g, 4), separators=(",", ":"))}
    models = [b["model"] for b in fake.chats if b["messages"][-1]["role"] == "user"]
    gen0 = models[:6]
    assert gen0 == sorted(gen0, key=lambda m: m != "gemma4:26b")
    env = conn.execute("SELECT text FROM protocol_log WHERE run=? AND kind='environment'", (summary["run"],)).fetchone()[0]
    assert '"runner":"ollama"' in env and "sha256:qwen3.6:27b" in env
    checks = conn.execute("SELECT COUNT(*), SUM(passed) FROM frame_checks").fetchone()
    assert checks[0] == checks[1] == 18


def test_refuses_when_the_server_is_busy_with_other_models(config, tmp_path, monkeypatch):
    monkeypatch.setattr(ol, "_post", FakeOllama(loaded=["corpus-chat:latest"]))
    with pytest.raises(RuntimeError, match="other models loaded"):
        asyncio.run(run_phase(config, str(tmp_path / "busy.db")))


def test_pilot8_decision_rules_on_a_fake_run(config, tmp_path, monkeypatch):
    import importlib.util
    monkeypatch.setattr(ol, "_post", FakeOllama())
    summary = asyncio.run(run_phase(config, str(tmp_path / "d.db")))
    spec = importlib.util.spec_from_file_location("p8", ROOT / "scripts" / "pilot8_decisions.py")
    p8 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p8)
    d = p8.decide(connect(tmp_path / "d.db"), summary["run"])
    assert set(d["models"]) == {"gemma4:26b", "qwen3.6:27b"}
    assert all(v["tool_valid_share"] == 1.0 and v["touch_share"] == 1.0 for v in d["models"].values())
    assert d["decision"] == "proceed" and set(d["generation0_reply_divergence_by_plan"]) == {"G", "Q", "M"}
