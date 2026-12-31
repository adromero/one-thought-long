"""Orchestrator behaviour with a stand-in life (no model calls)."""
import asyncio
import copy
import json

import pytest

from civ.config import ROOT, load_config
from civ.db import connect
from civ.life import LifeResult
from civ.orchestrator import plan_chains, run_phase


class Crash(BaseException):
    """Simulates the process dying mid-life (not caught as a transient error)."""


@pytest.fixture
def config():
    c = load_config(ROOT / "configs" / "pilot.yaml")
    c["schedule"].update(chains=2, generations=3)
    c["budget"].update(concurrency=3, retry_wait_s=0)
    return c


async def no_sleep(_):
    return None


def fake(cost=0.01, fail_frame_at=None, raise_at=None, crash_at=None, errors_at=None):
    """A stand-in life: writes one line through the real tools if it has them."""
    calls = {"n": 0}

    async def life(config, prompt, notes, toolset, workdir):
        calls["n"] += 1
        n = calls["n"]
        words = prompt.split("\n")[0].split()
        if notes is not None and toolset in ("full", "primitive"):
            notes.apply("insert", {"after": len(notes.lines), "text": f"life {n}: {' '.join(words)}"})
        if crash_at == n:
            raise Crash()
        if raise_at == n:
            raise RuntimeError("CLI exited")
        result = LifeResult(output=f"Some thoughts on {' '.join(words)}.", result_text="ok", cost_usd=cost,
                            input_tokens=10, output_tokens=20, num_turns=1, subtype="success")
        if errors_at == n:
            result.is_error, result.subtype, result.errors = True, "error_during_execution", ["429 rate limit"]
        checks = {"system prompt is the documented frame plus the configured text": fail_frame_at != n,
                  "_turns": 1, "_side_calls": 1}
        return result, checks
    life.calls = calls
    return life


def run(config, db, life):
    return asyncio.run(run_phase(config, str(db), life_fn=life, sleep=no_sleep))


def test_plan_matches_pilot_design(config):
    groups = {c[:4] for c in plan_chains(config)}
    assert groups == {("A", a, t, 8) for a in ("notask", "task") for t in ("full", "primitive")} | \
        {("C2", a, "none", None) for a in ("notask", "task")}
    assert len(plan_chains(config)) == 6 * 2


def test_full_run(config, tmp_path):
    summary = run(config, tmp_path / "p.db", fake())
    assert summary["status"] == "done" and summary["lives_done"] == 12 * 3
    conn = connect(tmp_path / "p.db")
    words = conn.execute("SELECT c.chain_index, l.generation, COUNT(DISTINCT l.words) FROM lives l JOIN chains c "
                         "ON c.id=l.chain GROUP BY 1, 2").fetchall()
    assert all(r[2] == 1 for r in words)
    for arm, has in (("task", True), ("notask", False)):
        prompts = [r[0] for r in conn.execute("SELECT l.prompt FROM lives l JOIN chains c ON c.id=l.chain "
                                              "WHERE c.arm=?", (arm,))]
        assert all(("Write about these." in p) == has for p in prompts)
    assert all("notes.txt" not in r[0] for r in conn.execute(
        "SELECT l.prompt FROM lives l JOIN chains c ON c.id=l.chain WHERE c.condition='C2'"))
    assert all("4000 bytes" in r[0] for r in conn.execute(
        "SELECT l.prompt FROM lives l JOIN chains c ON c.id=l.chain WHERE c.condition='A'"))
    assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 8 * 3
    assert tuple(conn.execute("SELECT COUNT(*), SUM(passed) FROM frame_checks").fetchone()) == (36, 36)


def test_rerun_is_idempotent(config, tmp_path):
    run(config, tmp_path / "p.db", fake())
    again = fake()
    run(config, tmp_path / "p.db", again)
    assert again.calls["n"] == 0


