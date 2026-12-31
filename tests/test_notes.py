import json

import pytest

from civ.notes import NotesFile, line_bytes
from civ.prompts import life_prompt


def make(conn, config, life, limit=120):
    notes = NotesFile(conn, 1, limit, config)
    notes.begin_life(life)
    return notes


def ins(notes, after, text):
    return notes.apply("insert", {"after": after, "text": text})


def test_render_empty_and_lines(conn, config, life):
    notes = make(conn, config, life)
    assert notes.render() == "notes.txt\n(empty, limit 120 bytes)"
    ins(notes, 0, "first")
    ins(notes, 1, "second")
    assert notes.render() == "notes.txt\n1. first\n2. second\n(13 of 120 bytes used)"


def test_unlimited_render(conn, config, life):
    notes = make(conn, config, life, limit=None)
    assert notes.render() == "notes.txt\n(empty)"
    ins(notes, 0, "x")
    assert notes.render().endswith("(2 bytes used)")
    assert notes.render_result("Done.").endswith("No byte limit.")


def test_prompt_arms(config):
    assert life_prompt(config, ["river", "copper", "waiting", "salt"], "notes.txt\n(empty, limit 1200 bytes)") == \
        "river  copper  waiting  salt\n\nnotes.txt\n(empty, limit 1200 bytes)"
    config["prompt"]["arm"] = "task"
    assert life_prompt(config, ["a", "b", "c", "d"], "F").split("\n\n") == ["a  b  c  d", "Write about these.", "F"]
    assert life_prompt(config, ["a", "b", "c", "d"], None) == "a  b  c  d\n\nWrite about these."


def test_insert_positions_and_top(conn, config, life):
    notes = make(conn, config, life)
    ins(notes, 0, "b")
    ins(notes, 0, "a")
    ins(notes, 2, "c")
    assert notes.texts() == ["a", "b", "c"]


def test_limit_rejected_plainly(conn, config, life):
    notes = make(conn, config, life)
    assert ins(notes, 0, "x" * 119).accepted
    res = ins(notes, 1, "y")
    assert not res.accepted
    assert "over the 120 byte limit" in res.text
    assert notes.texts() == ["x" * 119]
    assert "0 bytes remaining." in res.text


def test_limit_counts_utf8_bytes(conn, config, life):
    notes = make(conn, config, life, limit=10)
    assert not ins(notes, 0, "ééééé").accepted
    assert line_bytes("éééé") == 9


def test_edit_keeps_identity_and_records_parent(conn, config, life):
    notes = make(conn, config, life)
    ins(notes, 0, "old")
    line, vid = notes.lines[0].line, notes.lines[0].id
    assert notes.apply("edit", {"position": 1, "text": "new"}).accepted
    assert notes.lines[0].line == line and notes.lines[0].id != vid
    parents = conn.execute("SELECT parent_version_ids FROM line_versions WHERE id=?",
                           (notes.lines[0].id,)).fetchone()[0]
    assert json.loads(parents) == [vid]


def test_merge_births_new_line_with_parents(conn, config, life):
    notes = make(conn, config, life)
    for i, t in enumerate(["a", "b", "c", "d"]):
        ins(notes, i, t)
    ids = [v.id for v in notes.lines]
    assert notes.apply("merge", {"positions": [4, 2], "text": "bd"}).accepted
    assert notes.texts() == ["a", "bd", "c"]
    parents = json.loads(conn.execute("SELECT parent_version_ids FROM line_versions WHERE id=?",
                                      (notes.lines[1].id,)).fetchone()[0])
    assert parents == [ids[1], ids[3]]
    assert not notes.apply("merge", {"positions": [1, 1], "text": "z"}).accepted


def test_move(conn, config, life):
    notes = make(conn, config, life)
    for i, t in enumerate(["a", "b", "c"]):
        ins(notes, i, t)
    assert notes.apply("move", {"position": 1, "after": 3}).accepted
    assert notes.texts() == ["b", "c", "a"]
    assert notes.apply("move", {"position": 3, "after": 0}).accepted
    assert notes.texts() == ["a", "b", "c"]
    assert not notes.apply("move", {"position": 2, "after": 2}).accepted


@pytest.mark.parametrize("tool,args", [
    ("delete", {"position": 5}),
    ("delete", {"position": 0}),
    ("edit", {"position": "x", "text": "a"}),
    ("insert", {"after": 9, "text": "a"}),
    ("insert", {"after": 0, "text": "two\nlines"}),
    ("insert", {"after": 0, "text": 5}),
    ("merge", {"positions": "1,2", "text": "a"}),
    ("explode", {}),
    ("delete", {"position": True}),
])
def test_invalid_inputs_never_crash(conn, config, life, tool, args):
    notes = make(conn, config, life)
    ins(notes, 0, "a")
    res = notes.apply(tool, args)
    assert not res.accepted
    assert res.text.startswith(("Error", "Rejected"))
    assert "notes.txt" in res.text
    assert notes.texts() == ["a"]


def test_every_op_logged_in_order(conn, config, life):
    notes = make(conn, config, life)
    ins(notes, 0, "a")
    notes.apply("delete", {"position": 3})
    notes.apply("edit", {"position": 1, "text": "b"})
    rows = conn.execute("SELECT seq, tool, accepted, text_before, text_after FROM ops ORDER BY seq").fetchall()
    assert [(r["seq"], r["tool"], r["accepted"]) for r in rows] == [(1, "insert", 1), (2, "delete", 0), (3, "edit", 1)]
    assert json.loads(rows[2]["text_before"]) == ["a"] and json.loads(rows[2]["text_after"]) == ["b"]


def test_logs_are_append_only(conn, config, life):
    notes = make(conn, config, life)
    ins(notes, 0, "a")
    with pytest.raises(Exception, match="append-only"):
        conn.execute("UPDATE ops SET result='x'")
    with pytest.raises(Exception, match="append-only"):
        conn.execute("DELETE FROM line_versions")


def test_snapshot_and_restore(conn, config, life):
    notes = make(conn, config, life)
    ins(notes, 0, "a")
    notes.snapshot(0, life)
    ins(notes, 1, "b")
    notes.restore(0)
    assert notes.texts() == ["a"]
    assert NotesFile(conn, 1, 120, config).texts() == ["a"]
