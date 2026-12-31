from civ.metrics.idf import Idf
from civ.notes import NotesFile
from civ.rules import apply_rule, frequency_scores
from civ.text import output_slice, slice_to_lines


def test_slice_cuts_to_sentence_boundary():
    out = "One two three. Four five six. Seven eight nine."
    assert output_slice(out, 20) == "One two three."
    assert output_slice(out, 1000) == out
    assert output_slice("no sentence end here at all", 12) == "no sentence"
    assert slice_to_lines("a  b\n\n c ") == ["a b", "c"]


def test_slice_respects_utf8():
    assert output_slice("ééé. b", 5) == "éé"


def notes_with(conn, config, life, texts, limit=40):
    notes = NotesFile(conn, 1, limit, config)
    notes.begin_life(life)
    for t in texts:
        notes.apply("insert", {"after": len(notes.lines), "text": t}, actor="rule", enforce_limit=False)
    return notes


def test_b1_cuts_oldest(conn, config, life):
    config["rules"]["slice_bytes"] = 100
    notes = notes_with(conn, config, life, ["old one", "old two"], limit=30)
    apply_rule("B1", notes, "Fresh text here.", config, 1, 0, None)
    assert notes.texts() == ["old two", "Fresh text here."]
    assert notes.bytes <= 30


def test_b2_is_seeded(conn, config, life):
    config["rules"]["slice_bytes"] = 100
    notes = notes_with(conn, config, life, ["aaaa", "bbbb", "cccc", "dddd"], limit=20)
    apply_rule("B2", notes, "New line.", config, 42, 3, None)
    first = notes.texts()
    notes2 = NotesFile(conn, 1, 20, config)
    notes2.restore(None)
    notes2.begin_life(life)
    for t in ["aaaa", "bbbb", "cccc", "dddd"]:
        notes2.apply("insert", {"after": len(notes2.lines), "text": t}, actor="rule", enforce_limit=False)
    apply_rule("B2", notes2, "New line.", config, 42, 3, None)
    assert notes2.texts() == first and notes2.bytes <= 20


def test_b3_keeps_recurring_rare_words(conn, config, life):
    idf = Idf.build(["the of and"] * 50)
    config["rules"]["slice_bytes"] = 100
    notes = notes_with(conn, config, life, ["the zorvane", "the plain", "of zorvane"], limit=36)
    apply_rule("B3", notes, "And zorvane.", config, 1, 0, idf)
    assert "the plain" not in notes.texts()
    assert frequency_scores(["x zor", "zor y", "q"], idf, 0.02) == [0.5, 0.5, 0.0]


def test_rule_ops_logged_as_rule(conn, config, life):
    config["rules"]["slice_bytes"] = 100
    notes = notes_with(conn, config, life, ["aaaaaaaaaa"], limit=15)
    apply_rule("B1", notes, "Bbbbbbbbbb.", config, 1, 0, None)
    actors = {r[0] for r in conn.execute("SELECT actor FROM ops")}
    assert actors == {"rule"}