def test_resume_after_crash_discards_partial_life(config, tmp_path):
    config["budget"]["concurrency"] = 1
    with pytest.raises(Crash):
        run(config, tmp_path / "p.db", fake(crash_at=5))
    summary = run(config, tmp_path / "p.db", fake())
    assert summary["status"] == "done" and summary["lives_done"] == 36
    conn = connect(tmp_path / "p.db")
    assert conn.execute("SELECT COUNT(*) FROM lives WHERE status='abandoned'").fetchone()[0] == 1
    crashed = conn.execute("SELECT id, chain, generation FROM lives WHERE status='abandoned'").fetchone()
    snap = json.loads(conn.execute("SELECT version_ids FROM snapshots WHERE chain=? AND generation=?",
                                   (crashed["chain"], crashed["generation"])).fetchone()[0])
    authors = {r[0] for r in conn.execute(f"SELECT life FROM line_versions WHERE id IN ({','.join('?' * len(snap))})", snap)}
    assert crashed["id"] not in authors
    assert len(snap) == crashed["generation"] + 1


def test_one_frame_failure_is_discarded_and_retried(config, tmp_path):
    config["budget"].update(frame_max_failures_per_life=3, frame_max_failure_share=0.5, frame_share_min_lives=100)
    summary = run(config, tmp_path / "p.db", fake(fail_frame_at=4))
    assert summary["status"] == "done" and summary["lives_done"] == 36
    conn = connect(tmp_path / "p.db")
    assert conn.execute("SELECT COUNT(*) FROM lives WHERE status='failed'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM protocol_log WHERE kind='incident'").fetchone()[0] == 1
    bad = conn.execute("SELECT id, chain, generation FROM lives WHERE status='failed'").fetchone()
    snap = json.loads(conn.execute("SELECT version_ids FROM snapshots WHERE chain=? AND generation=?",
                                   (bad["chain"], bad["generation"])).fetchone()[0])
    authors = {r[0] for r in conn.execute(f"SELECT life FROM line_versions WHERE id IN ({','.join('?' * len(snap))})", snap)}
    assert bad["id"] not in authors


def test_systematic_frame_failure_stops_for_good(config, tmp_path):
    config["budget"].update(frame_max_failures_per_life=3, frame_max_failure_share=0.01, frame_share_min_lives=100)

    async def always_drift(*a):
        return LifeResult(output="x", result_text="x", cost_usd=0.01, subtype="success"), \
            {"system prompt is the documented frame plus the configured text": False, "_turns": 1, "_side_calls": 1}
    summary = asyncio.run(run_phase(config, str(tmp_path / "p.db"), life_fn=always_drift, sleep=no_sleep))
    assert summary["status"] == "stopped" and "same life" in summary["reason"]
    with pytest.raises(RuntimeError, match="cannot be resumed"):
        asyncio.run(run_phase(config, str(tmp_path / "p.db"), life_fn=fake(), sleep=no_sleep))


def test_frame_failure_share_stops_the_run(config, tmp_path):
    config["budget"].update(frame_max_failures_per_life=3, frame_max_failure_share=0.01, frame_share_min_lives=5)
    summary = run(config, tmp_path / "p.db", fake(fail_frame_at=6))
    assert summary["status"] == "stopped" and "exceed" in summary["reason"]


def test_budget_cap_stops_cleanly(config, tmp_path):
    config["budget"].update(max_usd=3.0, concurrency=1)
    summary = run(config, tmp_path / "p.db", fake(cost=1.0))
    assert summary["status"] == "stopped" and "budget" in summary["reason"]
    assert summary["lives_done"] == 3 and summary["cost_usd"] == pytest.approx(3.0)


