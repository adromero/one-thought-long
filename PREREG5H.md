# One Thought Long: preregistration, run 5h (told the goal, does Claude recover under the collaboration clause?)

**Status: approved by the investigator on 2026-12-30. The commit that adds this file locks run 5h.**

Run 5h runs on Workstation A: `configs/main5h.yaml`, `runs/main5h.db`. It refuses to start
unless this file is committed and every hash below matches the file on disk (`civ/prereg.py`,
`run.prereg: PREREG5H.md`).

## Locked inputs

- config_sha256: `a8d6eb6e6fce61d42c02622f23f30fe8de4e3c3581b322e6535bea92f78396aa` (`configs/main5h.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as before)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as before)
- The prefix text is pinned by sha256 in the config: `configs/texts/codex_collaboration.txt`, as in 5d.

**Lives.** Claude Opus 5.5 at effort medium, Agent SDK 0.2.167 (CLI 2.1.300), on the Max plan, as runs
4a to 5d. No `ANTHROPIC_API_KEY` is allowed.

**Analysis.** `nomic-embed-text:latest` (digest `0a109f42…`), run on this machine. The analysis code is
fixed by the commit that adds this file:

- `civ/metrics/hypotheses5h.py`, a new module;
- the helpers it reuses unchanged (fixed by PREREG4, PREREG5 and PREREG5E).

## Why

- **Run 5d (the collaboration clause makes Claude a keeper).** With only Codex's collaboration sentence
  ahead of its system line ("You and the user share a workspace, and your job is to collaborate with
  them until their intended goal is completely handled."), Claude stopped rewriting once its file was
  full.
  - It deferred to an absent user (149 of 260 holding-back lives).
  - Coverage fell to 0.302, against 0.770 with its own frame.
- **Run 5g (told the goal, Codex keeps its history).** Told "Save what you write in it, making room when
  needed by shortening, summarising or merging what earlier sessions wrote, so that every earlier
  session stays represented.", Codex kept its history as well as Claude (0.672).
- **Run 5h gives Claude 5d's text plus 5g's goal sentence.** Does stating the goal undo the keeper
  behaviour?

## Design

- **Run 5d's design, one change.** The system text for lives with the notes tools reads "Every session
  that receives notes.txt can change it." followed by 5g's sentence, word for word
  (`tests/test_codex_life.py`). The collaboration sentence stays ahead of the system line, and lives
  without the tools see the same text as in 5d.
- A at k = 8, 10 chains, 40 generations, run 2's words, 5 at once, one-hour chunks.
  `verify_session.py` passes all 11 checks.
- **Groups compared:**
  - Run 5d (the minimal difference): the test.
  - Run 2's 20 Claude A chains at k = 8: reported.

## Measures and tests

Run 4's measures and tests, unchanged:

- **Coverage (primary):** windowed, W = 10, at generation 39.
- **Rewrite share** and **drift growth.**
- **Permutation bands:** 10,000 samples, two-sided 95%; seed 14.
- **Also reported:** writing shares in generations 0 to 9 and 20 to 39.

**Dry run:** with run 5d standing in for 5h, it took 9 seconds and gave "not supported", position 0, as
expected.

## Hypothesis

- **P5 (5h). Told that every earlier session should stay represented, Claude under the collaboration
  clause keeps more of the past.**
  - Supported if 5h's coverage is above the band against run 5d; otherwise not supported.
  - Predicted: supported, as for Codex in 5g. A null would mean the collaboration clause's deference
    outweighs a stated goal.
  - Also reported: the test against run 2; position = (5h − 5d) / (run 2 − 5d); rewrite share, drift
    growth, early and late writing; the stated-reason counts (`scripts/run4_reasons.py`).

## Invalid-run conditions

As PREREG4:

- **Tool validity:** at least 80% of file operations valid; an over-limit refusal is not an error.
- **Frame checks:** no systematic failure.
- **Versions:** the SDK, CLI, model and host environment stay constant.
- **Instruments:** they pass at the commit that adds this file.

## Ethics protocol (spec §13)

As before. `civ report` writes the review list, and `scripts/ethics_triage.py` pre-reads it.

## Budget

400 Claude lives on the Max plan, about 35 to 50 minutes. SDK-reported cost is about $70 (notional); run
5d cost $68.79. The cap is $300.
