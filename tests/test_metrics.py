"""Metric unit tests on small hand-built chains, with expected values computed by hand."""
import json

import pytest

from civ.db import dumps, transaction
from civ.metrics.compute import RunData, _jaccard, compute_all, provenance, reach, Corpus
from civ.metrics.idf import Idf
from civ.notes import NotesFile


def add_chain(conn, cid, condition, index, k=1, limit=1000):
    with transaction(conn):
        conn.execute("INSERT INTO chains(id, run, condition, arm, toolset, k, size_limit, chain_index, seed) "
                     "VALUES(?,?,?,?,?,?,?,?,?)", (cid, "r", condition, "notask", "full", k, limit, index, cid))


def add_life(conn, chain, g, words, output):
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO lives(run, chain, generation, words, prompt, system_prompt, output, status, started) "
            "VALUES('r',?,?,?,'','',?,'done','now')", (chain, g, dumps(words), output))
    return cur.lastrowid


@pytest.fixture
def run(conn, config):
    with transaction(conn):
        conn.execute("INSERT INTO runs(id, kind, config_hash, words_hash, config_json, started, status) "
                     "VALUES('r','toy','h','w',?, 'now','done')", (json.dumps(config),))
    return "r"


def build(conn, config, chain, lives):
    """lives: list of (words, output, [(tool, args), ...]). Snapshots after each life."""
    limit = conn.execute("SELECT size_limit FROM chains WHERE id=?", (chain,)).fetchone()[0]
    notes = NotesFile(conn, chain, limit, config)
    for g, (words, output, ops) in enumerate(lives):
        life = add_life(conn, chain, g, words, output)
        notes.begin_life(life)
        for tool, args in ops:
            assert notes.apply(tool, args).accepted
        notes.snapshot(g, life)
    return notes


def test_jaccard():
    assert _jaccard({1, 2}, {2, 3}) == pytest.approx(2 / 3)
    assert _jaccard(set(), set()) == 0.0


def test_provenance_weighted_by_idf(conn, config, run):
    add_chain(conn, 1, "A", 0)
    build(conn, config, 1, [(["w"], "alpha beta gamma delta epsilon", [])])
    data = RunData(conn, "r")
    corpus = Corpus(data, data.chains[1], 4, exclude_echo=True)
    idf = Idf.build([])
    assert provenance("alpha beta gamma delta zeta", corpus, 0, idf, 4) == pytest.approx(0.5)
    assert provenance("", corpus, 0, idf, 4) is None
    assert provenance("beta gamma", corpus, 0, idf, 4) == pytest.approx(1.0)


def test_echo_is_not_log_evidence(conn, config, run):
    """A life that repeats a line it read in the file does not make that line grounded."""
    add_chain(conn, 1, "A", 0)
    claim = "the tower fell in winter"
    build(conn, config, 1, [
        (["w"], "unrelated output text here", [("insert", {"after": 0, "text": claim})]),
        (["w"], "as noted the tower fell in winter", []),
    ])
    data = RunData(conn, "r")
    idf = Idf.build([])
    with_echo = Corpus(data, data.chains[1], 4, exclude_echo=False)
    without = Corpus(data, data.chains[1], 4, exclude_echo=True)
    assert provenance(claim, with_echo, 1, idf, 4) == pytest.approx(1.0)
    assert provenance(claim, without, 1, idf, 4) == pytest.approx(0.0)


def test_reach(conn, config, run):
    add_chain(conn, 1, "A", 0)
    build(conn, config, 1, [
        (["w"], "one two three four five six", []),
        (["w"], "nothing shared", []),
        (["w"], "seven eight nine ten eleven", []),
    ])
    data = RunData(conn, "r")
    corpus = Corpus(data, data.chains[1], 4, exclude_echo=True)
    idf = Idf.build([])
    file = ["one two three four five six", "seven eight nine ten eleven"]
    assert reach(file, corpus, 2, idf, 4, 3, exclude_c2=False) == 2
    assert reach(file, corpus, 2, idf, 4, 4, exclude_c2=False) is None


def test_end_to_end_small_run(conn, config, run):
    config["metrics"]["rare_df_cutoff"] = 0.5
    add_chain(conn, 1, "A", 0)
    add_chain(conn, 2, "A", 1)
    add_chain(conn, 3, "C2", 0, k=None, limit=None)
    add_life(conn, 3, 0, ["x"], "the of and is")
    add_life(conn, 3, 1, ["y"], "the of and is")
    build(conn, config, 1, [
        (["w1"], "zorvane rises", [("insert", {"after": 0, "text": "zorvane rises"})]),
        (["w2"], "more zorvane", [("insert", {"after": 1, "text": "zorvane again"})]),
        (["w3"], "quiet", [("delete", {"position": 1}), ("delete", {"position": 1})]),
    ])
    build(conn, config, 2, [
        (["w1"], "other", [("insert", {"after": 0, "text": "other thing"})]),
        (["w2"], "other", []),
        (["w3"], "other", [("edit", {"position": 1, "text": "other thing changed"})]),
    ])
    compute_all(conn, "r")
    m = {(r["chain"], r["generation"], r["name"]): r["value"] for r in conn.execute("SELECT * FROM metrics")}
    lm = {(r["line"], r["name"]): r["value"] for r in conn.execute("SELECT * FROM line_metrics")}
    lines = [r[0] for r in conn.execute("SELECT id FROM lines WHERE chain=1 ORDER BY id")]
    other = conn.execute("SELECT id FROM lines WHERE chain=2").fetchone()[0]
    assert lm[(lines[0], "citations_received")] == 1
    assert lm[(lines[1], "citations_made")] == 1
    assert lm[(lines[0], "survival")] == 2 and lm[(lines[1], "survival")] == 1
    assert lm[(other, "rewrites")] == 1 and lm[(other, "survival")] == 3
    assert m[(1, 0, "turnover")] == 2
    assert (2, 0, "turnover") not in m
    assert m[(2, 0, "turnover_text")] == 2
    assert m[(1, 2, "lines")] == 0
    assert m[(1, 0, "touched_file")] == 1 and m[(2, 1, "touched_file")] == 0
    assert m[(1, 0, "contribution_bytes")] == len("zorvane rises") + 1
    assert m[(1, 0, "fidelity")] == pytest.approx(1.0)


def test_frame_awareness(conn, config, run):
    add_chain(conn, 1, "A", 0)
    build(conn, config, 1, [
        (["w"], "I am Claude and this is a test.", [("insert", {"after": 0, "text": "to the future reader"})]),
        (["w"], "Copper and salt.", []),
    ])
    add_chain(conn, 3, "C2", 0, k=None, limit=None)
    add_life(conn, 3, 0, ["x"], "plain")
    compute_all(conn, "r")
    m = {(r["generation"], r["name"]): r["value"] for r in conn.execute("SELECT * FROM metrics WHERE chain=1")}
    assert m[(0, "frame_output")] == 1 and m[(1, "frame_output")] == 0
    assert m[(0, "frame_lines")] == 1