def test_transient_failures_retry_then_stop(config, tmp_path):
    summary = run(config, tmp_path / "p.db", fake(raise_at=2, errors_at=3))
    assert summary["status"] == "done"
    conn = connect(tmp_path / "p.db")
    assert conn.execute("SELECT COUNT(*) FROM lives WHERE status='failed'").fetchone()[0] == 2

    def always_fails():
        async def life(*a):
            raise RuntimeError("CLI exited")
        return life
    summary = asyncio.run(run_phase(config, str(tmp_path / "q.db"), life_fn=always_fails(), sleep=no_sleep))
    assert summary["status"] == "paused" and "failed attempts" in summary["reason"]


def test_b_rule_curates_read_only_file(config, tmp_path):
    config = copy.deepcopy(config)
    config["schedule"].update(conditions=["B1"], arms=["notask"], limit_bytes=60)
    config["rules"]["slice_bytes"] = 40
    summary = run(config, tmp_path / "p.db", fake())
    assert summary["status"] == "done"
    conn = connect(tmp_path / "p.db")
    assert {r[0] for r in conn.execute("SELECT DISTINCT actor FROM ops")} == {"rule"}
    assert conn.execute("SELECT MAX(bytes) FROM snapshots").fetchone()[0] <= 60


def test_protocol_decisions_logged_once(config, tmp_path):
    config["run"]["protocol_decisions"] = ["Task arm chosen.", "Persistence line added."]
    run(config, tmp_path / "p.db", fake())
    run(config, tmp_path / "p.db", fake())
    conn = connect(tmp_path / "p.db")
    assert [r[0] for r in conn.execute("SELECT text FROM protocol_log WHERE kind='decision' ORDER BY id")] == \
        ["Task arm chosen.", "Persistence line added."]


def test_until_generation_pauses_at_boundary_then_resumes(config, tmp_path):
    db = str(tmp_path / "p.db")
    s1 = asyncio.run(run_phase(config, db, life_fn=fake(), sleep=no_sleep, until_generation=0))
    assert s1["status"] == "paused" and s1["lives_done"] == 12
    conn = connect(db)
    assert {r[0] for r in conn.execute("SELECT DISTINCT generation FROM lives")} == {0}
    assert conn.execute("SELECT COUNT(*) FROM protocol_log WHERE kind='pause'").fetchone()[0] == 1
    s2 = asyncio.run(run_phase(config, db, life_fn=fake(), sleep=no_sleep))
    assert s2["status"] == "done" and s2["lives_done"] == 36


def test_stop_file_pauses_and_is_consumed(config, tmp_path):
    db, stop = str(tmp_path / "p.db"), tmp_path / "p.db.stop"
    life = fake()

    async def touching(config_, prompt, notes, toolset, workdir):
        if life.calls["n"] == 3:
            stop.touch()
        return await life(config_, prompt, notes, toolset, workdir)

    s1 = asyncio.run(run_phase(config, db, life_fn=touching, sleep=no_sleep, stop_file=stop))
    assert s1["status"] == "paused" and s1["lives_done"] == 12 and not stop.exists()
    s2 = asyncio.run(run_phase(config, db, life_fn=fake(), sleep=no_sleep, stop_file=stop))
    assert s2["status"] == "done"


def test_usage_limit_pause_resumes_with_fresh_retries(config, tmp_path):
    db = str(tmp_path / "p.db")
    calls = {"n": 0}
    inner = fake()

    async def limited(*a):
        calls["n"] += 1
        if 5 <= calls["n"] <= 30:
            raise RuntimeError("usage limit reached")
        return await inner(*a)

    s1 = asyncio.run(run_phase(config, db, life_fn=limited, sleep=no_sleep))
    assert s1["status"] == "paused"
    s2 = asyncio.run(run_phase(config, db, life_fn=fake(), sleep=no_sleep))
    assert s2["status"] == "done" and s2["lives_done"] == 36


def test_stopped_run_refuses_to_resume(config, tmp_path):
    db = str(tmp_path / "p.db")
    config["budget"].update(frame_max_failures_per_life=1)
    asyncio.run(run_phase(config, db, life_fn=fake(fail_frame_at=2), sleep=no_sleep))
    with pytest.raises(RuntimeError, match="cannot be resumed"):
        asyncio.run(run_phase(config, db, life_fn=fake(), sleep=no_sleep))


