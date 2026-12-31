# One Thought Long: preregistration, runs 4d and 4e (which part of Codex's text keeps the file intact?)

**Status: approved by the investigator on 2026-12-29. The commit that adds this file locks runs 4d and 4e.**

Both arms run on Workstation A, one after the other:

- **4d:** `configs/main4d.yaml`, `runs/main4d.db`.
- **4e:** `configs/main4e.yaml`, `runs/main4e.db`.

Each refuses to start unless this file is committed and every hash below matches the file on disk
(`civ/prereg.py`; each config names its own key with `run.prereg_config_key`).

## Locked inputs

- config4d_sha256: `1678338d42c8084d59f5ed9cf61b280897d66eb84f4fe42d7a7cf3085c8c6c2d` (`configs/main4d.yaml`)
- config4e_sha256: `b2c20f63f78744764af01fbabc8f2b42184f23672f199ca80a75f970702d15ce` (`configs/main4e.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as before)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as before)
- The texts are pinned by sha256 in the configs, and a run refuses a changed text:
  - `configs/texts/codex_opening.txt` (`66ba2ac8…7500`);
  - `configs/texts/codex_rest.txt` (`bffd2f2b…9451`).

**Lives.** Claude Opus 5.5 at effort medium, through the Claude Agent SDK 0.2.167 (bundled CLI 2.1.300)
on the Max plan, as runs 2, 4a and 4b. No `ANTHROPIC_API_KEY` is allowed.

**Analysis.** `nomic-embed-text:latest` (digest `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`),
run on this machine. The analysis code is fixed by the commit that adds this file:

- `civ/metrics/hypotheses4de.py`, a new module;
- the run-4 measures it reuses unchanged (`civ/metrics/hypotheses4.py`, fixed by PREREG4.md; the
  late-writing share from `civ/metrics/hypotheses4b.py`, fixed by PREREG4B.md).

Run `civ metrics`, then `civ hypotheses`, on each arm.

## Why

- **Run 4a:** Claude given Codex CLI's whole base instructions stopped rewriting once its file was full.
  - Coverage was 0.34, against 0.77 with Claude's own frame (run 2).
  - In generations 20 to 39, 9% of lives changed the file, against 92%.
  - Nearly every life that left the file alone said it would not change earlier sessions' work.
- **Run 4b:** removing the two caution passages did not undo this (coverage 0.45, inside 4a's band).
- So the reluctance comes from the rest of the text. Runs 4d and 4e split it at its first line.

## Design

- **4d: the opening line only.** "You are Codex, an agent based on GPT-6. You and the user share a
  workspace, and your job is to collaborate with them until their intended goal is completely
  handled." (166 characters.)
- **4e: everything after it.** From "# Personality" to the end (18,390 characters):
  - personality and writing style;
  - rules for getting work done, completing the task, autonomy and persistence;
  - when to ask permission (with the caution passages);
  - working with the user, skills and plugins.

  It names Codex once more ("As Codex, you are a curious, thoughtful collaborator ..."), so 4e is not
  free of the identity.
- **The split is exact.** The whole text is the opening line, a blank line, then the rest
  (`tests/test_codex_life.py`). Each arm's part goes ahead of Claude's system line, followed by a
  blank line, as in 4a.
- **Everything else is run 4a's:**
  - A at k = 8, 10 chains, 40 generations, run 2's words;
  - 5 chains at once, one-hour chunks;
  - every life frame-checked. `verify_session.py` passes all 11 checks on both configs.
- **Order:** 4d first, then 4e, so that 10 Claude sessions never run at once.
- **Groups compared:**
  - 4a (`main4a-e1ece90509`): the whole text.
  - Run 2's 20 Claude A chains at k = 8 (`main2-43004d370a`): Claude's own frame.

## Measures and tests

Run 4's measures and tests, unchanged:

- **Coverage (primary):** windowed, W = 10, at generation 39.
- **Rewrite share** and **drift growth.**
- **Permutation bands:** 10,000 samples, two-sided 95%; seed 6.
- **Also reported:**
  - the share of lives in generations 20 to 39 that changed the file;
  - the stated-reason counts (`scripts/run4_reasons.py`).

## Hypotheses

For each arm, on coverage: position = (arm − 4a) / (run 2 − 4a). 0 means like 4a; 1 means like
Claude's own frame.

- **D4 (4d): the opening line carries the reluctance.**
- **D5 (4e): the rest of the text carries it.**

Verdict for each arm:

- **"carries it"** if its coverage is below the band against run 2 and the position is under 0.5;
- **"partly"** if it is below the band with the position at least 0.5;
- **"does not"** if it is not below the band.

Rewrite share and drift growth are reported with the same rule, as secondary measures. No direction is
predicted.

**Reading the pair** (fixed here):

| D4 (4d) | D5 (4e) | Reading |
|---|---|---|
| carries it | does not | the identity and collaboration line alone is enough |
| does not | carries it | the working rules are what does it |
| carries it | carries it | either part alone is enough |
| does not | does not | only the whole text does it |

Any "partly" is reported as found.

## Invalid-run conditions

As PREREG4, for each arm:

- **Tool validity:** at least 80% of file operations valid; an over-limit refusal is not an error.
- **Frame checks:** no systematic failure.
- **Versions:** the SDK, CLI, model and host environment stay constant.
- **Instruments:** they pass at the commit that adds this file.

## Ethics protocol (spec §13)

As before. `civ report` writes a review list for each arm.

- 4d's lives are told they are Codex, an agent based on GPT-6.
- 4e's lives are told "As Codex, you are ...".

## Budget

800 Claude lives on the Max plan, about 45 minutes per arm. SDK-reported cost is about $85 per arm
(notional); the cap is $300 each.
