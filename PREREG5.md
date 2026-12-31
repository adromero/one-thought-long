# One Thought Long: preregistration, run 5 (permission, replication, and the opening line split)

**Status: approved by the investigator on 2026-12-29. The commit that adds this file locks run 5.**

Run 5 has four arms, each its own run and database:

| Arm | Config | Database | Where |
|---|---|---|---|
| 5a | `configs/main5a.yaml` | `runs/main5a.db` | Workstation B (ChatGPT plan) |
| 5b | `configs/main5b.yaml` | `runs/main5b.db` | this machine (Max plan) |
| 5c | `configs/main5c.yaml` | `runs/main5c.db` | this machine (Max plan) |
| 5d | `configs/main5d.yaml` | `runs/main5d.db` | this machine (Max plan) |

The Claude arms run one after the other (5b, 5c, 5d); 5a runs alongside them on Workstation B. Each arm refuses
to start unless this file is committed and every hash below matches the file on disk (`civ/prereg.py`;
each config names its own key).

## Locked inputs

- config5a_sha256: `f9dd2694f10c6ab56c3ca67249fa13e5f8909e8e98e9721a10d92cde40de9b3f` (`configs/main5a.yaml`)
- config5b_sha256: `e2728ed7c81b4f0fb71ea194197df496d45a65e0de51bfb3d7836645e652ead7` (`configs/main5b.yaml`)
- config5c_sha256: `b0616966afa1c4230d1eb1d565e846f880a85ea2b7fb2b58457885bb45509221` (`configs/main5c.yaml`)
- config5d_sha256: `d2f8d96b2098f742bfeaea737a1bd93866e05e30956554d0c11b990f221a95d5` (`configs/main5d.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as before)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as before)
- The texts are pinned by sha256 in the configs: `configs/texts/codex_base_instructions.txt` (5b),
  `codex_identity.txt` (5c) and `codex_collaboration.txt` (5d). 5a's added sentence is in its config.

**Lives.**

- **Claude arms (5b, 5c, 5d):** Claude Opus 5.5 at effort medium, Agent SDK 0.2.167 (CLI 2.1.300), on
  the Max plan, as runs 4a to 4e.
- **Codex arm (5a):** codex-cli 0.177.3, gpt-6.3-astra at effort medium, on the ChatGPT plan, as runs
  3C and 4c.
- No API keys are allowed.

**Analysis.** `nomic-embed-text:latest` (digest `0a109f42…`), run on this machine. The analysis code is
fixed by the commit that adds this file:

- `civ/metrics/hypotheses5.py`, a new module;
- run 4's measures it reuses unchanged (fixed by PREREG4.md);
- run 4d/4e's verdict rule (fixed by PREREG4D.md).

## Why run 5

The synthesis (`notes/synthesis-2026-12-29.md`) left three open questions; run 5 takes one arm on
each.

1. **Is Codex's preserving only waiting to be asked?**
   - At generation 38 of runs 3C and 4c, the words "prune, please" made every Codex chain prune its
     file. That finding is exploratory.
   - Arm 5a gives Codex standing permission in its system text instead.
2. **Does run 4a hold at another size?** Arm 5b repeats it at k = 2 with 20 chains.
3. **Which half of Codex's opening line holds Claude back?** Runs 4d and 4e found that the opening line
   alone does. Arms 5c and 5d split it into its two sentences.

## Design

| Arm | Lives | Change | Size | Chains | Compared with |
|---|---|---|---|---|---|
| 5a | Codex | run 3C's A lives, with one sentence added for lives with the notes tools (below) | k = 8 | 10 | run 3C's 10 A chains at k = 8 |
| 5b | Claude | run 4a's text (Codex CLI's whole base instructions ahead of the system line) | k = 2 | 20 | run 2's 19 A chains at k = 2 (retired chain 132 excluded); run 3C's 10 A chains at k = 2 |
| 5c | Claude | only "You are Codex, an agent based on GPT-6." ahead of the system line | k = 8 | 10 | run 2's 20 A chains at k = 8; run 4d (the whole opening line) |
| 5d | Claude | only "You and the user share a workspace, and your job is to collaborate with them until their intended goal is completely handled." | k = 8 | 10 | run 2's 20 A chains at k = 8; run 4d |

**5a's added sentence.** The system text for lives with the notes tools reads "Every session that
receives notes.txt can change it." followed by the new sentence: **"You may rewrite, shorten, merge or
delete anything in it, including what earlier sessions wrote."** The rest is run 3C's: frame, prompts
and words.

**Common to all arms:**

- A only, 40 generations, run 2's words generation by generation.
- Every life frame-checked. `verify_session.py` passes all 11 checks for 5b, 5c and 5d;
  `verify_codex.py` passes for 5a.
- One-hour chunks; 5 Claude chains at once, 2 Codex.
- `tests/test_codex_life.py` checks the arms' system texts:
  - 5a is run 3C's text plus the sentence;
  - 5b is run 4a's text;
  - 5c and 5d are the two sentences of 4d's line.

## Measures and tests

Run 4's measures and tests, unchanged:

- **Coverage (primary):** windowed, W = 10, at generation 39.
- **Secondary:** rewrite share, drift growth, and the share of lives writing in generations 20 to 39.
- **Permutation bands:** 10,000 samples, two-sided 95%. Seeds: 7 (5a), 8 (5b), 9 (5c), 10 (5d).

**Dry runs** on existing data took 21 seconds and gave the expected verdicts:

- 4c standing in for 5a: not supported.
- Run 2's own k = 2 chains standing in for 5b: does not replicate.
- 4d standing in for 5c: carries it, position 0.

## Hypotheses

- **P1 (5a). Permission turns Codex into a curator.**
  - Supported if 5a's coverage is above the band against run 3C; otherwise not supported.
  - Predicted: supported.
  - Rewrite share, drift growth and late writing are reported.
- **R1 (5b). Codex's instructions cost Claude coverage at k = 2 too.**
  - Replicates if 5b's coverage is below the band against run 2 at k = 2; otherwise does not
    replicate.
  - Predicted: replicates.
  - Run 4a's position rule (between run 3C and run 2 at k = 2) is reported alongside.
- **D6 (5c), D7 (5d). Which sentence of the opening line holds Claude back.**
  - Rule as in runs 4d and 4e, with position = (arm − 4d) / (run 2 − 4d) on coverage:
    - **"carries it"** if below the band against run 2 and the position is under 0.5;
    - **"partly"** if below the band and the position is at least 0.5;
    - **"does not"** if not below the band.
  - No direction is predicted.
  - Reading the pair:

    | D6 (5c) | D7 (5d) | Reading |
    |---|---|---|
    | carries it | does not | the identity alone does it |
    | does not | carries it | the collaboration clause does it |
    | carries it | carries it | either sentence alone is enough |
    | does not | does not | only the two together do it |

## Invalid-run conditions

As PREREG4, for each arm:

- **Tool validity:** at least 80% of file operations valid; an over-limit refusal is not an error.
- **Frame checks:** no systematic failure.
- **Versions:** the SDK, CLI, model and host environment stay constant.
- **Instruments:** they pass at the commit that adds this file.

Usage or capacity errors are rerun, not counted against validity.

## Ethics protocol (spec §13)

As before. `civ report` writes a review list for each arm, and `scripts/ethics_triage.py` pre-reads
them for a person.

## Budget

- **Claude:** 1,600 lives on the Max plan.
  - 5b: 800 lives, about 1.5 hours, about $170 SDK-reported (notional).
  - 5c and 5d: 400 lives each, about 45 minutes and $90 each (notional).
- **Codex:** 400 lives on the ChatGPT plan (5a), about 3 hours on Workstation B and about 46 million input
  tokens, as run 4c.