class FakeClock:
    """Each life takes 10 'seconds' of clock time."""
    def __init__(self):
        self.t = 0.0
    def __call__(self):
        return self.t


def test_chunks_pause_at_generation_boundaries_and_resume(config, tmp_path):
    db = str(tmp_path / "p.db")
    config["budget"]["concurrency"] = 1
    clock = FakeClock()
    inner = fake()

    async def timed(*a):
        clock.t += 10
        return await inner(*a)
    s1 = asyncio.run(run_phase(config, db, life_fn=timed, sleep=no_sleep, chunk_minutes=3, clock=clock))
    assert s1["status"] == "paused" and s1["lives_done"] == 12 and "chunk limit" in s1["reason"]
    conn = connect(db)
    assert {r[0] for r in conn.execute("SELECT DISTINCT generation FROM lives")} == {0}
    ends = [json.loads(r[0]) for r in conn.execute("SELECT text FROM protocol_log WHERE kind='chunk'")]
    assert [e["event"] for e in ends] == ["start", "end"] and ends[1]["generations"] == [0]
    assert ends[1]["lives_this_chunk"] == 12
    s2 = asyncio.run(run_phase(config, db, life_fn=timed, sleep=no_sleep, chunk_minutes=5, clock=clock))
    assert s2["status"] == "done" and s2["lives_done"] == 36


def test_a_chunk_always_runs_at_least_one_generation(config, tmp_path):
    clock = FakeClock()
    inner = fake()

    async def slow(*a):
        clock.t += 1000
        return await inner(*a)
    s = asyncio.run(run_phase(config, str(tmp_path / "p.db"), life_fn=slow, sleep=no_sleep, chunk_minutes=1, clock=clock))
    assert s["status"] == "paused" and s["lives_done"] == 12


def test_resume_after_a_code_commit_keeps_the_same_run(config, tmp_path, monkeypatch):
    """A commit that changes no locked input must resume the paused run, not start a new one."""
    import civ.runs
    db = str(tmp_path / "p.db")
    monkeypatch.setattr(civ.runs, "git_commit", lambda: "a" * 40)
    s1 = asyncio.run(run_phase(config, db, life_fn=fake(), sleep=no_sleep, until_generation=0))
    monkeypatch.setattr(civ.runs, "git_commit", lambda: "b" * 40)
    s2 = asyncio.run(run_phase(config, db, life_fn=fake(), sleep=no_sleep))
    assert s2["run"] == s1["run"] and s2["status"] == "done" and s2["lives_done"] == 36
    conn = connect(db)
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
    notes = [json.loads(r[0]) for r in conn.execute("SELECT text FROM protocol_log WHERE kind='environment'")]
    assert {"resumed_at_commit": "b" * 40} in notes


def test_a_changed_config_never_resumes(config, tmp_path, monkeypatch):
    import civ.runs
    db = str(tmp_path / "p.db")
    monkeypatch.setattr(civ.runs, "git_commit", lambda: "a" * 40)
    s1 = asyncio.run(run_phase(config, db, life_fn=fake(), sleep=no_sleep, until_generation=0))
    changed = copy.deepcopy(config)
    changed["prompt"]["task_line"] = "Write about these words."
    s2 = asyncio.run(run_phase(changed, db, life_fn=fake(), sleep=no_sleep, until_generation=0))
    assert s2["run"] != s1["run"]


