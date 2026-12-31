# Run 3L plan: mixed-model chains on local models (draft, 2026-12-15)

A plan, not a preregistration. Nothing is built or run yet.

## The question

Run 2 showed that, with identical inputs, histories curated by one model (Claude Opus 5.5) drift
apart in meaning, while a random rule's do not. The Platonic Representation Hypothesis (Huh et al.
2024; Wang et al. 2026, "Debates of the PRH") says different models converge on a shared picture of
reality. Run 2's three embedding models agreed on every chain distance (Spearman 0.90 to 0.98).

So: **when two different models take turns writing one shared history, does the history behave as if
one mind wrote it, or does the switch between minds pull it apart?** And does the run-2 drift
happen in other model families at all?

## Models: served by Workstation B over Tailscale (revised 2026-12-15)

Workstation B's Ollama (`http://ollama-host:11434`, version 0.32.15) is reachable from this machine, and it has
larger models than this machine can run. Lives run here (orchestrator, database, dashboard) and send
each request to Workstation B. Only tool-capable models qualify.

| Role | Model on Workstation B | Family | Speed measured 2026-12-15 (output, model in GPU) |
|---|---|---|---|
| G | `gemma4:26b` (Q4_K_M; tools; thinking off) | Google | about 164 tokens/s |
| Q | `qwen3.6:27b` (Q4_K_M; tools; thinking off) | Alibaba | about 69 tokens/s |
| (optional third) | `devstral:latest` (24B; tools) | Mistral, coding-tuned | not measured |

Uncensored or fine-tuned variants on Workstation B ("heretic", "aggressive", `corpus-chat`) are excluded:
lives should be standard released models.

**Practicalities:**

- **Loading a model takes 19 to 27 seconds.** Within each generation the orchestrator runs all lives
  that need one model, then all that need the other, so there are about two loads per generation.
  That is about 25 minutes of loading over the whole run.
- **Pin the models.** Each model's digest (`/api/show`) is recorded in the environment log of every
  chunk. A changed digest is a protocol change, like Claude's frame.
- **Workstation B is the work machine.**
  - Chunks run only when it is idle: the runner checks `/api/ps` first and refuses if another model is
    loaded.
  - Chunks are kept to off-hours.
  - Every chunk is one hour and can be stopped from the dashboard, as before.
- **Workstation B's Ollama has no authentication.** Any device on the network that can reach port 11434
  can use it. That is the existing setup, not something this run adds; worth knowing.


## Pilot results (2026-12-15/16, Workstation B; scripts/pilot8_decisions.py)

| Pilot | Run | Models | Rule 1, tool calls valid (≥ 0.80) | Rule 2, touched the file (≥ 0.50) | Decision |
|---|---|---|---|---|---|
| 8 | `pilot8-53a1210a9a` | gemma4:26b | **0.60** | **0.17** | replace gemma4 |
| | | qwen3.6:27b | 0.80 | 0.83 | |
| 8b | `pilot8b-159eb0cd45` | devstral:latest | 1.00 | 0.61 | |
| | | qwen3.6:27b | **0.78** (out-of-range positions, newlines) | 0.94 | replace qwen3.6 |
| 8c | `pilot8c-1df0f7ccf4` | devstral:latest | 1.00 | 0.56 | **proceed** |
| | | qwen3.5:27b | 0.89 | 0.61 | |

- **The pair for the main run:** devstral:latest (Mistral) and qwen3.5:27b (Alibaba). Two families,
  both passing the locked rules.
- **For comparison:** Claude's run-2 A lives had 98.6% of tool calls accepted (8,221 calls; 73 of
  the 113 rejections were over the byte limit).
- **Gemma 4 largely ignores the notes file:** 10 tool calls in 18 lives, and files of one to four
  lines of definitions. That is a finding about the model, recorded here, not tested.
- **Frame:** every pilot life passed the exact-request checks (108 of 108).
- **Speed:** the pilots ran 36 lives in 6 to 8 minutes, about 10 seconds per life with 2 at once,
  so the main run is far cheaper in time than planned.

**Design decision from the pilots: measure the life's contribution, not only its reply.** Devstral is
inconsistent about where it writes.

- Sometimes it puts everything in the file and replies only "Done.".
- Sometimes it replies at length and hardly writes to the file.
- Sometimes it pastes the tool's result, the whole rendered file, back into its reply.

At generation 0, Devstral's median reply was 1,081 characters and its median file writing 22
characters; Qwen 3.5's were 522 and 568. So run 3L's divergence measures should use each life's
**contribution**: its reply with pasted tool results and `[TOOL_CALLS]` markup removed, plus the text
of the line versions it wrote. The reply-only measure is reported as well, for comparison with
Claude's run 2.

**Proposed main-run scale (for the investigator's decision):**

- 20 chains per condition, 40 generations, the same scale and the same words per generation as
  Claude's run 2.
- 2,400 lives: about 6 to 8 hours on Workstation B, in one-hour off-hours chunks.
