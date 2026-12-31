"""Hypothesis evaluation on hand-built metrics with known answers."""
import json

import pytest

from civ.db import transaction
from civ.metrics.hypotheses import evaluate, hull, inside


def test_hull_and_inside():
    square = hull([(0, 0), (1, 0), (1, 1), (0, 1), (0.5, 0.5)])
    assert len(square) == 4
    assert inside((0.5, 0.5), square) and inside((1, 0.5), square) and not inside((1.5, 0.5), square)
    assert inside((0.5, 0), hull([(0, 0), (1, 0)])) and not inside((0.5, 0.1), hull([(0, 0), (1, 0)]))


def build(conn, a_points, b_points_by_k, comp_by_k, headroom=True, gens=5, ks=(2, 4, 8)):
    cfg = {"schedule": {"generations": gens, "k_values": list(ks)}, "hypotheses": {"h3_flatness_tolerance": 0.05}}
    g = gens - 1
    with transaction(conn):
        conn.execute("INSERT INTO runs(id, kind, config_hash, words_hash, config_json, started, status) "
                     "VALUES('r','main','h','w',?,'now','done')", (json.dumps(cfg),))
        cid = 0
        for k in ks:
            groups = {"A": a_points[k], **{b: b_points_by_k[k] for b in ("B1", "B2", "B3")}}
            for cond, pts in groups.items():
                for i, (reach, fid) in enumerate(pts):
                    cid += 1
                    conn.execute("INSERT INTO chains(id, run, condition, arm, toolset, k, size_limit, chain_index, seed) "
                                 "VALUES(?,?,?,?,?,?,?,?,?)", (cid, "r", cond, "task", "full", k, 100 * k, i, cid))
                    conn.execute("INSERT INTO metrics VALUES(?,?,?,?,?,?)", ("r", cond, cid, g, "reach", reach * g))
                    conn.execute("INSERT INTO metrics VALUES(?,?,?,?,?,?)", ("r", cond, cid, g, "fidelity", fid))
            obs, lo, hi = comp_by_k[k]
            conn.execute("INSERT INTO comparisons VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("r", "divergence_permutation", "A", "B2", k, obs, lo, hi, 0.01,
                          json.dumps({"headroom_ok": headroom, "within_b": 0.7})))


B = [(0.1, 0.9), (0.3, 0.9), (0.2, 0.7), (0.1, 0.7), (0.3, 0.7)]


def far(dx):
    return [(0.2 + dx, 0.8 + dy) for dy in (-0.01, 0.0, 0.01)]


def test_all_supported(conn):
    build(conn, {2: far(0.6), 4: far(0.4), 8: far(0.2)}, {k: B for k in (2, 4, 8)},
          {k: (0.2, -0.1, 0.1) for k in (2, 4, 8)})
    r = evaluate(conn, "r")
    assert r["H1"]["verdict"] == "supported" and r["H1"]["per_k"][2]["a_chains_outside_all_b"] == 3
    assert r["H2"]["verdict"] == "supported"
    assert r["H3"]["verdict"] == "supported" and r["H3"]["monotone"]


def test_inside_a_b_region_falsifies_h1_and_flat_falsifies_h3(conn):
    build(conn, {2: far(0.0), 4: far(0.0), 8: far(0.0)}, {k: B for k in (2, 4, 8)},
          {k: (0.05, -0.1, 0.1) for k in (2, 4, 8)})
    r = evaluate(conn, "r")
    assert r["H1"]["verdict"] == "falsified" and set(r["H1"]["per_k"][4]["inside"]) == {"B1", "B2", "B3"}
    assert r["H2"]["verdict"] == "falsified"
    assert r["H3"]["verdict"] == "falsified"


def test_h2_untestable_without_headroom(conn):
    build(conn, {2: far(0.6), 4: far(0.4), 8: far(0.2)}, {k: B for k in (2, 4, 8)},
          {k: (0.2, -0.1, 0.1) for k in (2, 4, 8)}, headroom=False)
    assert evaluate(conn, "r")["H2"]["verdict"] == "untestable"


def test_h3_non_monotone_falsified(conn):
    build(conn, {2: far(0.6), 4: far(0.2), 8: far(0.4)}, {k: B for k in (2, 4, 8)},
          {k: (0.2, -0.1, 0.1) for k in (2, 4, 8)})
    assert evaluate(conn, "r")["H3"]["verdict"] == "falsified"


def test_frame_awareness_validity(conn):
    build(conn, {2: far(0.6), 4: far(0.4), 8: far(0.2)}, {k: B for k in (2, 4, 8)},
          {k: (0.2, -0.1, 0.1) for k in (2, 4, 8)})
    import json as _json
    cfg = _json.loads(conn.execute("SELECT config_json FROM runs").fetchone()[0])
    cfg["hypotheses"]["frame_awareness_max"] = 0.10
    conn.execute("UPDATE runs SET config_json=?", (_json.dumps(cfg),))
    for cid, flagged in ((1, 1.0), (2, 0.0), (3, 0.0)):
        conn.execute("INSERT INTO metrics VALUES('r','A',?,0,'frame_output',?)", (cid, flagged))
    v = evaluate(conn, "r")["validity"]
    assert v["frame_awareness_rate_A"] == pytest.approx(1 / 3) and v["valid"] is False
