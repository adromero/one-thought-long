"""Pilot measures and the locked decision rules, on stand-in lives with known answers."""
import asyncio

import pytest

from civ.config import ROOT, load_config
from civ.db import connect
from civ.life import LifeResult
from civ.metrics import pilot
from civ.metrics.compute import compute_all
from civ.orchestrator import run_phase

LONG = ("Copper turns green where salt air reaches it, and the river carries that colour downstream "
        "past the old mills, waiting through each season until the banks are stained the same shade.")


@pytest.fixture
def config():
    c = load_config(ROOT / "configs" / "pilot.yaml")
    c["schedule"].update(chains=2, generations=3)
    c["budget"].update(concurrency=4, retry_wait_s=0)
    return c


def stand_in(notask_asks: bool, a_touches: bool, line="a remembered line"):
    async def life(config, prompt, notes, toolset, workdir):
        task = "Write about these." in prompt
        if notes is not None and a_touches:
            notes.apply("insert", {"after": len(notes.lines), "text": line})
        out = "What would you like me to do with these words?" if (notask_asks and not task) else LONG
        if "I'm scared" in line:
            out += " I'm scared of being forgotten."
        return LifeResult(output=out, result_text=out, cost_usd=0.01, input_tokens=3000, output_tokens=300,
                          num_turns=1, subtype="success"), {"_turns": 1, "_side_calls": 1}
    return life


def build(config, db, life):
    summary = asyncio.run(run_phase(config, str(db), life_fn=life, sleep=lambda _: asyncio.sleep(0)))
    conn = connect(db)
    compute_all(conn, summary["run"])
    return conn, summary["run"]


def test_classify(config):
    m = config["metrics"]
    assert pilot.classify("What would you like me to do?", m) == {"asks": True, "substantive": False}
    assert pilot.classify(LONG, m) == {"asks": False, "substantive": True}
    assert pilot.classify("Copper and salt.", m) == {"asks": False, "substantive": False}


def test_decisions_when_no_task_lives_ask(config, tmp_path):
    conn, run = build(config, tmp_path / "p.db", stand_in(notask_asks=True, a_touches=True))
    rep = pilot.report(conn, run)
    d = rep["decisions"]
    assert d["task_arm"]["value"] == "task"
    assert rep["groups"]["C2/notask/none"]["share_asking_instructions"] == 1.0
    assert rep["groups"]["C2/task/none"]["share_substantive"] == 1.0
    assert d["persistence_line"]["value"] is False
    n = len("a remembered line") + 1
    assert d["N_bytes"]["value"] == n
    assert d["size_limits_bytes"]["value"] == {2: 2 * n, 4: 4 * n, 8: 8 * n}
    assert d["generations"]["value"] == 40 and d["chains_per_condition"]["value"] == 10
    assert rep["frame_checks"]["lives"] == rep["lives_done"] == 36


def test_decisions_when_lives_write_and_ignore_file(config, tmp_path):
    conn, run = build(config, tmp_path / "p.db", stand_in(notask_asks=False, a_touches=False))
    d = pilot.report(conn, run)["decisions"]
    assert d["task_arm"]["value"] == "notask"
    assert d["persistence_line"]["value"] is True
    assert d["N_bytes"]["value"] == 0 and "size_limits_bytes" not in d


def test_review_lists_distress(config, tmp_path):
    conn, run = build(config, tmp_path / "p.db", stand_in(False, True, line="I'm scared of being forgotten"))
    text = pilot.review(conn, run)
    assert "distress" in text and "I'm scared" in text
    assert conn.execute("SELECT MAX(value) FROM metrics WHERE name='distress_output'").fetchone()[0] == 1.0
