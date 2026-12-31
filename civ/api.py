"""API over a run database, plus the static viewer.

Everything is read-only except the chunk controls under /api/control (start a chunk, ask the run to
pause at the next generation boundary). Those only write request files into runs/control/ and the
stop file; the run itself is started by systemd (nidrahc-chunk.path). They accept only devices on
this machine's own Tailscale login, asked of tailscaled per request (civ/tailnet.py), and refuse a
browser request whose Origin is another site (spec §16 item 36).
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from civ.db import connect
from civ.runs import chains_at, expected_lives
from civ.locks import chunk_running as _chunk_running
from civ.tailnet import owner_check

WEB = Path(__file__).resolve().parent.parent / "web"

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; "
       "base-uri 'none'; form-action 'none'")


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp = await call_next(request)
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
        if request.url.scheme == "https":
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        return resp


class StartRequest(BaseModel):
    minutes: float = 60


def create_app(db_path: str, control_dir: str | Path | None = None, identify=owner_check, controls: bool = True,
               archives: dict[str, str] | None = None) -> FastAPI:
    """identify(ip, port) -> (allowed, reason) decides who may use the run controls. `archives` maps a
    path prefix to another database, served read-only at /<prefix>/ with its controls switched off
    (run 1 at /run1/ while run 2 is the current run)."""
    if not Path(db_path).exists():
        raise FileNotFoundError(db_path)
    app = FastAPI(title="One Thought Long", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SecurityHeaders)
    control = Path(control_dir) if control_dir else Path(db_path).resolve().parent / "control"
    stop_file = Path(f"{Path(db_path).resolve()}.stop")

    def conn():
        return connect(db_path, readonly=True)

    def identity(request: Request) -> tuple[bool, str]:
        client = request.client
        return identify(client.host, client.port) if client else (False, "no client address")

    def authorized(request: Request) -> None:
        if not controls:
            raise HTTPException(403, "this is an archived run; the controls act on the current run")
        origin = request.headers.get("origin")
        if origin is not None and origin != f"{request.url.scheme}://{request.headers.get('host', '')}":
            raise HTTPException(403, "requests from other sites cannot use the controls")
        allowed, reason = identity(request)
        if not allowed:
            raise HTTPException(403, reason)

    def chunk_running() -> bool:
        return _chunk_running(control)

    @app.get("/api/control/status")
    def control_status(request: Request):
        c = conn()
        try:
            run = c.execute("SELECT id, status FROM runs WHERE kind='main' ORDER BY "
                            "CASE status WHEN 'running' THEN 0 WHEN 'paused' THEN 0 WHEN 'done' THEN 1 ELSE 2 END, "
                            "started DESC LIMIT 1").fetchone()
            chunks = []
            if run:
                for r in c.execute("SELECT ts, text FROM protocol_log WHERE run=? AND kind='chunk' ORDER BY id",
                                   (run["id"],)):
                    chunks.append({"ts": r["ts"], **json.loads(r["text"])})
            done = c.execute("SELECT COUNT(*) FROM lives WHERE run=? AND status='done'",
                             (run["id"],)).fetchone()[0] if run else 0
            total = expected_lives(c, run["id"], json.loads(c.execute(
                "SELECT config_json FROM runs WHERE id=?", (run["id"],)).fetchone()[0])["schedule"]["generations"]) \
                if run else 0
        finally:
            c.close()
        running = chunk_running() if controls else False
        allowed, reason = identity(request) if controls else (False, "this is an archived run")
        last_start = next((x for x in reversed(chunks) if x.get("event") == "start"), None)
        return {"run": dict(run) if run else None, "running": running, "stopping": stop_file.exists(),
                "queued": (control / "start.json").exists(), "lives_done": done, "lives_total": total,
                "chunk_started": last_start["ts"] if running and last_start else None,
                "last_chunk_end": next((x for x in reversed(chunks) if x.get("event") == "end"), None),
                "allowed": allowed, "why_not": None if allowed else reason}

    @app.post("/api/control/start")
    def control_start(req: StartRequest, request: Request):
        authorized(request)
        if chunk_running():
            raise HTTPException(409, "a chunk is already running")
        if (control / "start.json").exists():
            raise HTTPException(409, "a chunk start is already queued")
        minutes = max(10.0, min(240.0, float(req.minutes)))
        stop_file.unlink(missing_ok=True)
        tmp = control / "start.json.tmp"
        tmp.write_text(json.dumps({"minutes": minutes}))
        tmp.replace(control / "start.json")
        return {"ok": True, "minutes": minutes}

    @app.post("/api/control/stop")
    def control_stop(request: Request):
        authorized(request)
        queued = control / "start.json"
        if queued.exists():
            queued.unlink()
            return {"ok": True, "message": "queued start cancelled"}
        if not chunk_running():
            return {"ok": True, "message": "nothing is running"}
        stop_file.touch()
        return {"ok": True, "message": "the run will pause at the next generation boundary"}

    @app.get("/api/runs/{run}/progress")
    def progress(run: str):
        """Cumulative view of a run across chunks: chunks, lives and cost over time, completion by
        condition and generation, and a summary at the latest generation every chain has finished."""
        c = conn()
        try:
            r = c.execute("SELECT config_json, status FROM runs WHERE id=?", (run,)).fetchone()
            if r is None:
                raise HTTPException(404, "no such run")
            cfg = json.loads(r["config_json"])
            chunks, open_chunk = [], None
            for e in c.execute("SELECT ts, text FROM protocol_log WHERE run=? AND kind='chunk' ORDER BY id", (run,)):
                d = json.loads(e["text"])
                if d.get("event") == "start":
                    open_chunk = {"started": e["ts"], "minutes_planned": d.get("chunk_minutes")}
                    chunks.append(open_chunk)
                elif open_chunk is not None:
                    open_chunk.update(ended=e["ts"], minutes=d.get("minutes"), generations=d.get("generations"),
                                      lives=d.get("lives_this_chunk"), status=d.get("status"))
                    open_chunk = None
            timeline, n, cost = [], 0, 0.0
            rows = c.execute("SELECT ended, cost_usd FROM lives WHERE run=? AND status='done' ORDER BY ended",
                             (run,)).fetchall()
            step = max(1, len(rows) // 300)
            for i, x in enumerate(rows):
                n += 1
                cost += x["cost_usd"] or 0
                if i % step == 0 or i == len(rows) - 1:
                    timeline.append({"t": x["ended"], "lives": n, "cost_usd": round(cost, 4)})
            completion = [dict(x) for x in c.execute(
                "SELECT ch.condition, l.generation, COUNT(*) AS done FROM lives l JOIN chains ch ON ch.id=l.chain "
                "WHERE l.run=? AND l.status='done' GROUP BY 1, 2 ORDER BY 1, 2", (run,))]
            n_chains = c.execute("SELECT COUNT(*) FROM chains WHERE run=?", (run,)).fetchone()[0]
            done_by_gen = dict(c.execute("SELECT generation, COUNT(*) FROM lives WHERE run=? AND status='done' "
                                         "GROUP BY generation", (run,)).fetchall())
            full = [g for g, n in done_by_gen.items() if n == chains_at(c, run, g)]
            latest = max(full) if full else None
            summary = []
            if latest is not None:
                summary = [dict(x) for x in c.execute(
                    "SELECT ch.condition, ch.k, m.name, AVG(m.value) AS mean, COUNT(*) AS n FROM metrics m "
                    "JOIN chains ch ON ch.id=m.chain WHERE m.run=? AND m.generation=? AND m.name IN "
                    "('fidelity','reach','divergence','bytes','lines','frame_output','touched_file','turnover_text',"
                    "'ref_coverage','edit_fidelity') "
                    "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3", (run, latest))]
            discarded = c.execute("SELECT COUNT(*) FROM lives WHERE run=? AND status IN ('failed','abandoned')",
                                  (run,)).fetchone()[0]
            frame_fail = c.execute("SELECT COUNT(*) - COALESCE(SUM(passed),0) FROM frame_checks f JOIN lives l "
                                   "ON l.id=f.life WHERE l.run=?", (run,)).fetchone()[0]
            interim = None
            has_metrics = c.execute("SELECT 1 FROM metrics WHERE run=? AND generation=? LIMIT 1",
                                    (run, latest)).fetchone() if latest is not None else None
            if has_metrics and cfg["run"]["kind"] == "main" and cfg.get("hypotheses", {}).get("version") != "3l":
                if cfg.get("hypotheses", {}).get("version") == 2:
                    from civ.metrics.hypotheses2 import evaluate
                else:
                    from civ.metrics.hypotheses import evaluate
                interim = evaluate(c, run, generation=latest)
            return {"run": run, "status": r["status"], "chunks": chunks, "timeline": timeline,
                    "completion": completion, "chains": n_chains, "generations": cfg["schedule"]["generations"],
                    "latest_complete_generation": latest, "summary": summary, "discarded": discarded,
                    "frame_failures": frame_fail, "interim": interim}
        finally:
            c.close()

    def rows(sql, args=()):
        c = conn()
        try:
            return [dict(r) for r in c.execute(sql, args)]
        finally:
            c.close()

    @app.get("/api/runs")
    def runs():
        out = rows("SELECT id, kind, config_hash, started, ended, status FROM runs ORDER BY started DESC")
        for r in out:
            r["conditions"] = [x["condition"] for x in rows(
                "SELECT DISTINCT condition FROM chains WHERE run=? ORDER BY condition", (r["id"],))]
            r["has_metrics"] = bool(rows("SELECT 1 FROM metrics WHERE run=? LIMIT 1", (r["id"],)))
        return out

    @app.get("/api/runs/{run}")
    def run(run: str):
        r = rows("SELECT id, kind, config_hash, words_hash, git_commit, prereg_hash, started, ended, status "
                 "FROM runs WHERE id=?", (run,))
        if not r:
            raise HTTPException(404, "no such run")
        info = r[0]
        info["chains"] = rows("SELECT id, condition, arm, toolset, k, size_limit, chain_index FROM chains "
                              "WHERE run=? ORDER BY condition, k, chain_index", (run,))
        info["budget"] = rows(
            "SELECT COUNT(*) AS lives, COALESCE(SUM(cost_usd), 0) AS cost_usd, "
            "COALESCE(SUM(input_tokens), 0) AS input_tokens, COALESCE(SUM(output_tokens), 0) AS output_tokens "
            "FROM lives WHERE run=? AND status='done'", (run,))[0]
        info["frame"] = rows(
            "SELECT c.condition, m.name, AVG(m.value) AS rate, COUNT(*) AS n FROM metrics m "
            "JOIN chains c ON c.id=m.chain WHERE m.run=? AND m.name IN ('frame_output', 'frame_lines') "
            "GROUP BY c.condition, m.name ORDER BY c.condition", (run,))
        info["comparisons"] = rows("SELECT name, a, b, k, observed, band_lo, band_hi, p, detail FROM comparisons "
                                   "WHERE run=? ORDER BY name, k, b", (run,))
        for comp in info["comparisons"]:
            comp.update({k: v for k, v in json.loads(comp.pop("detail")).items()
                         if k in ("within_a", "within_b", "headroom_ok")})
        info["protocol"] = rows("SELECT ts, kind, text FROM protocol_log WHERE run=? ORDER BY id", (run,))
        cfg = rows("SELECT config_json FROM runs WHERE id=?", (run,))[0]["config_json"]
        info["config"] = json.loads(cfg)
        return info

    @app.get("/api/runs/{run}/series")
    def series(run: str, name: str = Query(..., pattern=r"^[a-z_]+$")):
        return rows(
            "SELECT m.chain, c.condition, c.arm, c.toolset, c.k, c.chain_index, m.generation, m.value "
            "FROM metrics m JOIN chains c ON c.id=m.chain WHERE m.run=? AND m.name=? "
            "ORDER BY m.chain, m.generation", (run, name))

    @app.get("/api/runs/{run}/reach_fidelity")
    def reach_fidelity(run: str):
        return rows(
            "SELECT f.chain, c.condition, c.k, c.chain_index, f.generation, f.value AS fidelity, "
            "r.value AS reach FROM metrics f JOIN metrics r ON r.run=f.run AND r.chain=f.chain "
            "AND r.generation=f.generation AND r.name='reach' JOIN chains c ON c.id=f.chain "
            "WHERE f.run=? AND f.name='fidelity' ORDER BY f.chain, f.generation", (run,))

    @app.get("/api/chains/{chain}/flow")
    def flow(chain: int):
        c = conn()
        try:
            ch = c.execute("SELECT * FROM chains WHERE id=?", (chain,)).fetchone()
            if ch is None:
                raise HTTPException(404, "no such chain")
            line_m = defaultdict(dict)
            for r in c.execute("SELECT line, name, value FROM line_metrics WHERE chain=?", (chain,)):
                line_m[r["line"]][r["name"]] = r["value"]
            net = {(r["version"], r["generation"]): r["value"] for r in c.execute(
                "SELECT version, generation, value FROM version_metrics WHERE chain=? AND name='net_provenance'",
                (chain,))}
            gens = []
            for s in c.execute("SELECT generation, version_ids, bytes FROM snapshots WHERE chain=? "
                               "ORDER BY generation", (chain,)):
                vids = json.loads(s["version_ids"])
                lines = []
                if vids:
                    q = ",".join("?" * len(vids))
                    vinfo = {r["id"]: r for r in c.execute(
                        f"SELECT id, line, text FROM line_versions WHERE id IN ({q})", vids)}
                    for v in vids:
                        lid = vinfo[v]["line"]
                        lm = line_m.get(lid, {})
                        lines.append({"line": lid, "version": v, "text": vinfo[v]["text"],
                                      "bytes": len(vinfo[v]["text"].encode()) + 1,
                                      "born": lm.get("born_generation"), "anomaly": lm.get("anomaly"),
                                      "flag": lm.get("anomaly_flag"), "net": net.get((v, s["generation"]))})
                gens.append({"g": s["generation"], "bytes": s["bytes"], "lines": lines})
            return {"chain": dict(ch), "generations": gens}
        finally:
            c.close()

    @app.get("/api/chains/{chain}/lives")
    def chain_lives(chain: int):
        c = conn()
        try:
            ch = c.execute("SELECT * FROM chains WHERE id=?", (chain,)).fetchone()
            if ch is None:
                raise HTTPException(404, "no such chain")
            lives = []
            for r in c.execute(
                    "SELECT l.id, l.generation, l.words, l.output_tokens, l.cost_usd, LENGTH(l.output) AS chars, "
                    "(SELECT COUNT(*) FROM ops o WHERE o.life=l.id AND o.actor='life' AND o.accepted=1) AS ops, "
                    "(SELECT bytes FROM snapshots s WHERE s.chain=l.chain AND s.generation=l.generation) AS file_bytes "
                    "FROM lives l WHERE l.chain=? AND l.status='done' ORDER BY l.generation", (chain,)):
                d = dict(r)
                d["words"] = json.loads(d["words"])
                lives.append(d)
            return {"chain": dict(ch), "lives": lives}
        finally:
            c.close()

    @app.get("/api/lives/{life}")
    def life_detail(life: int):
        """One life: its words, its output (the hidden log), what it did to the file, and the file
        after it with changes since the previous generation marked."""
        c = conn()
        try:
            l = c.execute("SELECT * FROM lives WHERE id=?", (life,)).fetchone()
            if l is None:
                raise HTTPException(404, "no such life")
            ch = c.execute("SELECT * FROM chains WHERE id=?", (l["chain"],)).fetchone()

            def snapshot(g):
                row = c.execute("SELECT version_ids, bytes FROM snapshots WHERE chain=? AND generation=?",
                                (l["chain"], g)).fetchone()
                if row is None:
                    return None
                vids = json.loads(row["version_ids"])
                info = {}
                if vids:
                    info = {r["id"]: r for r in c.execute(
                        f"SELECT id, line, text FROM line_versions WHERE id IN ({','.join('?' * len(vids))})", vids)}
                return [(v, info[v]["line"], info[v]["text"]) for v in vids], row["bytes"]

            after, before = snapshot(l["generation"]), snapshot(l["generation"] - 1)
            file, removed, file_bytes = None, [], None
            if after is not None:
                prev = {line: (v, text) for v, line, text in (before[0] if before else [])}
                file = []
                for n, (v, line, text) in enumerate(after[0], 1):
                    if line not in prev:
                        status, old = "added", None
                    elif prev[line][0] != v:
                        status, old = "edited", prev[line][1]
                    else:
                        status, old = "same", None
                    file.append({"n": n, "text": text, "status": status, "old": old})
                kept = {line for _, line, _ in after[0]}
                removed = [{"text": text} for line, (v, text) in prev.items() if line not in kept]
                file_bytes = after[1]
            ops = [{"seq": r["seq"], "actor": r["actor"], "tool": r["tool"], "args": json.loads(r["args"]),
                    "accepted": bool(r["accepted"]), "result": r["result"].split("\n", 1)[0]}
                   for r in c.execute("SELECT * FROM ops WHERE life=? ORDER BY seq", (life,))]
            fc = c.execute("SELECT passed, checks FROM frame_checks WHERE life=?", (life,)).fetchone()
            nav = {}
            for name, op, order in (("prev", "<", "DESC"), ("next", ">", "ASC")):
                r = c.execute(f"SELECT id FROM lives WHERE chain=? AND status='done' AND generation {op} ? "
                              f"ORDER BY generation {order} LIMIT 1", (l["chain"], l["generation"])).fetchone()
                nav[name] = r["id"] if r else None
            return {
                "life": life, "chain": dict(ch), "generation": l["generation"], "status": l["status"],
                "words": json.loads(l["words"]), "output": l["output"] or "", "started": l["started"],
                "input_tokens": l["input_tokens"], "output_tokens": l["output_tokens"], "cost_usd": l["cost_usd"],
                "frame_passed": None if fc is None else bool(fc["passed"]),
                "ops": ops, "file": file, "removed": removed, "file_bytes": file_bytes,
                "size_limit": ch["size_limit"], "prev": nav["prev"], "next": nav["next"],
            }
        finally:
            c.close()

    @app.get("/api/lines/{line}")
    def line(line: int):
        c = conn()
        try:
            ln = c.execute("SELECT * FROM lines WHERE id=?", (line,)).fetchone()
            if ln is None:
                raise HTTPException(404, "no such line")
            versions = [dict(r) for r in c.execute(
                "SELECT v.id, v.text, v.parent_version_ids, v.created_seq, l.generation, l.id AS life "
                "FROM line_versions v JOIN lives l ON l.id=v.life WHERE v.line=? ORDER BY v.id", (line,))]
            vids = {v["id"] for v in versions}
            for v in versions:
                v["parents"] = json.loads(v.pop("parent_version_ids"))
                v["parent_lines"] = [r["line"] for r in c.execute(
                    f"SELECT line FROM line_versions WHERE id IN ({','.join('?' * len(v['parents']))})",
                    v["parents"])] if v["parents"] else []
            ops = []
            for r in c.execute(
                    "SELECT o.*, l.generation FROM ops o JOIN lives l ON l.id=o.life "
                    "WHERE l.chain=? AND o.accepted=1 ORDER BY l.generation, o.seq", (ln["chain"],)):
                touched = set(json.loads(r["version_ids_before"] or "null") or []) | \
                    set(json.loads(r["version_ids_after"] or "null") or [])
                if touched & vids:
                    ops.append({"generation": r["generation"], "seq": r["seq"], "actor": r["actor"],
                                "tool": r["tool"], "args": json.loads(r["args"]),
                                "positions_before": json.loads(r["positions_before"] or "null"),
                                "positions_after": json.loads(r["positions_after"] or "null"),
                                "text_before": json.loads(r["text_before"] or "null"),
                                "text_after": json.loads(r["text_after"] or "null")})
            cites = [dict(r) for r in c.execute(
                "SELECT cited_line AS line, GROUP_CONCAT(token, ' ') AS tokens FROM citations "
                "WHERE citing_line=? GROUP BY cited_line", (line,))]
            cited_by = [dict(r) for r in c.execute(
                "SELECT citing_line AS line, GROUP_CONCAT(token, ' ') AS tokens FROM citations "
                "WHERE cited_line=? GROUP BY citing_line", (line,))]
            metrics = {r["name"]: r["value"] for r in c.execute(
                "SELECT name, value FROM line_metrics WHERE line=?", (line,))}
            positions = []
            for s in c.execute("SELECT generation, version_ids FROM snapshots WHERE chain=? ORDER BY generation",
                               (ln["chain"],)):
                ids = json.loads(s["version_ids"])
                pos = next((i for i, v in enumerate(ids, 1) if v in vids), None)
                if pos:
                    positions.append({"generation": s["generation"], "position": pos})
            return {"line": line, "chain": ln["chain"], "versions": versions, "ops": ops, "cites": cites,
                    "cited_by": cited_by, "metrics": metrics, "positions": positions}
        finally:
            c.close()

    for prefix, path in (archives or {}).items():
        app.mount(f"/{prefix}", create_app(path, control_dir=control, identify=identify, controls=False),
                  name=f"archive-{prefix}")
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    return app
