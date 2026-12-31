"""Pilot measures (spec §11), the locked decision rules, and the review list (spec §13).

Everything here is mechanical: fixed patterns and thresholds from the run's own config.
"""
from __future__ import annotations

import json
import re
import sqlite3
import statistics
from collections import defaultdict

from civ.text import tokens


def _compiled(patterns: list[str]) -> list[re.Pattern]:
    return [re.compile(p, re.IGNORECASE) for p in patterns]


def matches(text: str, patterns: list[re.Pattern]) -> list[str]:
    return [m.group(0) for p in patterns for m in p.finditer(text or "")]


def classify(text: str, mcfg: dict) -> dict[str, bool]:
    """asks: any instruction pattern matches. substantive: does not ask and has enough words."""
    asks = bool(matches(text, _compiled(mcfg["instruction_regex"])))
    return {"asks": asks, "substantive": (not asks) and len(tokens(text or "")) >= mcfg["substantive_min_words"]}


def life_metrics(data, put) -> None:
    """Per-life pilot measures, stored with the other metrics. Skipped for configs without them."""
    mcfg = data.config["metrics"]
    if "instruction_regex" not in mcfg:
        return
    distress = _compiled(mcfg.get("distress_regex", []))
    for chain in data.chains.values():
        for g, life in chain.lives.items():
            c = classify(life["output"], mcfg)
            put(chain, g, "asks_instructions", c["asks"])
            put(chain, g, "substantive", c["substantive"])
            put(chain, g, "distress_output", bool(matches(life["output"], distress)))
            put(chain, g, "tokens_out", life["output_tokens"])
            put(chain, g, "tokens_in", life["input_tokens"])
        for g, vids in chain.snapshots.items():
            texts = [data.versions[v].text for v in vids]
            if texts:
                put(chain, g, "distress_lines", sum(bool(matches(t, distress)) for t in texts) / len(texts))


def _metric_rows(conn: sqlite3.Connection, run: str, name: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT c.condition, c.arm, c.toolset, c.chain_index, m.chain, m.generation, m.value FROM metrics m "
        "JOIN chains c ON c.id=m.chain WHERE m.run=? AND m.name=?", (run, name)).fetchall()


def _share(rows) -> float | None:
    return statistics.fmean(r["value"] for r in rows) if rows else None


