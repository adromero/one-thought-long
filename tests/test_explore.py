import sqlite3

from civ.metrics.explore import Explorer, has_word, referenced, title_of, tokens


def test_word_matching_allows_simple_inflections():
    t = tokens("She soared over the hushed dirt, olds")
    assert has_word(t, "soar") and has_word(t, "hush") and has_word(t, "dirt")
    assert not has_word(t, "mule")
    assert referenced([t], ["old", "hush", "dirt", "soar"], need=3)
    assert not referenced([tokens("dirt road")], ["old", "hush", "dirt", "soar"], need=3)


def test_title_is_the_short_first_line_without_article():
    assert title_of("**The Last Appointment**\n\nThe doctor...") == "last appointment"
    assert title_of("") is None
    assert title_of("A very long first line that is clearly a paragraph and not a title at all.") is None


def test_coverage_density_and_edit_fidelity():
    c = sqlite3.connect(":memory:")
    c.executescript("""
        CREATE TABLE chains(id, run, condition, k, chain_index);
        CREATE TABLE lives(id, run, chain, generation, words, output, status);
        CREATE TABLE lines(id, chain, born_life);
        CREATE TABLE line_versions(id, line, life, text, parent_version_ids, created_seq);
        CREATE TABLE snapshots(chain, generation, life, version_ids, bytes);
        INSERT INTO chains VALUES(1, 'r', 'A', 2, 0), (2, 'r', 'A', 2, 1);
        INSERT INTO lives VALUES
          (10, 'r', 1, 0, '["old","hush","dirt","soar"]', 'Skylark Meadows\n\ntext', 'done'),
          (11, 'r', 1, 1, '["mule","stack","wood","grasp"]', 'What the Mule Carried\n\ntext', 'done'),
          (20, 'r', 2, 0, '["cork","heavy","appetite","swamp"]', 'x', 'done'),
          (21, 'r', 2, 1, '["zinc","trumpet","vineyard","happy"]', 'y', 'done');
        INSERT INTO lines VALUES(1, 1, 11), (2, 1, 11);
        INSERT INTO line_versions VALUES
          (1, 1, 11, 'the mule carried a stack of wood up the hill', '[]', 1),
          (2, 1, 11, 'the mule carried a stack of wood', '[1]', 2),
          (3, 2, 11, 'Skylark Meadows: a lark nest halts the site', '[]', 3);
        INSERT INTO snapshots VALUES(1, 1, 11, '[2, 3]', 75);
    """)
    ex = Explorer(c, "r")
    assert ex.coverage(1, 1) == 1.0
    assert ex.coverage(1, 1, null_chain=2) == 0.0
    assert ex.density(1, 1) > 0
    assert ex.edit_fidelity(1, 1) == 1.0
