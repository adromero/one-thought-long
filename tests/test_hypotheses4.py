"""Run 4 analysis rules (PREREG4.md), on synthetic values."""
import random

from civ.metrics import hypotheses4 as h


def test_windowed_coverage_sees_sections():
    lines = [{"harbour"}, {"lantern", "harbours"}, {"other"}, {"patience"}]
    words = ["harbour", "lantern", "patience", "thread"]
    assert not h.windowed(lines, words, 1)
    assert not h.windowed(lines, words, 2)
    assert h.windowed(lines, words, 4)
    assert h.windowed(lines, words, None)
    assert not h.windowed([], words, 10)


def test_d1_verdicts():
    band = {"observed": 0.5, "band": [-0.1, 0.1]}
    assert h._verdict_d1(0.7, 0.8, 0.2, band)["verdict"] == "model"
    assert h._verdict_d1(0.4, 0.8, 0.2, band)["verdict"] == "intermediate"
    inside = {"observed": 0.05, "band": [-0.1, 0.1]}
    assert h._verdict_d1(0.25, 0.8, 0.2, inside)["verdict"] == "instructions"
    lower_is_claude = {"observed": -0.5, "band": [-0.1, 0.1]}
    assert h._verdict_d1(0.2, 0.1, 0.8, lower_is_claude)["verdict"] == "model"


def test_permutation_sides():
    rng = random.Random(1)
    assert h._perm([0.9] * 10, [0.1] * 10, 500, rng)["side"] == "higher"
    assert h._perm([0.5, 0.4, 0.6] * 3, [0.4, 0.6, 0.5] * 3, 500, rng)["side"] == "no difference"


def test_growth_is_mean_over_own_group():
    pg = {}
    for x, y, v in [("a", "b", 0.2), ("a", "c", 0.4), ("b", "c", 0.0)]:
        pg[(x, y)] = pg[(y, x)] = v
    g = h.growth_of(pg, ["a", "b", "c"])
    assert abs(g["a"] - 0.3) < 1e-12 and abs(g["b"] - 0.1) < 1e-12 and abs(g["c"] - 0.2) < 1e-12


def test_4b_labels_map_the_run4_rule():
    from civ.metrics import hypotheses4b as hb
    up = {"observed": 0.4, "band": [-0.1, 0.1]}
    assert hb.LABELS[h._verdict_d1(0.7, 0.77, 0.34, up)["verdict"]] == "the passages"
    assert hb.LABELS[h._verdict_d1(0.45, 0.77, 0.34, up)["verdict"]] == "partly"
    flat = {"observed": 0.02, "band": [-0.1, 0.1]}
    assert hb.LABELS[h._verdict_d1(0.36, 0.77, 0.34, flat)["verdict"]] == "not the passages"


def test_4de_verdicts():
    from civ.metrics import hypotheses4de as hd
    below = {"observed": -0.4, "band": [-0.2, 0.2]}
    assert hd.verdict(0.36, 0.77, 0.34, below)["verdict"] == "carries it"
    assert hd.verdict(0.60, 0.77, 0.34, below)["verdict"] == "partly"
    inside = {"observed": -0.1, "band": [-0.2, 0.2]}
    assert hd.verdict(0.67, 0.77, 0.34, inside)["verdict"] == "does not"
