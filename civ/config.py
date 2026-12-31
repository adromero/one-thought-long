"""Config loading, hashing and seeded word draws."""
from __future__ import annotations

import hashlib
import json
import random
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def git_commit(root: Path = ROOT) -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return out.stdout.strip()


def git_clean(path: str, root: Path = ROOT) -> bool:
    """True if `path` is tracked and has no uncommitted changes."""
    tracked = subprocess.run(
        ["git", "ls-files", "--error-unmatch", path], cwd=root, capture_output=True
    )
    if tracked.returncode != 0:
        return False
    dirty = subprocess.run(["git", "status", "--porcelain", "--", path], cwd=root,
                           capture_output=True, text=True)
    return dirty.stdout.strip() == ""


class WordList:
    def __init__(self, path: str | Path):
        path = Path(path)
        if not path.is_absolute():
            path = ROOT / path
        raw = path.read_bytes()
        self.hash = sha256(raw)
        self.words = [w.strip() for w in raw.decode().splitlines() if w.strip()]
        if len(set(self.words)) != len(self.words):
            raise ValueError(f"{path} contains duplicate words")

    def draw(self, run_id: str, chain_index: int, generation: int, n: int) -> list[str]:
        seed = int(sha256(f"{run_id}|{chain_index}|{generation}")[:16], 16)
        return random.Random(seed).sample(self.words, n)


NULL_WORDS_INDEX = -1


def word_index(config: dict, chain_index: int) -> int:
    """The draw index for a chain's words: its own chain index (run 1), or 0 for every chain when
    `words.shared_across_chains` is set (run 2: identical inputs across chains)."""
    return 0 if config["words"].get("shared_across_chains") else chain_index


def word_key(config: dict, run_id: str) -> str:
    """The key words are drawn under: the run id, or `words.draw_key` to reuse another run's exact
    words (run 3 draws run 2's, `main2-43004d370a`, so every run sees the same words per generation)."""
    return config["words"].get("draw_key") or run_id


def config_hash(config: dict, words_hash: str, commit: str | None) -> str:
    return sha256(canonical({"config": config, "words": words_hash, "git": commit}))


def derive_seed(*parts) -> int:
    return int(sha256("|".join(str(p) for p in parts))[:12], 16)
