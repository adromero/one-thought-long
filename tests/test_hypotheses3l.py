"""Run-3L statistics on planted structure: chains drift apart with generations (L1), consecutive lives
of a chain stay close whatever the model (L2), and the alternating plan diverges like the others (L3)."""
import math
import sqlite3

from civ.metrics import hypotheses3l as h

PLANS = [{"name": "D", "chains": [0, 6], "models": ["d"]}, {"name": "Q", "chains": [6, 12], "models": ["q"]},
         {"name": "M", "chains": [12, 18], "models": ["d", "q"]}]
CFG = {"schedule": {"model_plans": PLANS}, "analysis": {"late": [6, 10], "permutations": 400, "seed": 1}}


def planted(drift=True):
    texts = {(i, g): f"{i}|{g}" for i in range(18) for g in range(10)}
    plans = {i: ("D" if i < 6 else "Q" if i < 12 else "M") for i in range(18)}

    def embed(ts):
        out = []
        for t in ts:
            i, g = map(int, t.split("|"))
            v = [1.0] + [0.0] * 18
            v[i + 1] = (g / 3.0) if drift else 0.3
            n = math.sqrt(sum(x * x for x in v))
            out.append([x / n for x in v])
        return out
    return texts, plans, embed


def run(monkeypatch, drift=True):
    texts, plans, embed = planted(drift)
    monkeypatch.setattr(h, "load", lambda conn, run: (CFG, texts, plans))
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE lives(run, status, transcript)")
    return h.evaluate(conn, "r", embed=embed)


def test_planted_drift_and_continuity_are_found(monkeypatch):
    r = run(monkeypatch)
    assert r["L1"]["verdict"] == "supported" and r["L1"]["D"]["mean_growth"] > 0
    assert r["L2"]["verdict"] == "supported" and r["L2"]["M"]["S"] > 0
    assert r["L3"]["verdict"] == "no difference"
    assert abs(r["L2"]["M"]["ratio_to_single"] - 1.0) < 0.2


def test_no_drift_means_l1_is_falsified(monkeypatch):
    r = run(monkeypatch, drift=False)
    assert r["L1"]["verdict"] == "falsified"
