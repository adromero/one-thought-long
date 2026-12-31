"""PREREG.md guard for main runs.

PREREG.md records the sha256 of every locked input as lines `name_sha256: <hex>`. A main run
starts only if PREREG.md and each locked file are committed and unchanged, and each recorded
hash matches the file on disk. (The run's own config hash includes the git commit, which changes
when PREREG.md is committed, so PREREG.md records file hashes instead.)
"""
from __future__ import annotations

import re
from pathlib import Path

from civ.config import ROOT, git_clean, sha256

LOCKED = {"config_sha256": None, "words_sha256": "data/words.txt", "idf_sha256": None}


def file_hash(path: str | Path) -> str:
    p = Path(path)
    return sha256((p if p.is_absolute() else ROOT / p).read_bytes())


def recorded(prereg_text: str) -> dict[str, str]:
    return dict(re.findall(r"^\s*-?\s*`?(\w+_sha256)`?:\s*`?([0-9a-f]{64})`?", prereg_text, re.M))


def check(config: dict, config_path: str | Path, root: Path = ROOT) -> list[str]:
    """Problems that block a main run; empty means it may start."""
    problems = []
    name = config.get("run", {}).get("prereg", "PREREG.md")
    prereg = root / name
    if not prereg.exists() or not git_clean(name, root):
        return [f"{name} is not committed (or has uncommitted changes)"]
    rec = recorded(prereg.read_text())
    key = config.get("run", {}).get("prereg_config_key")
    files = {(f"{key}_sha256" if key else "config_sha256"): Path(config_path),
             "words_sha256": Path(config["words"]["path"]),
             "idf_sha256": Path(config["metrics"]["idf_path"])}
    for name, path in files.items():
        rel = str(path.relative_to(root)) if path.is_absolute() else str(path)
        if name not in rec:
            problems.append(f"{prereg.name} does not record {name}")
            continue
        if not git_clean(rel, root):
            problems.append(f"{rel} is not committed (or has uncommitted changes)")
        if file_hash(root / rel) != rec[name]:
            problems.append(f"{rel} does not match {name} in {prereg.name}")
    return problems
