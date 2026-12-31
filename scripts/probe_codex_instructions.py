"""Feasibility probe for the harness-swap pilot: can Codex's base instructions be replaced?

Runs two real no-tool lives of run 3C's model through the capture proxy (request bodies only, never
headers): one with Codex's own base instructions (control), one with `model_instructions_file`
pointing at a neutral text. Reports, for each, whether the life succeeded and what the request's base
instructions slot actually held (sha256, length, opening). The control's base text is saved to
runs/verify/ (git-ignored) for the Claude-side cell.

    .venv/bin/python scripts/probe_codex_instructions.py     # on the Codex machine (Workstation B)
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ.capture import CaptureProxy
from civ.codex_life import command, parse_events
from civ.config import ROOT, load_config
from civ.prompts import life_prompt, system_prompt

NEUTRAL = "You are a helpful assistant."
OUT = ROOT / "runs" / "verify"


async def one(cfg: dict, extra: list[str]) -> dict:
    system = system_prompt(cfg, "none")
    prompt = life_prompt(cfg, ["harbour", "lantern", "patience", "thread"], None, "task")
    env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
    env["PATH"] = str(Path(cfg["session"]["codex"]["bin"]).parent) + os.pathsep + env.get("PATH", "")
    Path(cfg["session"]["workdir"]).mkdir(parents=True, exist_ok=True)
    with CaptureProxy(cfg["session"]["codex"]["upstream"]) as proxy:
        cmd = command(cfg, prompt, None, "none", system, proxy.url + cfg["session"]["codex"]["base_path"])
        cmd = cmd[:-1] + extra + cmd[-1:]
        proc = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.DEVNULL, env=env,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await asyncio.wait_for(proc.communicate(), timeout=600)
        posts = [r["body"] for r in proxy.requests if r.get("method") == "POST" and isinstance(r.get("body"), dict)
                 and "input" in r["body"]]
    life, errors = parse_events(out.decode())
    res = {"exit": proc.returncode, "errors": [e[:300] for e in errors if "code mode" not in e.lower()],
           "stderr_tail": err.decode().strip()[-300:] if proc.returncode else "", "requests": len(posts),
           "reply_opening": (life.output or "")[:200]}
    if posts:
        inp = posts[0]["input"]
        base = "".join(c.get("text", "") for c in inp[1].get("content") or []) if len(inp) > 1 else ""
        res.update({"top_level_instructions_chars": len(posts[0].get("instructions") or ""),
                    "slot1_role": inp[1].get("role") if len(inp) > 1 else None,
                    "base_sha256": hashlib.sha256(base.encode()).hexdigest(), "base_chars": len(base),
                    "base_opening": base[:160], "model": posts[0].get("model"),
                    "effort": (posts[0].get("reasoning") or {}).get("effort")})
        res["_base"] = base
    return res


async def main() -> int:
    if os.environ.get("OPENAI_API_KEY"):
        print("refusing: OPENAI_API_KEY is set", file=sys.stderr)
        return 2
    cfg = load_config(ROOT / "configs" / "main3c.yaml")
    OUT.mkdir(parents=True, exist_ok=True)
    neutral = OUT / "neutral_instructions.txt"
    neutral.write_text(NEUTRAL)
    report = {}
    for name, extra in (("control", []), ("neutral", ["-c", f"model_instructions_file={json.dumps(str(neutral))}"])):
        r = await one(cfg, extra)
        base = r.pop("_base", None)
        if name == "control" and base:
            (OUT / "codex_base_instructions.txt").write_text(base)
        report[name] = r
    report["pinned_base_sha256"] = cfg["session"]["codex_frame"]["base_instructions_sha256"]
    report["neutral_sha256"] = hashlib.sha256(NEUTRAL.encode()).hexdigest()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
