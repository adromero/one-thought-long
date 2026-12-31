"""Instrument test for the run-2 reference measures: plant known strategies through the real notes
file and B2 rule, and check that coverage, null, strategy, founder, the permutation comparison,
memory agreement and the H4 count recover them."""
import json

import pytest

from civ.config import ROOT, WordList, load_config, word_index
from civ.db import connect
from civ.metrics.hypotheses2 import evaluate
from civ.metrics.reference import compute_reference
from civ.notes import NotesFile
from civ.rules import apply_rule
from civ.runs import create_run, ensure_chain, finish_life, start_life

GENS, CHAINS = 12, 4


def story(words, g, chain):
    parts = []
    for i, w in enumerate(words):
        parts += [f"tok{chain}x{g}y{i}{j}" for j in range(6)] + [w]
    return " ".join(parts) + "."


@pytest.fixture(scope="module")
def planted(tmp_path_factory):
    config = load_config(ROOT / "configs" / "toy.yaml")
    config["run"]["id_prefix"] = "planted"
    config["schedule"].update(conditions=["A", "B2"], chains=CHAINS, generations=GENS, k_values=[2, 8],
                              contribution_bytes=300)
    config["rules"]["slice_bytes"] = 300
    config["words"]["shared_across_chains"] = True
    config["metrics"].update(reference=True, reference_need=3, catalogue_coverage=0.9,
                             permutation_max_exact=20000, memory_null_samples=50)
    config["hypotheses"] = {"h3_tolerance": 0.05, "h4_min_agree": 4, "frame_awareness_max": 0.1}
    db = tmp_path_factory.mktemp("planted") / "p.db"
    conn = connect(db)
    words = WordList(config["words"]["path"])
    run = create_run(conn, config, words, "planted-1")
    for cond in ("A", "B2"):
        for k in (2, 8):
            for ci in range(CHAINS):
                ch = ensure_chain(conn, run, cond, "task", "full" if cond == "A" else "none", k, ci, config)
                notes = NotesFile(conn, ch["id"], ch["size_limit"], config)
                for g in range(GENS):
                    w = words.draw(run, word_index(config, ci), g, 4)
                    out = story(w, g, ci)
                    life = start_life(conn, run, ch["id"], g, w, "prompt", "system")
                    finish_life(conn, life, out)
                    notes.begin_life(life)
                    if cond == "B2":
                        apply_rule("B2", notes, out, config, ch["seed"], g, None)
                    elif ci < 2:
                        notes.apply("insert", {"after": len(notes.lines), "text": f"{g}: {' '.join(w)}"})
                    else:
                        notes.apply("insert", {"after": len(notes.lines), "text": out})
                    notes.snapshot(g, life)
    compute_reference(conn, run)
    return conn, run, config


def metric(conn, run, cond, k, ci, name, g=GENS - 1):
    return conn.execute("SELECT m.value FROM metrics m JOIN chains c ON c.id=m.chain WHERE m.run=? AND "
                        "c.condition=? AND c.k=? AND c.chain_index=? AND m.name=? AND m.generation=?",
                        (run, cond, k, ci, name, g)).fetchone()[0]


def test_shared_words_are_identical_across_chains(planted):
    conn, run, _ = planted
    rows = conn.execute("SELECT DISTINCT l.words FROM lives l JOIN chains c ON c.id=l.chain WHERE l.run=? "
                        "AND l.generation=3", (run,)).fetchall()
    assert len(rows) == 1


def test_coverage_separates_planted_strategies(planted):
    conn, run, _ = planted
    for k in (2, 8):
        assert metric(conn, run, "A", k, 0, "ref_coverage") == 1.0
        assert metric(conn, run, "A", k, 0, "catalogue") == 1.0
        assert metric(conn, run, "A", k, 2, "catalogue") == 0.0
        assert metric(conn, run, "A", k, 0, "ref_null") == 0.0
    assert metric(conn, run, "A", 2, 2, "ref_coverage") == pytest.approx(2 / GENS)
    assert metric(conn, run, "A", 8, 2, "ref_coverage") < 0.9


def test_founder_flag(planted):
    conn, run, _ = planted
    assert metric(conn, run, "A", 2, 0, "founder_short", g=0) == 1.0
    assert metric(conn, run, "A", 2, 2, "founder_short", g=0) == 0.0


def test_coverage_comparison_and_memory_agreement(planted):
    conn, run, _ = planted
    for k in (2, 8):
        obs, detail = conn.execute("SELECT observed, detail FROM comparisons WHERE run=? AND "
                                   "name='coverage_permutation' AND k=?", (run, k)).fetchone()
        d = json.loads(detail)
        assert obs == pytest.approx(d["mean_a"] - d["mean_b"]) and obs > 0
    a2 = conn.execute("SELECT observed FROM comparisons WHERE run=? AND name='memory_agreement' AND a='A' "
                      "AND k=2", (run,)).fetchone()[0]
    assert a2 > 0.05


def test_h4_counts_founder_agreement(planted):
    conn, run, _ = planted
    h = evaluate(conn, run)
    assert h["H4"]["chains"] == CHAINS and h["H4"]["agree"] == CHAINS and h["H4"]["verdict"] == "supported"
    assert h["H1"]["per_k"][2]["a_minus_b2"] > 0


def test_interim_reading_at_an_earlier_generation(planted):
    conn, run, _ = planted
    h = evaluate(conn, run, generation=5)
    assert h["interim"] is True and h["generation"] == 5
    assert h["H1"]["per_k"][8]["a_minus_b2"] is not None and len(h["H1"]["per_k"][8]["band"]) == 2
    assert h["H4"]["chains"] == CHAINS
    final = evaluate(conn, run)
    assert final["interim"] is False and final["H4"]["agree"] == CHAINS