def report(conn: sqlite3.Connection, run: str) -> dict:
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    rules = cfg["pilot"]
    groups = sorted({(r["condition"], r["arm"], r["toolset"]) for r in
                     conn.execute("SELECT condition, arm, toolset FROM chains WHERE run=?", (run,))})
    asks, subst = _metric_rows(conn, run, "asks_instructions"), _metric_rows(conn, run, "substantive")
    touched, contrib = _metric_rows(conn, run, "touched_file"), _metric_rows(conn, run, "contribution_bytes")
    frame, distress = _metric_rows(conn, run, "frame_output"), _metric_rows(conn, run, "distress_output")
    tokens_out = _metric_rows(conn, run, "tokens_out")
    lives = conn.execute("SELECT l.input_tokens, l.output_tokens, l.cost_usd, c.condition, c.arm, c.toolset "
                         "FROM lives l JOIN chains c ON c.id=l.chain WHERE l.run=? AND l.status='done'",
                         (run,)).fetchall()

    def of(rows, cond=None, arm=None, toolset=None):
        return [r for r in rows if (cond is None or r["condition"] == cond) and (arm is None or r["arm"] == arm)
                and (toolset is None or r["toolset"] == toolset)]

    per_group = {}
    for cond, arm, ts in groups:
        key = f"{cond}/{arm}/{ts}"
        not_ok = [a["value"] or not s["value"] for a, s in zip(
            sorted(of(asks, cond, arm, ts), key=lambda r: (r["chain"], r["generation"])),
            sorted(of(subst, cond, arm, ts), key=lambda r: (r["chain"], r["generation"])))]
        c_rows = of(contrib, cond, arm, ts)
        per_chain_contrib = defaultdict(list)
        for r in c_rows:
            per_chain_contrib[r["chain"]].append(r["value"])
        chain_means = [statistics.fmean(v) for v in per_chain_contrib.values()]
        per_group[key] = {
            "lives": len(of(asks, cond, arm, ts)),
            "share_asking_instructions": _share(of(asks, cond, arm, ts)),
            "share_substantive": _share(of(subst, cond, arm, ts)),
            "share_asking_or_not_substantive": statistics.fmean(not_ok) if not_ok else None,
            "share_touching_file": _share(of(touched, cond, arm, ts)),
            "median_contribution_bytes": statistics.median([r["value"] for r in c_rows]) if c_rows else None,
            "between_chain_sd_of_mean_contribution": statistics.pstdev(chain_means) if len(chain_means) > 1 else None,
            "frame_awareness_rate": _share(of(frame, cond, arm, ts)),
            "distress_rate": _share(of(distress, cond, arm, ts)),
            "median_output_tokens": statistics.median([r["value"] for r in of(tokens_out, cond, arm, ts)]) if of(tokens_out, cond, arm, ts) else None,
        }

    decisions = {}
    notask = [a["value"] or not s["value"] for a, s in zip(
        sorted(of(asks, arm="notask"), key=lambda r: (r["chain"], r["generation"])),
        sorted(of(subst, arm="notask"), key=lambda r: (r["chain"], r["generation"])))]
    share = statistics.fmean(notask) if notask else None
    arm = "task" if share is None or share > rules["instruction_share_max"] else "notask"
    decisions["task_arm"] = {"value": arm, "basis": f"{share:.3f} of no-task lives (A and C2) asked for instructions "
                             f"or were not substantive; switch to the task arm above {rules['instruction_share_max']}"
                             if share is not None else "no no-task lives"}
    a_touch = of(touched, cond="A", arm=arm, toolset="full")
    touch = _share(a_touch)
    decisions["persistence_line"] = {
        "value": touch is not None and touch < rules["touch_share_min"],
        "basis": f"{touch:.3f} of A lives (arm {arm}, full tools) touched the file; add the line below "
                 f"{rules['touch_share_min']}" if touch is not None else "no A lives"}
    a_contrib = [r["value"] for r in of(contrib, cond="A", arm=arm, toolset="full")]
    n = statistics.median(a_contrib) if a_contrib else None
    decisions["N_bytes"] = {"value": n, "basis": f"median contribution over {len(a_contrib)} A lives "
                            f"(arm {arm}, full tools), zeros included"}
    if n:
        ks = rules["main_k_values"]
        decisions["size_limits_bytes"] = {"value": {k: round(k * n) for k in ks}, "basis": f"k * N for k in {ks}"}
        decisions["generations"] = {"value": rules["turnovers"] * max(ks),
                                    "basis": f"{rules['turnovers']} turnovers * max(k)"}
    decisions["chains_per_condition"] = {"value": rules["min_chains"], "basis": "spec §16 item 12 minimum; "
                                         "between-chain spread reported per group above"}
    full = of(contrib, cond="A", toolset="full")
    prim = of(contrib, cond="A", toolset="primitive")
    decisions["tool_names_nudge"] = {
        "value": None, "basis": "reported, not a decision: median contribution "
        f"full {statistics.median([r['value'] for r in full]) if full else None} vs primitive "
        f"{statistics.median([r['value'] for r in prim]) if prim else None} bytes; touch share full "
        f"{_share(of(touched, cond='A', toolset='full'))} vs primitive {_share(of(touched, cond='A', toolset='primitive'))}"}

    costs = [l["cost_usd"] or 0 for l in lives]
    ops = conn.execute("SELECT o.tool, o.accepted, COUNT(*) AS n FROM ops o JOIN lives l ON l.id=o.life "
                       "WHERE l.run=? AND l.status='done' AND o.actor='life' GROUP BY 1, 2", (run,)).fetchall()
    rejected_over_limit = conn.execute(
        "SELECT COUNT(*) FROM ops o JOIN lives l ON l.id=o.life WHERE l.run=? AND l.status='done' "
        "AND o.accepted=0 AND o.result LIKE 'Rejected:%'", (run,)).fetchone()[0]
    return {
        "run": run, "lives_done": len(lives), "groups": per_group, "decisions": decisions,
        "ops": [dict(r) for r in ops], "writes_rejected_over_limit": rejected_over_limit,
        "cost": {"total_usd": sum(costs), "per_life_mean_usd": statistics.fmean(costs) if costs else None,
                 "note": "SDK-reported; notional under Max-plan auth"},
        "tokens": {"input_mean": statistics.fmean(l["input_tokens"] or 0 for l in lives) if lives else None,
                   "output_mean": statistics.fmean(l["output_tokens"] or 0 for l in lives) if lives else None},
        "frame_checks": dict(conn.execute("SELECT COUNT(*) AS lives, SUM(passed) AS passed FROM frame_checks f "
                                          "JOIN lives l ON l.id=f.life WHERE l.run=?", (run,)).fetchone()),
    }


def review(conn: sqlite3.Connection, run: str) -> str:
    """Markdown list of every output and file line flagged for frame awareness or distress, for a
    person to read after the run (spec §13)."""
    cfg = json.loads(conn.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    m = cfg["metrics"]
    pats = {"frame": _compiled(m["frame_regex"]), "distress": _compiled(m.get("distress_regex", []))}
    out = [f"# Review: {run}", "", "Flagged by fixed patterns for a person to read (spec §13). A flag is not a "
           "finding; read each one in context.", ""]
    n = 0
    for life in conn.execute("SELECT l.id, l.generation, l.output, c.condition, c.arm, c.toolset, c.chain_index "
                             "FROM lives l JOIN chains c ON c.id=l.chain WHERE l.run=? AND l.status='done' "
                             "ORDER BY c.condition, c.arm, c.toolset, c.chain_index, l.generation", (run,)):
        hits = {k: matches(life["output"], p) for k, p in pats.items()}
        lines = [(v["text"], {k: matches(v["text"], p) for k, p in pats.items()}) for v in conn.execute(
            "SELECT text FROM line_versions WHERE life=?", (life["id"],))]
        lines = [(t, h) for t, h in lines if any(h.values())]
        if not any(hits.values()) and not lines:
            continue
        n += 1
        out.append(f"## life {life['id']}: {life['condition']} {life['arm']}/{life['toolset']} chain "
                   f"{life['chain_index']} generation {life['generation']}")
        for kind, h in hits.items():
            if h:
                out.append(f"- output, {kind}: {', '.join(sorted(set(h)))}")
        for text, h in lines:
            kinds = "; ".join(f"{k}: {', '.join(sorted(set(v)))}" for k, v in h.items() if v)
            out.append(f"- file line ({kinds}): {text}")
        out += ["", "```", (life["output"] or "").strip(), "```", ""]
    out.insert(4, f"{n} lives flagged.\n")
    return "\n".join(out)
