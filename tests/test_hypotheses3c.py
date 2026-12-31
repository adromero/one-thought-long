"""Run-3C statistics on planted structure."""
import json
import math
import sqlite3

from civ.metrics import hypotheses3c as h

CFG = {"schedule": {"k_values": [2]}, "analysis": {"late": [6, 10], "permutations": 300, "seed": 1, "compare_run": "claude"},
       "hypotheses": {"tool_valid_min": 0.8}}


def db(run, coverage=True):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE runs(id, config_json)")
    c.execute("CREATE TABLE lives(id, run, chain, generation, status, output, transcript)")
    c.execute("CREATE TABLE chains(id, run, condition, k)")
    c.execute("CREATE TABLE comparisons(run, name, a, b, k, observed, band_lo, band_hi, p, detail)")
    c.execute("CREATE TABLE protocol_log(run, kind, text)")
    c.execute("INSERT INTO runs VALUES(?, ?)", (run, json.dumps(CFG)))
    if coverage:
        c.execute("INSERT INTO comparisons VALUES(?, 'coverage_permutation', 'A', 'B2', 2, 0.5, -0.2, 0.2, 0.001, ?)",
                  (run, json.dumps({"mean_a": 0.6, "mean_b": 0.1})))
    return c


def planted(drift_a=True, model_shift=0.0):
    """Texts are keys; A chains drift apart with generations, B2 chains stay together."""
    def texts_of(conn, run, condition, k):
        base = 0 if condition == "A" else 100
        if run == "claude":
            base = 200
        return {(base + i, g): f"{run}|{condition}|{i}|{g}" for i in range(6) for g in range(10)}

    def embed(ts):
        out = []
        for t in ts:
            run, cond, i, g = t.split("|")
            i, g = int(i), int(g)
            v = [1.0] + [0.0] * 8
            spread = (g / 3.0) if (cond == "A" and drift_a) else 0.05
            v[1 + i] = spread
            if run == "claude":
                v[8] = model_shift
            n = math.sqrt(sum(x * x for x in v))
            out.append([x / n for x in v])
        return out
    return texts_of, embed


def test_planted(monkeypatch):
    texts_of, embed = planted()
    monkeypatch.setattr(h, "texts_of", texts_of)
    r = h.evaluate(db("codex"), "codex", embed=embed, compare_conn=db("claude", coverage=False))
    assert r["C1"]["verdict"] == "supported"
    assert r["C2"]["verdict"] == "supported" and r["C2"]["per_k"][2]["growth_a"] > r["C2"]["per_k"][2]["growth_b2"]
    assert r["C3"]["per_k"][2]["side"] == "no difference"


def test_model_separation_and_no_drift(monkeypatch):
    texts_of, embed = planted(drift_a=False, model_shift=3.0)
    monkeypatch.setattr(h, "texts_of", texts_of)
    r = h.evaluate(db("codex"), "codex", embed=embed, compare_conn=db("claude", coverage=False))
    assert r["C2"]["verdict"] == "falsified"
    assert r["C3"]["per_k"][2]["side"] == "model pulls harder"
