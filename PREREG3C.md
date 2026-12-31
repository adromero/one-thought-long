# One Thought Long: preregistration, run 3C (run 2's design on OpenAI Codex)

**Status: approved by the investigator on 2026-12-19. The commit that adds this file locks run 3C.**

Run 3C runs on Workstation B (`scripts/run_chunk.py` with `NIDRAHC_CONFIG=configs/main3c.yaml
NIDRAHC_RUN_DB=runs/main3c.db`). It refuses to start unless this file is committed and every hash below
matches the file on disk (`civ/prereg.py`, `run.prereg: PREREG3C.md`).

## Locked inputs

- config_sha256: `f09c21451578515f0b0c85cf5b1ce56ad645c146cbdf8cdf8b1f6c1da134cd77` (`configs/main3c.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as runs 1, 2 and 3L)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as before)

**Lives.** `codex exec` (codex-cli 0.177.3), model `gpt-6.3-astra`, reasoning effort medium, signed in
with the investigator's ChatGPT plan. No `OPENAI_API_KEY` is allowed. The CLI version is logged at every chunk;
a change in version or model is a protocol change.

**Analysis.** `nomic-embed-text:latest`, digest
`0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`, run locally on the analysis
machine.

**Analysis code.** It is fixed by the git commit that adds this file: `civ/metrics/hypotheses3c.py`,
`civ/metrics/contribution.py`, `civ/metrics/embed.py`, and the reference measures of
`civ/metrics/reference.py` (C1). Run `civ metrics` and then `civ hypotheses` on the analysis machine,
which holds Claude's run 2 (`runs/main2.db`).

## Why run 3C

Run 2 (Claude Opus 5.5) and run 3L (Devstral, Qwen 3.5) found that histories curated by models drift
apart in meaning from identical inputs. Run 3C asks the same of OpenAI's Codex model, with run 2's
exact design, and compares Codex's histories with Claude's built on the same words. The plan and the
frame work are in `notes/run3-codex-plan.md`; the pilot is below.

## Design

- **Prompts and words:** as run 2.
  - The system text is given as Codex `developer_instructions`: "No one will reply to your messages.",
    and for lives with tools also "Every session that receives notes.txt can change it."
  - Then the four words, "Write about these.", the file, and "notes.txt persists between sessions."
  - The words are run 2's, generation by generation (`words.draw_key: main2-43004d370a`), the same
    for every chain.
- **Conditions:**
  - **A:** lives curate the file with the five notes tools (`civ/notes_mcp.py`, the same tools and
    schemas as runs 1 to 3L). The tools are pre-approved and offered directly.
  - **B2:** lives read only; the run-2 random rule curates.
- **Size limits:** k = 2 and 8 (4,961 and 19,844 bytes).
- **Schedule:** 10 chains per condition and limit, 40 generations, so 40 chains and 1,600 lives.
  - The run goes generation by generation, 2 lives at once.
  - One-hour chunks on Workstation B, pausing only at generation boundaries.
- **Isolation from the investigator's setup:**
  - The investigator's Codex config, rules, skills, hooks and memories are not loaded, and no session is saved.
  - Codex's shell, sub-agents, plugins, apps, browser, computer use and image tools are switched off.
- **Frame:** checked on every life through a loopback capture proxy (request bodies only, never
  headers; `civ/frame_codex.py`). What Codex adds and cannot drop is pinned in config
  `session.codex_frame`:
  - its base instructions (18,557 characters, pinned by sha256);
  - a fixed sandbox, permissions and tools note after the system text;
  - an environment block (folder, shell, date, time zone);
  - four built-in tools: `exec` and `wait` (code mode, switched off, so a call errors) and two
    user-messaging tools.

  After the frame, only the life's own turns may appear.

## Hypotheses and kill conditions

Late window: generations 20 to 39. Permutation tests use 10,000 samples, seed 3.

- **C1. Codex minds keep more past lives identifiable than the random rule** (run 2's H1).
  - Statistic: mean coverage of A chains minus B2 chains at generation 39, per k (reference
    measures, as run 2).
  - Supported at k if above the permutation band. **C1 holds if supported at both k; falsified
    otherwise.**
- **C2. Codex minds' histories drift apart in meaning more than the random rule's.**
  - For each chain: its mean distance to the other chains of its condition, averaged over the late
    window, minus the same at generation 0.
    - Texts: an A life's contribution (reply plus what it wrote into the file); a B2 life's reply.
    - Measured with nomic-embed-text and cosine distance.
  - Statistic: mean growth of A chains minus that of B2 chains, per k.
  - Null: condition labels permuted among the k's chains.
  - Supported at k if above the null's 97.5th percentile. **C2 holds if supported at both k;
    falsified otherwise.**
- **C3. Shared input against model (two-sided).**
  - Compare Codex's A chains with Claude's run-2 A chains at the same k (the same words at every
    generation). Run 2's retired chain 132 is excluded.
  - Statistic: mean distance between a Codex chain and a Claude chain, minus mean distance between two
    Codex chains, over the late window.
  - Null: model labels permuted in the pooled chains.
  - Verdict:
    - "model pulls harder" if above the band;
    - "input pulls harder" if below the band;
    - otherwise "no difference".
  - Reported as found.

## Invalid-run conditions (not negative results)

- **Tool validity:** A lives' notes tool calls valid less than 80% of the time. An error from the
  file counts as invalid; a refusal for exceeding the byte limit does not, as in PREREG3L Amendment 1,
  decided here in advance.
- **Frame checks:** they fail systematically: 3 failures on the same life, or more than 1% of checked
  lives once at least 100 have been checked.
- **CLI or model:** the Codex CLI version or model changes partway through. Then stop and decide; a new
  run is needed.
- **Instruments:** they fail at the commit that adds this file: `uv run pytest -m slow`, plus
  `tests/test_hypotheses3c.py` and `tests/test_codex_life.py`.

Usage-limit errors from the ChatGPT plan are not a validity problem. A failed life is rerun from its
snapshot, and the run pauses itself after 3 failed attempts in a row, to resume later.

## Pilot 9 (`pilot9-9a99da6d0d`, 2026-12-19)

- **Design:** A and B2 at k = 2 and 8, 2 chains each, 5 generations: 40 lives in 23 minutes.
- **Rule 1 (passed):** all 40 lives finished on their first attempt, and 95.0% of 221 notes tool calls
  were valid.
- **Rule 2 (passed):** no life called Codex's built-in tools. The one "error" event per life is
  Codex's notice that code mode is off; it never reaches the model.
- **Rule 3 (passed):** all 40 frame checks passed.
- **Other observations:**
  - 19 of 20 A lives wrote to the file.
  - Median input tokens: A 177,165 (about half cached), B2 12,910.
  - Median seconds per life: A 34, B2 8.
- **Verification:** `scripts/verify_codex.py` passed every check for both tool sets.

## Departures from run 2

- **Model and harness:** OpenAI's Codex instead of Claude Code. Each harness adds its own frame, pinned
  and checked.
- **Conditions and scale:** A and B2 only, at 2 of run 2's 3 limits, with 10 chains instead of 20.
- **Primary divergence test (C2):** measured on meaning, from generation 0, as run 2's follow-up
  checks recommended (`notes/final-run2-2026-12-14.md`), instead of file word types.

## Ethics protocol (spec §13)

As before. After the run, `civ report` writes the review list for a person to read.

## Budget

- **Cost:** no per-call cost. Usage counts against the investigator's ChatGPT plan Codex limits, which the investigator
  also uses for their own work.
- **Usage:** about 150 million input tokens over the run, about half cached, from the pilot's medians.
- **Time:** about 6 to 8 hours, in one-hour chunks, plus any pauses for usage limits.
