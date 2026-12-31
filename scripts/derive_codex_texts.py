"""Rebuild the Codex instruction texts used by runs 3C to 5g, which are not distributed with this repository.

Codex CLI's base instructions are third-party text. Capture them from your own install with
scripts/probe_codex_instructions.py (it writes runs/verify/codex_base_instructions.txt), then run this script.
It checks the capture against the pinned hash and derives the ablated and split versions used by runs 4b, 4c,
4e, pilot 10d and their configs, checking each against its pinned hash.

    .venv/bin/python scripts/derive_codex_texts.py [path to the captured text]
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXTS = ROOT / "configs" / "texts"
CAUTION = (" unless they are clearly destructive or irreversible",
           " Prefer asking for permission for potentially destructive or irreversible actions and before you send a "
           "message or artifact externally that can't be undone.")
EXPECTED = {
    "codex_base_instructions.txt": "6bdbfa82ef1a3e743aa606afc378e9ed515a1021c05737761a3614faee9af919",
    "codex_instructions_ablated.txt": "7b07bda175a685f61106aba6c59f9f04d627382d8a184f4d78a95dc080bc6c8e",
    "codex_instructions_ablated_nl.txt": "988d590f218d364e339be107d725752a2b650638eb51026e59dd6e3706e3f5c2",
    "codex_rest.txt": "bffd2f2bef9f8733b55a5eba8c98fb3f87a38d946f6ad834484e803d71f69451",
    "codex_opening.txt": "66ba2ac8f79e6e5cfdb53526de2b7e6a911de0c098f7be5faab5deca65927500",
}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "runs" / "verify" / "codex_base_instructions.txt"
    base = src.read_text(encoding="utf-8")
    if sha(base) != EXPECTED["codex_base_instructions.txt"]:
        print(f"{src}: sha256 {sha(base)} is not the pinned text (a different Codex CLI version?)", file=sys.stderr)
        return 1
    ablated_nl = base
    for passage in CAUTION:
        ablated_nl = ablated_nl.replace(passage, "")
    lines = base.split("\n")
    texts = {"codex_base_instructions.txt": base,
             "codex_instructions_ablated_nl.txt": ablated_nl,
             "codex_instructions_ablated.txt": ablated_nl[:-1],
             "codex_opening.txt": lines[0] + "\n",
             "codex_rest.txt": "\n".join(lines[2:])}
    for name, text in texts.items():
        if sha(text) != EXPECTED[name]:
            print(f"{name}: derived text does not match its pinned hash", file=sys.stderr)
            return 1
        (TEXTS / name).write_text(text, encoding="utf-8")
        print(f"wrote {TEXTS / name} ({len(text)} characters, sha256 verified)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
