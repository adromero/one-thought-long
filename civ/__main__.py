"""Command line: one command per phase.

    python -m civ toy --config configs/toy.yaml --db runs/toy.db
    python -m civ metrics --db runs/toy.db --run <run id>
    python -m civ instruments --config configs/toy.yaml
    python -m civ serve --db runs/toy.db
    python -m civ run --phase pilot --config configs/pilot.yaml
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from civ.config import ROOT, git_clean, load_config


def tailscale_ip() -> str:
    out = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, check=True)
    return out.stdout.split()[0]


def tailscale_name() -> str:
    out = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)["Self"]["DNSName"].rstrip(".")


def tls_files(args) -> tuple[str, str] | None:
    """Explicit --cert/--key, else certs/<tailscale name>.crt/.key if both exist (for example from
    `tailscale cert`). None means plain HTTP."""
    if args.no_tls:
        return None
    if args.cert or args.key:
        if not (args.cert and args.key):
            raise SystemExit("--cert and --key go together")
        return args.cert, args.key
    try:
        name = tailscale_name()
    except (subprocess.CalledProcessError, FileNotFoundError, KeyError):
        return None
    cert, key = ROOT / "certs" / f"{name}.crt", ROOT / "certs" / f"{name}.key"
    return (str(cert), str(key)) if cert.exists() and key.exists() else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="civ")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("toy", help="simulate a toy run (no model calls)")
    p.add_argument("--config", default="configs/toy.yaml")
    p.add_argument("--db", default="runs/toy.db")
    p.add_argument("--run-id")
    p.add_argument("--mode", choices=["preferential", "random"])
    p.add_argument("--no-plant", action="store_true")
    p.add_argument("--seed", type=int)
    p.add_argument("--no-metrics", action="store_true")

    p = sub.add_parser("metrics", help="compute all metrics for a run")
    p.add_argument("--db", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--idf", help="rarity weights to use instead of the run's own (e.g. data/idf_main.json)")

    p = sub.add_parser("report", help="pilot report with the locked decision rules, and the review list")
    p.add_argument("--db", required=True)
    p.add_argument("--run", required=True)

    p = sub.add_parser("hypotheses", help="evaluate the preregistered hypotheses for a run")
    p.add_argument("--db", required=True)
    p.add_argument("--run", required=True)

    p = sub.add_parser("instruments", help="run the Phase 0 instrument tests")
    p.add_argument("--config", default="configs/toy.yaml")
    p.add_argument("--db", default="runs/instruments.db")

    p = sub.add_parser("serve", help="read-only viewer and API")
    p.add_argument("--db", required=True)
    p.add_argument("--host", default="tailscale", help="'tailscale' binds the Tailscale IPv4 only")
    p.add_argument("--port", type=int, default=8058)
    p.add_argument("--cert", help="TLS certificate (default: certs/<tailscale name>.crt if present)")
    p.add_argument("--key", help="TLS private key (default: certs/<tailscale name>.key if present)")
    p.add_argument("--no-tls", action="store_true", help="serve plain HTTP even if certificates exist")
    p.add_argument("--archive", action="append", default=[], metavar="PREFIX=DB",
                   help="also serve DB read-only at /PREFIX/ with controls off (e.g. run1=runs/main.db)")

    p = sub.add_parser("run", help="run a pilot or main phase")
    p.add_argument("--phase", choices=["pilot", "main"], required=True)
    p.add_argument("--config", required=True)
    p.add_argument("--db", help="default runs/<phase>.db")
    p.add_argument("--dry-run", action="store_true", help="print the schedule and a cost estimate only")
    p.add_argument("--until-generation", type=int, help="pause after finishing this generation")
    p.add_argument("--chunk-minutes", type=float, help="pause at the generation boundary that keeps this "
                   "sitting within N minutes (at least one generation runs)")

    args = ap.parse_args(argv)

    if args.cmd == "toy":
        from civ.metrics.compute import compute_all
        from civ.db import connect
        from civ.toy import simulate
        cfg = load_config(args.config)
        if args.mode:
            cfg["toy"]["mode"] = args.mode
        if args.no_plant:
            cfg["toy"]["plant"] = False
        if args.seed is not None:
            cfg["toy"]["seed"] = args.seed
        Path(args.db).parent.mkdir(parents=True, exist_ok=True)
        run_id = simulate(cfg, args.db, args.run_id)
        print(f"run {run_id}")
        if not args.no_metrics:
            conn = connect(args.db)
            print(json.dumps(compute_all(conn, run_id)))
        return 0

    if args.cmd == "metrics":
        from civ.db import connect
        from civ.metrics.everything import compute_everything
        print(json.dumps(compute_everything(connect(args.db), args.run, args.idf)))
        return 0

    if args.cmd == "report":
        from civ.db import connect
        from civ.metrics import pilot
        conn = connect(args.db)
        rep = pilot.report(conn, args.run)
        out = ROOT / "runs" / "review"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{args.run}.md").write_text(pilot.review(conn, args.run))
        (out / f"{args.run}.report.json").write_text(json.dumps(rep, indent=2))
        print(json.dumps(rep, indent=2))
        print(f"review list for a person: runs/review/{args.run}.md")
        return 0

    if args.cmd == "hypotheses":
        from civ.db import connect
        from civ.metrics.everything import evaluate_hypotheses
        result = evaluate_hypotheses(connect(args.db), args.run)
        out = ROOT / "runs" / "review"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{args.run}.hypotheses.json").write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2))
        return 0

    if args.cmd == "instruments":
        from civ.instruments import run_all
        Path(args.db).parent.mkdir(parents=True, exist_ok=True)
        report = run_all(load_config(args.config), args.db)
        print(json.dumps(report, indent=2))
        return 0 if report["pass"] else 1

    if args.cmd == "serve":
        import uvicorn
        from civ.api import create_app
        host = tailscale_ip() if args.host == "tailscale" else args.host
        tls = tls_files(args)
        archives = dict(a.split("=", 1) for a in args.archive)
        app = create_app(args.db, archives=archives)
        if tls:
            print(f"serving HTTPS on {host}:{args.port} with {tls[0]}" + (f"; archives {archives}" if archives else ""))
            uvicorn.run(app, host=host, port=args.port, ssl_certfile=tls[0], ssl_keyfile=tls[1])
        else:
            print(f"serving plain HTTP on {host}:{args.port} (no certificate found; the app will not install)")
            uvicorn.run(app, host=host, port=args.port)
        return 0

    if args.cmd == "run":
        import asyncio
        from civ.orchestrator import plan_chains, run_phase
        cfg = load_config(args.config)
        if cfg["run"]["kind"] != args.phase:
            print(f"config run.kind is {cfg['run']['kind']!r}, not {args.phase!r}", file=sys.stderr)
            return 2
        chains = plan_chains(cfg)
        lives = len(chains) * cfg["schedule"]["generations"]
        costs = []
        if cfg["session"].get("runner", "agent_sdk") == "agent_sdk":
            for p in (ROOT / "runs" / "verify").glob("verify-*.json"):
                c = (json.loads(p.read_text()).get("usage") or {}).get("cost_usd")
                if c:
                    costs.append(c)
        groups = sorted({c[:3] for c in chains})
        print(f"{len(chains)} chains in {len(groups)} groups x {cfg['schedule']['generations']} generations = {lives} lives")
        for g in groups:
            print(f"  {g[0]:3} arm={g[1]:7} toolset={g[2]:9} x {sum(1 for c in chains if c[:3] == g)} chains")
        if costs:
            per = sum(costs) / len(costs)
            print(f"reported cost per life from {len(costs)} verify lives: mean ${per:.4f} (min ${min(costs):.4f}, "
                  f"max ${max(costs):.4f}); estimate ${per * lives:.2f}, ${2 * per * lives:.2f} if lives edit more "
                  f"(USD, notional under Max-plan auth); cap ${cfg['budget']['max_usd']}")
        if args.dry_run:
            return 0
        if args.phase == "main":
            from civ.prereg import check
            problems = check(cfg, Path(args.config).resolve())
            if problems:
                print("refusing to start a main run:\n  " + "\n  ".join(problems), file=sys.stderr)
                return 2
        if cfg["session"].get("runner") == "api":
            import os
            from civ.api_life import load_env_file
            load_env_file(ROOT / ".env")
            if not os.environ.get("ANTHROPIC_API_KEY"):
                print("session.runner is 'api' but no ANTHROPIC_API_KEY was found in the environment "
                      "or in .env", file=sys.stderr)
                return 2
        db = args.db or f"runs/{args.phase}.db"
        Path(db).parent.mkdir(parents=True, exist_ok=True)
        stop_file = f"{db}.stop"
        print(f"to pause at the next generation boundary: touch {stop_file}")
        print(json.dumps(asyncio.run(run_phase(cfg, db, until_generation=args.until_generation,
                                               stop_file=stop_file, chunk_minutes=args.chunk_minutes)),
                         indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
