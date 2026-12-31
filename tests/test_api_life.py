"""Plain Messages API runner, with a fake client (no network, no key)."""
import asyncio
from types import SimpleNamespace as NS

import pytest

from civ.api_life import api_life, request_params, tokens_to_usd
from civ.config import ROOT, load_config
from civ.notes import NotesFile


@pytest.fixture
def cfg():
    return load_config(ROOT / "configs" / "pilot4.yaml")


class FakeClient:
    """Replies with scripted turns and records every request."""

    def __init__(self, turns):
        self.turns, self.requests = list(turns), []
        self.messages = NS(create=self._create)

    async def _create(self, **params):
        self.requests.append(params)
        content, stop = self.turns.pop(0)
        usage = NS(input_tokens=1000, output_tokens=200, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return NS(content=content, stop_reason=stop, usage=usage, model=params["model"])


def text(t):
    return NS(type="text", text=t, model_dump=lambda: {"type": "text", "text": t})


def tool(i, name, inp):
    return NS(type="tool_use", id=i, name=name, input=inp,
              model_dump=lambda: {"type": "tool_use", "id": i, "name": name, "input": inp})


def test_cost_units():
    assert tokens_to_usd(1_000_000, 0, 0, 0) == pytest.approx(4.00)
    assert tokens_to_usd(0, 1_000_000, 0, 0) == pytest.approx(20.00)
    assert tokens_to_usd(0, 0, 1_000_000, 0) == pytest.approx(0.20)
    assert tokens_to_usd(5000, 2000, 0, 0) == pytest.approx(0.06)


def test_request_is_exactly_the_configured_content(cfg):
    p = request_params(cfg, "full", [{"role": "user", "content": "P"}])
    assert "system" not in p
    assert [t["name"] for t in p["tools"]] == ["insert", "edit", "delete", "merge", "move"]
    assert p["model"] == "claude-opus-5-5" and p["output_config"] == {"effort": "medium"}
    assert p["thinking"] == {"type": "adaptive"} and "fallbacks" not in p
    assert p["messages"] == [{"role": "user", "content": "P"}]


def test_tool_loop_writes_through_the_notes_store(cfg, conn, life):
    notes = NotesFile(conn, 1, 120, cfg)
    notes.begin_life(life)
    client = FakeClient([
        ([text("Writing."), tool("t1", "insert", {"after": 0, "text": "a line"})], "tool_use"),
        ([text("Done.")], "end_turn"),
    ])
    result, checks = asyncio.run(api_life(cfg, "P", notes, "full", ROOT, client=client))
    assert notes.texts() == ["a line"]
    assert result.output == "Writing.\n\nDone." and result.num_turns == 2 and result.subtype == "success"
    assert result.cost_usd == pytest.approx(2 * tokens_to_usd(1000, 200, 0, 0))
    second = client.requests[1]["messages"]
    assert second[2]["content"][0]["type"] == "tool_result" and "1. a line" in second[2]["content"][0]["content"]
    assert all(v for k, v in checks.items() if not k.startswith("_"))


def test_refusal_is_a_failed_life(cfg):
    client = FakeClient([([text("")], "refusal")])
    result, _ = asyncio.run(api_life(cfg, "P", None, "none", ROOT, client=client))
    assert result.is_error and result.subtype == "refusal"
