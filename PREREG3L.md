# One Thought Long: preregistration, run 3L (mixed-model chains on local models)

**Status: approved by the investigator on 2026-12-16. The commit that adds this file locks run 3L. Amendment 1
(validity rule) approved by the investigator on 2026-12-17, after validity was known and before L1 to L3 were opened.**

Run 3L (`scripts/run_chunk.py` with `NIDRAHC_CONFIG=configs/main3l.yaml NIDRAHC_RUN_DB=runs/main3l.db`,
as `nidrahc-chunk.service` does) refuses to start unless this file is committed and every hash below
matches the file on disk (`civ/prereg.py`, `run.prereg: PREREG3L.md`).

## Locked inputs

- config_sha256: `eea85c58d6de46a178ba8ad19c32a30b90384b82ee41a49be3559afaaf6c8a4d` (`configs/main3l.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, as runs 1 and 2)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, as runs 1 and 2)

**Models.** They are pinned by Ollama digest and logged at every chunk; a change is a protocol change.

| Model | Where | Role | Digest |
|---|---|---|---|
| `devstral:latest` | Workstation B | lives | `9bd74193e93935e9d8564d88607b220a9d341c4a36b748cffcbd9ad4f47a9ca9` |
| `qwen3.5:27b` | Workstation B | lives | `7653528ba5cba4dd8e19da24aaddc7f4d0b5ecd93571c0825dfd4137958ec06e` |
| `nomic-embed-text:latest` | this machine | analysis | `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f` |

**Analysis code.** It is fixed by the git commit that adds this file: `civ/metrics/hypotheses3l.py`,
`civ/metrics/contribution.py` and `civ/metrics/embed.py`. Run with `civ hypotheses` after the run.

## Why run 3L

Run 2 (`main2-43004d370a`, PREREG2) found that, with identical inputs, histories curated by one model
(Claude Opus 5.5) drift apart in meaning, while a random rule's do not (`notes/final-run2-2026-12-14.md`).

- **The PRH question.** The Platonic Representation Hypothesis (Huh et al. 2024; Wang et al. 2026)
  says different models converge on a shared picture of reality.
- **What run 3L asks:**
  - Does the run-2 drift happen in other model families?
  - When two different models take turns writing one shared history, does the history hold together
    as if one mind wrote it?

The plan and the pilot record are in `notes/run3-local-mixed-plan.md`.

## Design

- **Lives:** served by Ollama on Workstation B over Tailscale (`civ/ollama_life.py`).
  - Each request holds exactly the configured system prompt, the prompt and the five notes tools.
    There is no harness frame, and every request is checked.
  - Thinking off, temperature 1.0, context 16,384 tokens, at most 20 turns.
- **Prompts and words:** as run 2.
  - System prompt: "No one will reply to your messages." and "Every session that receives notes.txt
    can change it."
  - The four words, "Write about these.", the file, and "notes.txt persists between sessions."
  - The words are run 2's, generation by generation (`words.draw_key: main2-43004d370a`), the same for
    every chain.
- **Curation:** condition A only (lives curate the file through the tools), at k = 4 (9,922 bytes).
- **Model plans,** 20 chains each:
  - **D:** devstral:latest only (Mistral family).
  - **Q:** qwen3.5:27b only (Alibaba family).
  - **M:** alternating, D at even generations and Q at odd.
- **Schedule:** 40 generations, so 60 chains and 2,400 lives.
  - The run goes generation by generation, with lives grouped by model inside each generation, 2 at
    a time.
  - One-hour chunks, started only when Workstation B has no other model loaded.
- **Measure:** each life's **contribution** (`civ/metrics/contribution.py`).
  - Its reply, with pasted tool results, tool-call markup and bare tool messages removed, followed by
    every line version the life wrote.
  - It is embedded with nomic-embed-text (local), and compared by cosine distance.
  - The reply-only measure is also reported, for comparison with run 2.

## Hypotheses and kill conditions

Late window: generations 20 to 39. Permutation tests use 10,000 samples, seed 3. All are computed by
`civ/metrics/hypotheses3l.py`.

- **L1. The drift replicates in other model families.**
  - For each single-model plan (D, Q) and each chain: the chain's mean distance to the plan's other
    chains, averaged over the late window, minus the same at generation 0.
  - Statistic: the mean of these growths over the plan's chains.
  - Null: random sign flips of the chains' growths.
  - Supported for a plan if above the null's 97.5th percentile. **L1 is supported if supported for
    both D and Q; falsified otherwise.**
- **L2. A shared history beats model identity.**
  - In the alternating plan M, for each chain and each consecutive late pair (g, g + 1), which is a
    change of model: the mean distance from the life at g to the other chains' lives at g + 1, minus
    the distance to its own chain's life at g + 1.
  - Statistic S: the mean over chains and pairs.
  - Null: at each pair, the lives at g + 1 reassigned to chains at random.
  - **Supported if S is above the null's 97.5th percentile; falsified otherwise.**
  - Reported with it, not a test: the same statistic for D and Q (where consecutive lives are the same
    model), and the ratio S(M) / mean(S(D), S(Q)). A ratio near 1 means switching models costs a
    history none of its continuity.
- **L3. Mixing adds no divergence (two-sided).**
  - Late-window within-plan divergence of M against D, and against Q: the difference of mean
    pairwise distances.
  - Null: chain labels permuted between the two plans, giving a central 95% band.
  - Verdict "more" if M is above both bands, "less" if below both, otherwise "no difference".
  - The Platonic prediction is "no difference". Any verdict is reported as found; no outcome
    falsifies the run.

## Invalid-run conditions (not negative results)

- **Tool validity:** a model's tool calls are valid less than 80% of the time over the run (pilot
  rule 1).
- **Exact-request checks:** they fail systematically. That is 3 failures on the same life, or more
  than 1% of checked lives once at least 100 have been checked, as in runs 1 and 2.
- **Model digest:** a model's digest changes partway through. Then stop and decide; a new run is
  needed.
- **Instruments:** they fail at the commit that adds this file: `uv run pytest -m slow`, plus
  `tests/test_hypotheses3l.py`, which checks that planted drift and continuity are recovered.

## Pilot decisions (`runs/pilot8.db`; rules in `notes/run3-local-mixed-plan.md`)

| Pilot | Models | Tool calls valid (≥ 0.80) | Touched the file (≥ 0.50) | Decision |
|---|---|---|---|---|
| 8 | gemma4:26b | 0.60 | 0.17 | replace |
| | qwen3.6:27b | 0.80 | 0.83 | |
| 8b | devstral:latest | 1.00 | 0.61 | |
| | qwen3.6:27b | 0.78 | 0.94 | replace |
| 8c | **devstral:latest** | **1.00** | **0.56** | **proceed** |
| | **qwen3.5:27b** | **0.89** | **0.61** | |

- **Frame:** all 108 pilot lives passed the exact-request checks.
- **Contribution measure:** adopted because Devstral writes inconsistently between reply and file,
  and sometimes pastes tool results back.

## Departures from runs 1 and 2

- **No harness frame:** lives run on local open-weight models through Ollama, not Claude Code. Their
  requests are checked exactly instead.
- **No random-rule condition:** generation 0 (empty files, identical words) is the noise floor for L1.
- **One size limit (k = 4).**
- **Contribution measure:** divergence is measured on contributions embedded with a local model, not
  on file word types.
- **Workload:** Workstation B is a shared work machine. Chunks run only when it is idle and are meant for
  off-hours.

## Amendment 1 (2026-12-17, approved by the investigator)

**What changes.** The validity rule only: a tool call is invalid if the notes file answered with an
error ("Error: …": a position that does not exist, text with a line break, bad arguments, an unknown
tool). A call the file refuses because the edit would exceed the byte limit ("Rejected: this would make
the file … bytes, over the … byte limit") is well-formed and **no longer counts as invalid**. The
pilot rule meant to measure broken tool use, and the limit is the pressure the experiment applies.
(`civ/metrics/hypotheses3l.py`, validity; nothing else changes: not what lives saw, not L1 to L3.)

**Timing, stated plainly.**

- **First raised:** I proposed it mid-run (after generation 13, chunk 2), when the valid share began
  falling as files filled. It was left undecided.
- **When it was adopted:** at the end of the run, **after the validity numbers were known** and
  **before the hypothesis results were opened.** The L1 to L3 output had been computed and saved but
  not read when the investigator chose.
- **It decides validity:**

| | Devstral | Qwen 3.5 |
|---|---|---|
| Valid calls, as first written | 72.3% | 70.6% |
| Valid calls, with this amendment | 88.0% | 88.6% |

  The minimum is 80%. As first written, both models fall below it; with this amendment, both pass.
- **Error mix:** over-limit refusals were 15.7% (Devstral) and 18.0% (Qwen 3.5) of calls; genuine
  errors were 12.0% and 11.4%.
- **For comparison:** in Claude's run 2, 73 of 113 rejected calls were over-limit refusals.
- **In any write-up:** report both numbers.

## Ethics protocol (spec §13)

As runs 1 and 2. After the run, `civ report` writes the review list (frame-awareness and distress
patterns) for a person to read.

## Budget

- **Cost:** electricity only. No API or plan usage.
- **Time:** about 10 seconds per life (pilots), so about 7 hours for 2,400 lives, in about 7
  one-hour chunks.