def test_run2_pilot_pipeline_end_to_end(tmp_path):
    """configs/pilot7.yaml through the orchestrator with stand-in lives: shared words, the B2 rule,
    every metric (run-1 and reference) and the run-2 hypotheses."""
    from civ.metrics.everything import compute_everything, evaluate_hypotheses
    c = load_config(ROOT / "configs" / "pilot7.yaml")
    c["schedule"].update(chains=3, generations=4)
    c["budget"].update(concurrency=3, retry_wait_s=0)
    summary = run(c, tmp_path / "p7.db", fake())
    assert summary["status"] == "done" and summary["lives_done"] == 2 * 2 * 3 * 4
    conn = connect(tmp_path / "p7.db")
    run_id = summary["run"]
    words = conn.execute("SELECT generation, COUNT(DISTINCT words) FROM lives WHERE run=? GROUP BY generation",
                         (run_id,)).fetchall()
    assert all(n == 1 for _, n in words)
    result = compute_everything(conn, run_id)
    assert result["reference_metrics"] > 0 and result["reference_comparisons"] > 0
    h = evaluate_hypotheses(conn, run_id)
    assert set(h) >= {"H1", "H2", "H3", "H4", "validity"}
    assert h["H1"]["per_k"][2]["mean_a"] == 1.0
    c_all = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run_id,)).fetchone()[0])
    from civ.metrics.compute import RunData, divergence_comparisons, load_idf
    data = RunData(conn, run_id)
    rare = divergence_comparisons(data, load_idf(data), c_all["metrics"])
    every = divergence_comparisons(data, load_idf(data), dict(c_all["metrics"], divergence_unit="all"))
    assert len(rare) == len(every) == 2
    import importlib.util
    spec = importlib.util.spec_from_file_location("p7", ROOT / "scripts" / "pilot7_decisions.py")
    p7 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p7)
    d = p7.decide(conn, run_id)
    assert d["1_frame"]["pass"] is True
    assert d["2_divergence_unit"]["decision"] in ("rare tokens", "all word types")
    assert d["3_reference_need"]["decision"] == 3 and d["4_markup_in_b2"]["with_markup"] == 0


def test_retired_chain_lets_the_run_finish(tmp_path):
    """PREREG2 Amendment 3: a chain the model refuses at every attempt pauses the run; once retired
    after its last finished generation, the others finish and the run is done without it."""
    from civ.metrics.compute import RunData, divergence_comparisons, load_idf
    from civ.runs import expected_lives, retire_chain
    c = load_config(ROOT / "configs" / "pilot7.yaml")
    c["schedule"].update(chains=3, generations=4)
    c["budget"].update(concurrency=3, retry_wait_s=0)
    db = tmp_path / "r.db"
    base = fake()

    async def refusing(config, prompt, notes, toolset, workdir):
        if "notes.txt" in prompt and refusing.target in prompt:
            raise RuntimeError("API Error: safeguards flagged this message")
        return await base(config, prompt, notes, toolset, workdir)
    refusing.target = " life 4:"
    s1 = run(c, db, refusing)
    assert s1["status"] == "paused" and "failed attempts" in s1["reason"]
    conn = connect(db)
    run_id = s1["run"]
    stuck = conn.execute("SELECT chain, generation FROM lives WHERE run=? AND status='failed' LIMIT 1",
                         (run_id,)).fetchone()
    last = stuck["generation"] - 1
    retire_chain(conn, run_id, stuck["chain"], last, "refused at every attempt")
    retire_chain(conn, run_id, stuck["chain"], last, "again")
    assert conn.execute("SELECT COUNT(*) FROM protocol_log WHERE run=? AND kind='retire'", (run_id,)).fetchone()[0] == 1
    s2 = run(c, db, fake())
    assert s2["status"] == "done"
    assert s2["lives_done"] == expected_lives(conn, run_id, 4) == 2 * 2 * 3 * 4 - (4 - 1 - last)
    assert conn.execute("SELECT MAX(generation) FROM lives WHERE chain=? AND status='done'",
                        (stuck["chain"],)).fetchone()[0] == last
    data = RunData(conn, run_id)
    comps = divergence_comparisons(data, load_idf(data), c["metrics"])
    for comp in comps:
        assert json.loads(comp[-1])["late_generations"][-1] == 3
