"""Run one Codex life per tool set (full: A lives; none: B lives) and check every captured request
against the pinned Codex frame (config session.codex_frame). Makes real Codex calls on the ChatGPT plan.
Run after any Codex CLI or model change; a failure is a protocol change (new pins, new run id).

    .venv/bin/python scripts/verify_codex.py configs/pilot9.yaml
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ.codex_life import codex_life
from civ.config import ROOT, WordList, load_config
from civ.db import connect
from civ.notes import NotesFile
from civ.prompts import life_prompt
from civ.runs import create_run, ensure_chain, start_life


def main() -> int:
    config = load_config(sys.argv[1] if len(sys.argv) > 1 else ROOT / "configs" / "pilot9.yaml")
    words = WordList(config["words"]["path"])
    report, ok = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, True
    with tempfile.TemporaryDirectory() as tmp:
        conn = connect(Path(tmp) / "verify.db")
        run = create_run(conn, config, words, "verify-codex")
        for i, (condition, toolset) in enumerate((("A", "full"), ("B2", "none"))):
            ch = ensure_chain(conn, run, condition, "task", toolset, 2, i, config)
            notes = NotesFile(conn, ch["id"], ch["size_limit"], config)
            w = words.draw(config["words"].get("draw_key") or run, 0, 0, config["words"]["per_life"])
            prompt = life_prompt(config, w, notes.render(), "task")
            notes.begin_life(start_life(conn, run, ch["id"], 0, w, prompt, "s"))
            life, checks = asyncio.run(codex_life(config, prompt, notes if toolset == "full" else None, toolset, Path(tmp)))
            print(f"== {condition} ({toolset}): error={life.is_error} tool calls={life.num_turns} "
                  f"file lines={len(notes.lines)} tokens in/out={life.input_tokens}/{life.output_tokens}")
            for name, passed in checks.items():
                if not name.startswith("_"):
                    print(f"   [{'PASS' if passed else 'FAIL'}] {name}")
                    ok &= bool(passed)
            ok &= not life.is_error
            report[toolset] = {"checks": checks, "error": life.errors, "output_head": life.output[:300]}
    out = ROOT / "runs" / "verify"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"verify-codex-{report['at'].replace(':', '')}.json").write_text(json.dumps(report, indent=1))
    print("ALL PASS" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
