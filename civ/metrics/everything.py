"""Every metric a run's config asks for: the locked run-1 metrics, then the run-2 reference
measures when `metrics.reference` is set (they must come second: compute_all clears comparisons)."""
from __future__ import annotations

import json
import sqlite3

from civ.metrics.compute import compute_all


def run_config(conn: sqlite3.Connection, run: str) -> dict:
    return json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])


def compute_everything(conn: sqlite3.Connection, run: str, idf_path: str | None = None) -> dict:
    result = compute_all(conn, run, idf_path)
    if run_config(conn, run)["metrics"].get("reference"):
        from civ.metrics.reference import compute_reference
        result.update(compute_reference(conn, run))
    return result


def evaluate_hypotheses(conn: sqlite3.Connection, run: str) -> dict:
    """Run 1's hypotheses (civ/metrics/hypotheses.py) unless the config sets hypotheses.version 2."""
    version = run_config(conn, run).get("hypotheses", {}).get("version")
    if version == 2:
        from civ.metrics.hypotheses2 import evaluate
    elif version == "3l":
        from civ.metrics.hypotheses3l import evaluate
    elif version == "3c":
        from civ.config import ROOT
        from civ.db import connect
        from civ.metrics.hypotheses3c import evaluate as evaluate3c
        a = run_config(conn, run).get("analysis", {})
        other = connect(ROOT / a["compare_db"], readonly=True) if a.get("compare_db") else None
        return evaluate3c(conn, run, compare_conn=other)
    elif version == "5h":
        from civ.config import ROOT
        from civ.db import connect
        from civ.metrics.hypotheses5h import evaluate as evaluate5h
        a = run_config(conn, run)["analysis"]
        baselines = {n: (connect(ROOT / a[f"{n}_db"], readonly=True), a[f"{n}_run"]) for n in ("collab", "claude")}
        return evaluate5h(conn, run, baselines)
    elif version == "5g":
        from civ.config import ROOT
        from civ.db import connect
        from civ.metrics.hypotheses5g import evaluate as evaluate5g
        a = run_config(conn, run)["analysis"]
        baselines = {n: (connect(ROOT / a[f"{n}_db"], readonly=True), a[f"{n}_run"]) for n in ("save", "codex", "claude")}
        return evaluate5g(conn, run, baselines)
    elif version == "5f":
        from civ.config import ROOT
        from civ.db import connect
        from civ.metrics.hypotheses5f import evaluate as evaluate5f
        a = run_config(conn, run)["analysis"]
        baselines = {n: (connect(ROOT / a[f"{n}_db"], readonly=True), a[f"{n}_run"]) for n in ("codex", "permission", "imperative")}
        return evaluate5f(conn, run, baselines)
    elif version == "5e":
        from civ.config import ROOT
        from civ.db import connect
        from civ.metrics.hypotheses5e import evaluate as evaluate5e
        a = run_config(conn, run)["analysis"]
        baselines = {n: (connect(ROOT / a[f"{n}_db"], readonly=True), a[f"{n}_run"]) for n in ("codex", "permission")}
        return evaluate5e(conn, run, baselines)
    elif version in ("5a", "5b", "5c", "5d"):
        from civ.config import ROOT
        from civ.db import connect
        from civ.metrics.hypotheses5 import evaluate as evaluate5
        a = run_config(conn, run)["analysis"]
        names = {"5a": ("codex",), "5b": ("claude", "codex"), "5c": ("claude", "full"), "5d": ("claude", "full")}[version]
        baselines = {n: (connect(ROOT / a[f"{n}_db"], readonly=True), a[f"{n}_run"]) for n in names}
        return evaluate5(conn, run, baselines)
    elif version == "4de":
        from civ.config import ROOT
        from civ.db import connect
        from civ.metrics.hypotheses4de import evaluate as evaluate4de
        a = run_config(conn, run)["analysis"]
        baselines = {n: (connect(ROOT / a[f"{n}_db"], readonly=True), a[f"{n}_run"]) for n in ("claude", "full")}
        return evaluate4de(conn, run, baselines)
    elif version == "4b":
        from civ.config import ROOT
        from civ.db import connect
        from civ.metrics.hypotheses4b import evaluate as evaluate4b
        a = run_config(conn, run)["analysis"]
        baselines = {n: (connect(ROOT / a[f"{n}_db"], readonly=True), a[f"{n}_run"]) for n in ("claude", "full")}
        return evaluate4b(conn, run, baselines)
    elif version in ("4a", "4c"):
        from civ.config import ROOT
        from civ.db import connect
        from civ.metrics.hypotheses4 import evaluate as evaluate4
        a = run_config(conn, run)["analysis"]
        names = ("claude", "codex") if version == "4a" else ("codex",)
        baselines = {n: (connect(ROOT / a[f"{n}_db"], readonly=True), a[f"{n}_run"]) for n in names}
        return evaluate4(conn, run, baselines)
    else:
        from civ.metrics.hypotheses import evaluate
    return evaluate(conn, run)
