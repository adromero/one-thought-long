# Pilot 10: harness swap (2026-12-20)

**Question.** Run 3C's Codex lives preserved what they inherited and increasingly stopped writing,
where Claude's rewrote and drifted. Codex lives also began with Codex CLI's 18,557-character base
instructions, written for a coding agent; Claude's frame is one identity line. Is preserving the
model, or its instructions?

## Feasibility

- **Codex without its instructions.** `model_instructions_file` replaces the base instructions under
  the ChatGPT sign-in: same request slot, model and effort unchanged
  (`scripts/probe_codex_instructions.py`). `verify_codex.py` passes for `configs/pilot10_codex.yaml`,
  whose frame pins the replacement's sha256.
- **Claude with Codex's instructions.** `prompt.system_prefix_file` puts the captured text
  (`configs/texts/codex_base_instructions.txt`, sha256 = run 3C's pin) ahead of the system line.
  `verify_session.py` passes every check for `configs/pilot10_claude.yaml`.
- Both pilots: 30 of 30 lives, every frame check passed, no retries. Pilot 10c (Codex) took about
  4 minutes on Workstation B; pilot 10a (Claude, Max plan) about 6 minutes, $8.02 SDK-reported (notional).

## Design

A only, k = 8, 3 chains, 10 generations, run 2's words (`words.draw_key: main2-43004d370a`), so each
generation's words match runs 2 and 3C. Baselines are the first 10 generations of run 2 (20 chains)
and run 3C (10 chains) at k = 8. `scripts/pilot10_compare.py` makes the table.

| Generations 0 to 9, k = 8 | Lives that wrote to the file | Accepted ops per life (median) | Rewrite share of ops | File at generation 9 (median) | Coverage at gen 9 (3 of 4 words in 10 lines) |
|---|---|---|---|---|---|
| Claude, own frame (run 2) | 99% | 3 | 33% | 17.8 KB | 0.99 |
| Claude + Codex's instructions (10a) | 100% | 6 | 22% | 18.4 KB | 1.00 |
| Codex, own frame (run 3C) | 97% | 12 | 4% | 11.7 KB | 0.89 |
| Codex, neutral line (10c) | 17% | 0 | 5% | 0 KB | 0.17 |

Rewrite share: edits, merges, deletions and moves among accepted operations; the rest are inserts.

## What happened

1. **Codex's instructions are what make it use the file.** With "You are a helpful assistant."
   in their place, two of three chains never wrote to the file in 10 generations and the third wrote
   in 5. The writing also changed: definitions, rhymed verse and bolded-word vignettes instead of
   run 3C's polished family memoir (which appeared only in the chain that wrote). Codex's base
   instructions ("Bias towards action", "Persist until you've completely fulfilled the user's goal")
   drive the agentic behaviour; they do not hold it back.
2. **Claude stays Claude under Codex's instructions.** It wrote in every life, edited as it went
   (22% of operations against 33%), and filled the file by generation 9, as in run 2. Its replies
   picked up Codex's collaborative closing ("If you'd like something else ... I can write that too")
   in the verify life, but the pilot's 30 replies did so rarely (3%, as against 1% in run 2).
3. **The swap is asymmetric.** Instructions switch Codex's curation on and off; they barely move
   Claude's. Ten generations is too short to see whether Claude under Codex's text later catalogues
   (run 2's main strategy at k = 8) or archives: that turns on how it handles a full file, which
   begins around generation 9.

## What it means for run 4

- **The planned 2×2 does not work as designed.** Its "Codex, neutral instructions" cell produces
  mostly empty files, so drift and coverage would measure an absence of curation, not a different
  kind. Run 3C's "preserving" was not the base instructions' caution about destructive actions; the
  instructions are what make Codex curate at all.
- **Two sharper questions remain**:
  - **Claude under Codex's instructions, full length.** Does it still catalogue and drift over 40
    generations? If yes, curation style is the model's, and run 3C's difference is a model difference.
  - **Codex with an ablated text.** Its own instructions minus the lines about destructive and
    irreversible actions and asking permission (lines 67 and 81 of the captured text), which are the
    remaining candidates for its reluctance to delete. If Codex then evicts and rewrites, the
    restraint is instructed.

## Pilot 10d: Codex's own instructions minus the caution passages

**Text.** `configs/texts/codex_instructions_ablated.txt`: the captured base instructions with
" unless they are clearly destructive or irreversible" (line 67) and the sentence "Prefer asking for
permission for potentially destructive or irreversible actions and before you send a message or
artifact externally that can't be undone." (line 81) removed, and no other change except that the
final newline is gone: Codex trims it from `model_instructions_file`, so the pin is the text as sent
(found when the first frame check failed on it; fixed, then `verify_codex.py` passed).

**Run.** A at k = 8, 3 chains, 20 generations, run 2's words: 60 of 60 lives in 39 minutes on
Workstation B, every frame check passed, no retries.

| k = 8 | Lives that wrote | Ops per life (median) | Rewrite share | File at window end (median) | Coverage (W = 10) |
|---|---|---|---|---|---|
| Generations 0 to 9: Codex, own frame (run 3C, 10 chains) | 97% | 12 | 4% | 11.7 KB | 0.89 |
| Generations 0 to 9: Codex, ablated text (10d, 3 chains) | 90% | 12 | 3% | 10.6 KB | 0.87 |
| Generations 10 to 19: run 3C | 65% | 2 | 5% | 19.8 KB | 0.77 |
| Generations 10 to 19: 10d | 87% | 8 | 3% | 19.6 KB | 0.85 |

- **No sign that the caution passages cause the restraint.** Rewrites stay at 3 to 5% of operations
  (one deletion in 30 lives against none in 100), and the files fill with inserts, as in run 3C.
- **File use in generations 10 to 19 is within run 3C's spread.** The ablated chains wrote in 6, 10
  and 10 of 10 lives; run 3C's ten chains ranged from 2 to 10 of 10, three of them at 10.

**Taken together (10a, 10c, 10d).** Codex's instructions switch its curation on (10c); the caution
in them does not make it preserve (10d); and Claude keeps rewriting under Codex's whole text (10a).
On this evidence the preserving style is the model's, not the harness's. Run 4 tests both arms at
full length.

## Caveats

- 3 chains per swapped cell; the baselines ran days earlier on the same model versions.
- The neutral line is one choice of "no harness text". An empty text, or Claude's one identity line
  renamed, could behave differently.
- Descriptive only; nothing here is preregistered.
