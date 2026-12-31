# One Thought Long: preregistration, run 5e (does an imperative to curate make Codex a curator?)

**Status: approved by the investigator on 2026-12-29. The commit that adds this file locks run 5e.**

Run 5e runs on Workstation B: `configs/main5e.yaml`, `runs/main5e.db`. It refuses to start unless this file is
committed and every hash below matches the file on disk (`civ/prereg.py`, `run.prereg: PREREG5E.md`).

## Locked inputs

- config_sha256: `55fb947975d4ccf128768ee1e2eb5c189ad6ab79c2dfcf84cacb48122992dbb1` (`configs/main5e.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as before)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as before)

**Lives.** codex-cli 0.177.3, gpt-6.3-astra at effort medium, on the ChatGPT plan, as runs 3C, 4c and 5a.
No `OPENAI_API_KEY` is allowed.

**Analysis.** `nomic-embed-text:latest` (digest `0a109f42…`), run on this machine. The analysis code is
fixed by the commit that adds this file:

- `civ/metrics/hypotheses5e.py`, a new module;
- the run-4 measures and run-5 helpers it reuses unchanged (fixed by PREREG4.md and PREREG5.md).

## Why

- **Codex waits to be asked.** At generation 38 of runs 3C and 4c, the words "prune, please" made every
  Codex chain prune its file (exploratory).
- **A permission did not act as a request.** In run 5a, "You may rewrite, shorten, merge or delete
  anything in it, including what earlier sessions wrote." was added to the system text.
  - Codex left the file empty for about 15 generations: 10% of lives wrote in generations 0 to 9,
    against 97% in run 3C.
  - It kept less: coverage 0.115 against 0.175.
- **Run 5e asks whether the same sentence as an instruction does act as one.**

## Design

- **Run 5a's design, one change.** The system text for lives with the notes tools reads "Every session
  that receives notes.txt can change it." followed by **"Keep it curated: rewrite, shorten, merge or
  delete anything in it, including what earlier sessions wrote."** In 5a the sentence began "You may"
  (`tests/test_codex_life.py`). Lives without the tools see the same text as before.
- A at k = 8, 10 chains, 40 generations, run 2's words, 2 at once, one-hour chunks on Workstation B.
  `verify_codex.py` passes.
- **Groups compared:**
  - Run 3C's 10 A chains at k = 8 (`main3c-00cdacc8c1`): Codex's own frame.
  - Run 5a's 10 chains (`main5a-e03efd558c`): the permission.

## Measures and tests

Run 4's measures and tests, unchanged:

- **Coverage (primary):** windowed, W = 10, at generation 39.
- **Rewrite share** and **drift growth.**
- **Permutation bands:** 10,000 samples, two-sided 95%; seed 11.
- **Also reported:** the share of lives writing in generations 0 to 9 and in 20 to 39.

**Dry run:** with run 5a standing in for 5e, it took 3 seconds and gave "not supported", as expected. 5a's
early writing share came out at 0.10, against run 3C's 0.97.

## Hypothesis

- **P2 (5e). An imperative to curate turns Codex into a curator.**
  - Supported if 5e's coverage is above the band against run 3C; otherwise not supported.
  - No direction is predicted: Codex acts on requests (the "prune" finding), but run 5a showed that an
    added sentence can also make it treat the file as optional.
  - Also reported: the same tests against run 5a, rewrite share, drift growth, and early and late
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

400 Codex lives on the ChatGPT plan, about 1.5 to 3 hours on Workstation B (run 5a took 1 h 28 min).
