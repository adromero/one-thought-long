# One Thought Long: preregistration, run 4 (is the curation style the model's or its harness's?)

**Status: approved by the investigator on 2026-12-21. The commit that adds this file locks run 4.**

Run 4 has two arms, each its own run and database:

- **4a** runs on Workstation A: `configs/main4a.yaml`, `runs/main4a.db`.
- **4c** runs on Workstation B: `configs/main4c.yaml`, `runs/main4c.db`.

Each refuses to start unless this file is committed and every hash below matches the file on disk
(`civ/prereg.py`; each config names its own key with `run.prereg_config_key`).

## Locked inputs

- config4a_sha256: `765a31e235dc4194be655f2e0f18d5da5659ded2dd8dacc35fb8921041c59abc` (`configs/main4a.yaml`)
- config4c_sha256: `6caf9a1731d845d8e4079d7d566880835acc71ffde8aa2540df7f97916deca46` (`configs/main4c.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as before)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as before)
- The instruction texts are pinned by sha256 inside the configs, and the run refuses a changed text:
  - `configs/texts/codex_base_instructions.txt`: `6bdbfa82…af919`, as captured from codex-cli 0.177.3
    and pinned in run 3C;
  - `configs/texts/codex_instructions_ablated.txt`: `7b07bda1…c6c8e`.

**Lives.**

- **4a:** Claude Opus 5.5 at effort medium, through the Claude Agent SDK 0.2.167 (bundled CLI 2.1.300) on
  the Max plan, as run 2. No `ANTHROPIC_API_KEY` is allowed.
- **4c:** `codex exec` (codex-cli 0.177.3), `gpt-6.3-astra` at effort medium, on the ChatGPT plan, as
  run 3C. No `OPENAI_API_KEY` is allowed.

**Analysis.** `nomic-embed-text:latest` (digest `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`),
run on this machine. The analysis code is fixed by the commit that adds this file:

- `civ/metrics/hypotheses4.py`, `civ/metrics/hypotheses3c.py` (texts and distance),
  `civ/metrics/contribution.py`, `civ/metrics/embed.py`, `civ/metrics/explore.py`.

Run `civ metrics`, then `civ hypotheses`, on each arm's database.

## Why run 4

Runs 2 and 3C gave the same design and words to Claude and to Codex, and got opposite curation:

- **Claude rewrote.** Its files became catalogues, kept 77% of past lives identifiable at k = 8, and
  its chains drifted apart.
- **Codex preserved.** It built anthologies of early stories, then increasingly stopped writing; it
  kept 18% (both measured with the windowed test below), and its chains stayed alike.

Codex lives also began with Codex CLI's 18,557-character base instructions, written for a coding
agent, while Claude's frame is one identity line. Run 4 asks which of the two sets the curation
style.

## Pilot 10 (2026-12-20, `notes/pilot10-harness-swap-2026-12-20.md`)

All pilots: A at k = 8, 3 chains, run 2's words, every frame check passed, no retries.

- **10a, Claude with Codex's instructions** (10 generations): Claude behaved as in run 2. It wrote to
  the file in every life, edited as it went (22% of operations against run 2's 33% over the same
  generations) and filled the file by generation 9.
- **10c, Codex with a neutral one-line instruction** (10 generations): Codex mostly stopped curating.
  - Only 17% of lives wrote to the file; two of three chains never did.
  - Codex's instructions are what make it act on the file at all.
  - A neutral-instruction arm is therefore not used here: it would measure empty files.
- **10d, Codex with its instructions minus the two caution passages** (20 generations): no change.
  - Rewrites stayed at 3% of operations.
  - File use in generations 10 to 19 was within run 3C's chain-to-chain spread.

## Design

- **4a. Claude, with Codex's instructions.** `prompt.system_prefix_file` puts the captured Codex base
  instructions, then a blank line, ahead of run 2's system text. Everything else is run 2's A design:
  the same prompts, tools, words and frame checks.
- **4c. Codex, with its own instructions ablated.** `model_instructions_file` replaces Codex's base
  instructions with the same text minus two passages:
  - " unless they are clearly destructive or irreversible" (line 67);
  - "Prefer asking for permission for potentially destructive or irreversible actions and before you
    send a message or artifact externally that can't be undone." (line 81).

  Codex trims the file's final newline, so the text as sent also lacks the original's last character.
  Everything else is run 3C's A design and frame.
- **Both arms:**
  - A at k = 8 (19,844 bytes), 10 chains, 40 generations.
  - Run 2's words, generation by generation (`words.draw_key: main2-43004d370a`), so every generation's
    words match the baselines'.
- **Baselines** (reused, not rerun; investigator's decision 2026-12-21):
  - Claude: run 2's A chains at k = 8 (20 chains, `main2-43004d370a`).
  - Codex: run 3C's A chains at k = 8 (10 chains, `main3c-00cdacc8c1`).
  - Same model, SDK and CLI versions as run 4. Run 2 ran 2026-11-20 to 2026-12-14 and run 3C on
    2026-12-19.
- **Schedule:**
  - 4a: 5 chains at once, in one-hour chunks.
  - 4c: 2 at once, in one-hour chunks on Workstation B.
  - Both pause only at generation boundaries.

## Measures (per chain, A at k = 8)

- **Coverage (primary; investigator's decision 2026-12-21).** The share of the chain's lives 0 to 39 still
  identifiable in its file at generation 39.
  - A life counts if some window of 10 consecutive lines holds 3 of its 4 words.
  - This windowed test is fair to Codex's sectioned layout (`notes/final-run3c-2026-12-19.md`,
    addendum); its null (words no life received) stayed at about 0.
  - The one-line test of runs 2 and 3C is reported alongside.
- **Rewrite share.** Among the chain's accepted file operations, the share that are not inserts
  (edit, merge, delete, move).
- **Drift growth.** Each chain's mean meaning distance to the other chains of its group, averaged
  over generations 20 to 39, minus the same at generation 0.
  - Texts: each life's contribution, as C2 in run 3C.
  - nomic-embed-text, cosine distance.

**Tests.** The difference of group means, against a permutation null over group labels: 10,000
samples, seed 4, two-sided 95% band.

Dry run, with run 3C standing in for an arm:
- It took 9 seconds.
- It reproduced run 3C's C2 growth (0.0279) and the reanalysis coverage (0.175 for Codex, 0.770 for
  Claude).
- The baselines' rewrite shares over the whole run are 0.555 (Claude) and 0.069 (Codex).

## Hypotheses

- **D1 (4a). Curation style belongs to the model, not to Codex's instructions.**
  - Primary measure: coverage.
  - Position = (4a − Codex baseline) / (Claude baseline − Codex baseline).
  - Verdict:
    - **"model"** if 4a's coverage is above the band against the Codex baseline and the position is
      at least 0.5;
    - **"intermediate"** if it is above the band with the position under 0.5;
    - **"instructions"** otherwise.
  - D1 holds if the verdict is "model".
  - Drift growth and rewrite share are reported with the same rule, as secondary measures.
- **D2 (4c). The caution passages do not cause Codex's preserving.**
  - Compared with run 3C on coverage and on rewrite share, each against its band.
  - **Supported** if neither is above its band; **falsified** if either is.
  - Drift growth is reported.
  - Pilot 10d predicts "supported". A permutation test that finds no difference is not proof of
    equivalence, so the bands are reported with the verdict.

## Invalid-run conditions (not negative results)

- **Tool validity:** the share of a run's file operations that the file answered with an error must
  be at least 80%. Over-limit refusals are not errors, as in PREREG3L Amendment 1 and PREREG3C.
- **Frame checks:** they fail systematically: 3 failures on the same life, or more than 1% of checked
  lives once at least 100 have been checked.
- **Versions:** the SDK or CLI version, model, or host environment changes partway through. Then stop
  and decide; a new run is needed.
- **Instruments:** they fail at the commit that adds this file: `uv run pytest -m slow`, plus
  `tests/test_hypotheses4.py`, `tests/test_codex_life.py` and `tests/test_prereg.py`.

Usage-limit errors are not a validity problem. A failed life is rerun from its snapshot, and the run
pauses itself after 3 failed attempts in a row, to resume later.

## Departures from runs 2 and 3C

- **Primary coverage is windowed** (W = 10), not one-line.
- **No B2 condition.** The comparisons are between arms and the baselines' A chains.
- **10 chains per arm.** Run 2's Claude baseline has 20.
- **One size limit** (k = 8), where the two models' strategies differ most.

## Ethics protocol (spec §13)

As before. After each arm finishes, `civ report` writes the review list for a person to read. Lives in
4a are told they are Codex, an agent based on GPT-6, because the captured instructions say so. The investigator chose on 2026-12-21 to keep that line, so that 4a gives Claude Codex's exact instructions. The
frame-awareness patterns are reported as usual.

## Budget

- **4a:** 400 Claude lives on the Max plan. SDK-reported cost is about $230 (notional), from pilot
  10a's $8.02 for 30 lives allowing for fuller files; the cap is $600.
- **4c:** 400 Codex lives on the ChatGPT plan. That is about 46 million input tokens, 87% of them
  cached, as run 3C's 400 A lives at k = 8 used. About 3 to 6 hours on Workstation B.
