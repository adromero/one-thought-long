# One Thought Long: preregistration, run 5g (can Codex compress when asked to keep every session represented?)

**Status: approved by the investigator on 2026-12-30. The commit that adds this file locks run 5g.**

Run 5g runs on Workstation B: `configs/main5g.yaml`, `runs/main5g.db`. It refuses to start unless this file is
committed and every hash below matches the file on disk (`civ/prereg.py`, `run.prereg: PREREG5G.md`).

## Locked inputs

- config_sha256: `3caa48aa66f725bc84dc8e3822bb660fa7ef89de14672ea9ad22d0ae9abea07f` (`configs/main5g.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as before)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as before)

**Lives.** codex-cli 0.177.3, gpt-6.3-astra at effort medium, on the ChatGPT plan, as runs 3C and 4c to
5f. No `OPENAI_API_KEY` is allowed.

**Analysis.** `nomic-embed-text:latest` (digest `0a109f42…`), run on this machine. The analysis code is
fixed by the commit that adds this file:

- `civ/metrics/hypotheses5g.py`, a new module;
- the helpers it reuses unchanged (fixed by PREREG4, PREREG5 and PREREG5E).

## Why

- **Run 5f told Codex to save its writing in the file**, "making room when needed by rewriting,
  shortening, merging or deleting anything in it, including what earlier sessions wrote".
  - Every life wrote, and rewrite share nearly tripled.
  - But Codex made room by dropping older pieces. Coverage was 0.145 against run 3C's 0.175, and it
    kept 30% of the drawn words, against Claude's 81% (exploratory).
- **Claude, with its own frame, compresses every past life into a summary or catalogue line** (coverage
  0.77).
- **Run 5g asks Codex to compress**, to see whether compressing is the model's or the instruction's.

## Design

- **Run 5f's design, one change.** The system text for lives with the notes tools reads "Every session
  that receives notes.txt can change it." followed by **"Save what you write in it, making room when
  needed by shortening, summarising or merging what earlier sessions wrote, so that every earlier
  session stays represented."**
  - 5f's clause was "making room when needed by rewriting, shortening, merging or deleting anything in
    it, including what earlier sessions wrote." (`tests/test_codex_life.py`)
  - Lives without the tools see the same text as before.
- A at k = 8, 10 chains, 40 generations, run 2's words, 2 at once, one-hour chunks on Workstation B.
  `verify_codex.py` passes.
- **Groups compared:**
  - Run 5f (the minimal difference): the test.
  - Run 3C (Codex's own frame) and run 2's 20 Claude A chains at k = 8: reported.

## Measures and tests

Run 4's measures and tests, unchanged:

- **Coverage (primary):** windowed, W = 10, at generation 39.
- **Rewrite share** and **drift growth.**
- **Permutation bands:** 10,000 samples, two-sided 95%; seed 13.
- **Also reported:** writing shares in generations 0 to 9 and 20 to 39.

**Dry run:** with run 5f standing in for 5g, it took 10 seconds and gave "not supported", position 0, as
expected.

## Hypothesis

- **P4 (5g). Asked to keep every earlier session represented, Codex compresses and keeps more of the
  past.**
  - Supported if 5g's coverage is above the band against run 5f; otherwise not supported.
  - Predicted: supported. The instruction asks for the outcome that coverage measures, so a null
    would say Codex cannot or will not compress, even when asked.
  - Also reported:
    - the tests against run 3C and run 2;
    - position = (5g − 5f) / (run 2 − 5f), how far Codex closes the gap to Claude;
    - rewrite share, drift growth, and early and late writing.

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

400 Codex lives on the ChatGPT plan, about 2.5 to 3 hours on Workstation B (run 5f took 2 h 35 min).
