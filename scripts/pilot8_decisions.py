"""Apply the locked pilot-8 decision rules (notes/run3-local-mixed-plan.md, "Pilot") to a finished
pilot run. Per model:
  1. tool calls valid (well-formed, a known tool, accepted by the notes file) in at least 80% of calls;
  2. lives that change the file: at least 50%;
  3. generation-0 reply divergence (lexical Jaccard, drawn words excluded), reported, no decision.

    .venv/bin/python scripts/pilot8_decisions.py runs/pilot8.db pilot8-<id>
"""
from __future__ import annotations

import itertools
import json
import re
import sqlite3
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ.ollama_life import plan_of

WORD = re.compile(r"[a-z]+")
TOOL_MIN, TOUCH_MIN = 0.8, 0.5


def decide(conn, run: str) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    per = defaultdict(lambda: {"lives": 0, "calls": 0, "valid": 0, "touched": 0})
    g0 = defaultdict(list)
    for lid, idx, g, words, out, tr in conn.execute(
            "SELECT l.id, c.chain_index, l.generation, l.words, l.output, l.transcript FROM lives l "
            "JOIN chains c ON c.id=l.chain WHERE l.run=? AND l.status='done'", (run,)):
        steps = json.loads(tr or "[]")
        model = next((s["model"] for s in steps if s.get("type") == "result"), None)
        p = per[model]
        p["lives"] += 1
        calls = [s for s in steps if s.get("type") == "tool"]
        p["calls"] += len(calls)
        p["valid"] += sum(1 for s in calls if not str(s.get("result", "")).startswith(("Error", "Rejected")))
        accepted = conn.execute("SELECT COUNT(*) FROM ops WHERE life=? AND actor='life' AND accepted=1", (lid,)).fetchone()[0]
        p["touched"] += accepted > 0
        if g == 0:
            drawn = {w.lower() for w in json.loads(words)}
            g0[plan_of(cfg, idx)].append({w for w in WORD.findall((out or "").lower()) if w not in drawn})
    models = {}
    for m, p in per.items():
        tool = p["valid"] / p["calls"] if p["calls"] else None
        touch = p["touched"] / p["lives"]
        models[m] = {**p, "tool_valid_share": tool, "touch_share": touch,
                     "pass_tools": tool is not None and tool >= TOOL_MIN, "pass_touch": touch >= TOUCH_MIN}
    floor = {plan: (round(st.fmean(1 - len(a & b) / len(a | b) for a, b in itertools.combinations(s, 2)), 3)
                    if len(s) > 1 else None) for plan, s in g0.items()}
    return {"run": run, "models": models, "generation0_reply_divergence_by_plan": floor,
            "decision": "no lives yet: nothing to decide" if not models else
            "proceed" if all(v["pass_tools"] and v["pass_touch"] for v in models.values())
            else "revise models (rule 1 or 2 failed)"}


def main() -> int:
    db, run = sys.argv[1], sys.argv[2]
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    result = decide(conn, run)
    out = Path(__file__).resolve().parent.parent / "runs" / "review"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{run}.decisions.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
