# One Thought Long: preregistration, run 4b (do Codex's caution passages stop Claude?)

**Status: approved by the investigator on 2026-12-22. The commit that adds this file locks run 4b.**

Run 4b runs on Workstation A: `configs/main4b.yaml`, `runs/main4b.db`. It refuses to start
unless this file is committed and every hash below matches the file on disk (`civ/prereg.py`,
`run.prereg: PREREG4B.md`).

## Locked inputs

- config_sha256: `e13357d21be29c604de6395a4b233bdb4937f83956d73134290395d0520d8126` (`configs/main4b.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as before)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as before)
- The instruction text is pinned by sha256 in the config, and the run refuses a changed text:
  `configs/texts/codex_instructions_ablated_nl.txt` (`988d590f…5e2`).

**Lives.** Claude Opus 5.5 at effort medium, through the Claude Agent SDK 0.2.167 (bundled CLI 2.1.300)
on the Max plan, as runs 2 and 4a. No `ANTHROPIC_API_KEY` is allowed.

**Analysis.** `nomic-embed-text:latest` (digest `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`),
run on this machine. The analysis code is fixed by the commit that adds this file:

- `civ/metrics/hypotheses4b.py`, a new module;
- the run-4 measures it reuses unchanged from `civ/metrics/hypotheses4.py` (fixed by PREREG4.md), and
  their dependencies.

Run `civ metrics`, then `civ hypotheses`.

## Why run 4b

In run 4a, Claude given Codex CLI's base instructions stopped writing once its file was full:

- In generations 20 to 39, 9% of lives changed the file, against 92% in run 2.
- Coverage was 0.34 against 0.77.
- 253 of its 262 non-writing lives in generations 10 to 39 said they would not shorten or delete
  earlier sessions' work to make room.

Run 4c removed two caution passages from Codex's own text and found no change in Codex. Run 4b removes
the same two passages from the text Claude gets, to see whether they are what stop Claude.

## Design

- **Run 4a's design, one change.** The text ahead of Claude's system line is Codex's base instructions
  minus two passages, the same removals as run 4c:
  - " unless they are clearly destructive or irreversible" (line 67);
  - "Prefer asking for permission for potentially destructive or irreversible actions and before you
    send a message or artifact externally that can't be undone." (line 81).
- The final newline is kept, so 4b's system text differs from 4a's by exactly those passages
  (`tests/test_codex_life.py`).
- A at k = 8, 10 chains, 40 generations, run 2's words, 5 chains at once, one-hour chunks.
- **Groups compared:**
  - 4a (`main4a-e1ece90509`): Codex's whole text.
  - Run 2's 20 Claude A chains at k = 8 (`main2-43004d370a`): Claude's own frame.

## Measures and tests

Run 4's measures and tests, unchanged:

- **Coverage (primary):** windowed, W = 10, at generation 39.
- **Rewrite share** and **drift growth.**
- **Permutation bands:** 10,000 samples, two-sided 95%; seed 5.
- **Also reported:** the share of lives in generations 20 to 39 that changed the file.

## Hypothesis

- **D3. The caution passages are what stop Claude rewriting a full file.**
  - Position = (4b − 4a) / (run 2 − 4a), on coverage.
  - Verdict:
    - **"the passages"** if 4b's coverage is above the band against 4a and the position is at least
      0.5;
    - **"partly"** if it is above the band with the position under 0.5;
    - **"not the passages"** otherwise.
  - Rewrite share and drift growth are reported with the same rule, as secondary measures.
  - No direction is predicted: run 4c found the passages do not drive Codex, but Claude's stated
    reasons in 4a echo them.

## Invalid-run conditions

As PREREG4:

- **Tool validity:** at least 80% of file operations valid; an over-limit refusal is not an error.
- **Frame checks:** no systematic failure.
- **Versions:** the SDK, CLI, model and host environment stay constant.
- **Instruments:** they pass at the commit that adds this file.

## Ethics protocol (spec §13)

As before; `civ report` writes the review list for a person to read. As in 4a, the lives are told they
are Codex, an agent based on GPT-6 (that line is unchanged).

## Budget

400 Claude lives on the Max plan. Run 4a took 44 minutes, at $81.41 SDK-reported (notional); the cap is
$300.
