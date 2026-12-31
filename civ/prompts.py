"""Builds the exact user prompt a life receives. All text comes from config."""
from __future__ import annotations


TOOLED = ("full", "primitive")


def text_file(path: str, sha256: str) -> str:
    """A config-referenced text, read exactly and checked against its pinned sha256."""
    import hashlib
    from civ.config import ROOT
    text = (ROOT / path).read_text(encoding="utf-8")
    got = hashlib.sha256(text.encode()).hexdigest()
    if got != sha256:
        raise ValueError(f"{path}: sha256 {got} does not match the config's pin {sha256}")
    return text


def system_prompt(config: dict, toolset: str) -> str:
    """The locked system prompt for a life: prompt.system, plus prompt.system_with_tools on its own
    line for lives that have the notes tools (spec §16 item 31: each life is told only what is
    true for it). With prompt.system_prefix_file (pilot 10, the harness swap), that text comes first,
    followed by a blank line."""
    base = config["prompt"]["system"]
    if config["prompt"].get("system_prefix_file"):
        prefix = text_file(config["prompt"]["system_prefix_file"], config["prompt"]["system_prefix_sha256"])
        base = f"{prefix}\n\n{base}" if base else prefix
    extra = config["prompt"].get("system_with_tools")
    if extra and toolset in TOOLED:
        return f"{base}\n{extra}" if base else extra
    return base


def life_prompt(config: dict, words: list[str], rendered_file: str | None, arm: str | None = None) -> str:
    """`arm` overrides config["prompt"]["arm"]; the pilot runs both arms in one run."""
    p = config["prompt"]
    parts = [p["word_separator"].join(words)]
    if (arm or p["arm"]) == "task":
        parts.append(p["task_line"])
    if rendered_file is not None:
        file_block = rendered_file
        if p.get("persistence_line"):
            file_block = f"{file_block}\n{p['persistence_line']}"
        parts.append(file_block)
    return "\n\n".join(parts)
