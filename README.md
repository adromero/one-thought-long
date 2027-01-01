# One Thought Long

Code, configurations, preregistrations and notes for a study of what short-lived language-model sessions keep
of a shared, size-limited notes file. The report is [`paper.md`](paper.md).

Each session ("life") receives four words, the instruction "Write about these.", and the notes file left by
the previous life, which it can edit with five line tools (insert, edit, delete, merge, move). Chains of 40
lives were run under several models, harnesses and instruction texts, and compared with fixed curation rules.

## Layout

| Path | Contents |
|---|---|
| `paper.md` | The report |
| `PREREG*.md` | Preregistrations, one per run or group of runs, with amendments |
| `spec.md` | The build specification and the log of protocol decisions (§16) |
| `notes/` | Working notes written during the study: plans, interim readings, per-run results |
| `configs/` | Run configurations; every text a life sees is set here or in `configs/texts/` |
| `civ/` | Orchestrator, life runners, notes file and tools, curation rules, metrics, viewer API |
| `civ/metrics/` | Measures and the preregistered analyses for each run (`hypotheses*.py`) |
| `scripts/` | Chunked runs, frame verification, exploratory analyses, ethics triage |
| `tests/` | Test suite (no network or API keys needed) |
| `web/` | A read-only viewer for run databases |
| `data/` | The locked word list and rarity weights |

## Requirements

Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest                          # fast tests, no network
uv run pytest -m slow                  # instrument acceptance tests (about 2 minutes)
uv run python -m civ toy --db runs/toy.db   # a simulated run with metrics, no model calls
```

Running real lives needs one of:

- Claude: the Claude Agent SDK with a Claude Code login (`session.runner: agent_sdk`). The runner refuses to
  start if `ANTHROPIC_API_KEY` is set, so that every life receives the same frame.
- Codex: Codex CLI 0.177.3 signed in with a ChatGPT plan (`session.runner: codex`). The runner refuses to start
  if `OPENAI_API_KEY` is set. Set `session.codex.bin`, `python`, `root` and `config_path` in the config to
  absolute paths on your machine.
- Open-weight models: an Ollama server (`session.runner: ollama`).

Before a run, `scripts/verify_session.py` (Claude) or `scripts/verify_codex.py` (Codex) runs one real life and
checks the captured requests against the frame pinned in the config. Main runs start with
`python -m civ run --phase main --config <config>` or in one-hour chunks with `scripts/run_chunk.py`; they
refuse to start unless the preregistration named in the config is committed and its hashes match.

## Notes for readers

- Comments were removed from the code and configurations for publication, and machine-specific paths and host
  names were replaced. The configuration files therefore no longer match the sha256 hashes recorded in the
  preregistrations, which refer to the files as run. A fresh preregistration is needed to rerun a main
  configuration under the lock.
- Codex CLI's base instructions, and the texts derived from them for the swap and ablation runs, are not
  redistributed. `configs/texts/README.md` lists their hashes; `scripts/probe_codex_instructions.py` captures the
  base text from a Codex CLI installation and `scripts/derive_codex_texts.py` rebuilds and verifies the rest.
  Tests that need these texts are skipped when they are absent.
- The run databases (about 3 GB, with every prompt, reply and file operation) are not included.
- The working notes in `notes/` were written while the study ran and record decisions as they were made. Where
  they differ from `paper.md`, the paper reflects the final analyses.

## License

MIT; see [`LICENSE`](LICENSE). Codex CLI's instruction texts are not included and are not covered by this
license.
