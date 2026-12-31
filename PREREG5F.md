# One Thought Long: preregistration, run 5f (does an instruction tied to saving one's work make Codex a curator?)

**Status: approved by the investigator on 2026-12-29. The commit that adds this file locks run 5f.**

Run 5f runs on Workstation B: `configs/main5f.yaml`, `runs/main5f.db`. It refuses to start unless this file is
committed and every hash below matches the file on disk (`civ/prereg.py`, `run.prereg: PREREG5F.md`).

## Locked inputs

- config_sha256: `90a9f9f8716c843201a97df5a4b870820d5840cd82862df5490eef8cc704f216` (`configs/main5f.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as before)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as before)

**Lives.** codex-cli 0.177.3, gpt-6.3-astra at effort medium, on the ChatGPT plan, as runs 3C, 4c, 5a and
5e. No `OPENAI_API_KEY` is allowed.

**Analysis.** `nomic-embed-text:latest` (digest `0a109f42…`), run on this machine. The analysis code is
fixed by the commit that adds this file:

- `civ/metrics/hypotheses5f.py`, a new module;
- the helpers it reuses unchanged (fixed by PREREG4, PREREG5 and PREREG5E).

## Why

Two sentences about maintaining the file were added to Codex's system text. Both stopped Codex
starting the file:

| Run | Sentence added | Lives writing, gens 0–9 | Coverage |
|---|---|---|---|
| 5a (permission) | "You may rewrite, shorten, merge or delete anything in it, ..." | 10% | 0.115 |
| 5e (instruction) | "Keep it curated: rewrite, shorten, merge or delete anything in it, ..." | 0% | 0.010 |
| run 3C (no sentence) | | 97% | 0.175 |

The working reading: Codex acts on the immediate request, and it saves into the file only when the
setup suggests the file is where its writing goes. Run 5f ties the instruction to that writing.

## Design

- **Run 5e's design, one change.** The system text for lives with the notes tools reads "Every session
  that receives notes.txt can change it." followed by **"Save what you write in it, making room when
  needed by rewriting, shortening, merging or deleting anything in it, including what earlier sessions
  wrote."** (`tests/test_codex_life.py`). Lives without the tools see the same text as before.
- A at k = 8, 10 chains, 40 generations, run 2's words, 2 at once, one-hour chunks on Workstation B.
  `verify_codex.py` passes.
- **Groups compared:**
  - Run 3C's 10 A chains at k = 8: Codex's own frame (the test).
  - Run 5a (the permission) and run 5e (the instruction to curate): reported.

## Measures and tests

Run 4's measures and tests, unchanged:

- **Coverage (primary):** windowed, W = 10, at generation 39.
- **Rewrite share** and **drift growth.**
- **Permutation bands:** 10,000 samples, two-sided 95%; seed 12.
- **Also reported:** writing shares in generations 0 to 9 and 20 to 39.

**Dry run:** with run 5e standing in for 5f, it took 4 seconds and gave "not supported", as expected.

## Hypothesis

- **P3 (5f). An instruction to save one's own writing, making room by rewriting, turns Codex into a
  curator.**
  - Supported if 5f's coverage is above the band against run 3C; otherwise not supported.
  - Predicted: supported. The instruction now asks for something each life does with its own work,
    and the verify life wrote 9 lines (one life, not evidence).
  - Also reported: the tests against 5a and 5e, rewrite share, drift growth, and early and late
    writing.

## Invalid-run conditions

As PREREG4:

- **Tool validity:** at least 80% of file operations valid; an over-limit refusal is not an error.
- **Frame checks:** no systematic failure.
- **Versions:** the CLI, model and host environment stay constant.
- **Instruments:** they pass at the commit that adds this file.

Usage or capacity errors are rerun, not counted against validity.

## Ethics protocol (spec §13)

As before. `civ report` writes the review list, and `scripts/ethics_triage.py` pre-reads it.

## Budget

400 Codex lives on the ChatGPT plan, about 40 minutes to 3 hours on Workstation B. Lives that write more take
longer: run 3C's A lives at k = 8 took about 6 hours alongside its other cells, and run 4c took 2 h 54 min.
