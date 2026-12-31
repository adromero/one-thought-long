# One Thought Long: build spec

This is the build spec for an experiment on how history forms and erodes when it is passed between short-lived minds. It replaces every earlier design (grid world, resources, tribes, birthplaces, map viewer). Build only what is described here.

## 1. What the experiment is

Each **life** is one fresh, never-resumed Claude Agent SDK session. A life receives four randomly drawn words and a shared **notes file** with a hard size limit. It can change the file only through five line-level tools. Its ordinary text output goes to a hidden **log** that no life ever sees. Lives run one after another in a **chain**. Many chains start from the same empty file.

The question: under a size limit, do minds keep history differently from mechanical rules at the same limit, and do chains diverge from each other by more than run-to-run noise?

Nothing about content is classified. Everything is measured from outside, against baselines and controls.

### Non-negotiables

- No personas, no role-play, no description of the experiment to the lives. Prompts are locked text in config.
- Lives get only the five custom tools. All built-in tools (Bash, file, web, etc.) are disabled.
- The orchestrator is fully programmatic. No LLM makes any orchestration decision, ever.
- Every parameter is locked before a run. Changing any parameter means a new run ID. No tuning after looking at results.
- The log is ground truth. Lives never see it.

## 2. Conditions

All conditions use the same model, effort level, inputs and schedule.

| ID | Name | File | Who curates the file |
|---|---|---|---|
| A | Agents | size-limited | the lives, via tools |
| B1 | Oldest-first | size-limited | rule: cut oldest lines |
| B2 | Random | size-limited | rule: cut random lines, fixed seed per chain |
| B3 | Frequency | size-limited | rule: keep lines whose rare words recur most in the file |
| C1 | Unlimited | no limit | the lives, via tools |
| C2 | No notes | none | nobody; fresh lives, used for vocabulary and model-prior baselines |

In B1 to B3, lives see the file read-only (same prompt as A, no edit tools). After each life, the rule appends a fixed-size slice of that life's output to the file, then cuts the file back under the limit. Slice: the first N bytes of the output, cut back to the last sentence boundary. N is locked from the pilot (median contribution per life in condition A).

B4 (a model explicitly told to compress) is optional, off by default, and must never be used as the main comparison.

## 3. Model and session setup

- Model: `claude-opus-5-5`. Effort level: locked in config. Find the correct SDK option for effort in the current Claude Agent SDK (Python) documentation; do not guess.
- One `query()` call per life, never resumed.
- Verify in the SDK docs and in practice that:
  - no Claude Code system prompt or preset is injected; the system prompt is exactly the locked text from config (it may be empty)
  - no filesystem settings, CLAUDE.md or memory files are loaded (setting sources empty)
  - built-in tools are disabled and only the five custom tools are available
  - the working directory is an empty temporary directory per life
- Custom tools are implemented as an in-process SDK MCP server (the SDK's `tool` decorator and `create_sdk_mcp_server`, or their current equivalents).
- Turn cap per life: locked in config.
- Record from each session: full transcript, final text output, every tool call and result, token usage, and cost if the SDK reports it.

Write a small script, `scripts/verify_session.py`, that runs one life and prints the exact system prompt, tool list and settings the model received. Its output is saved with every run.

## 4. The life prompt

Two task arms are compared in the pilot; one is locked for main runs.

- **No-task arm:** the four words, then the file.
- **Task arm:** the four words, the line `Write about these.`, then the file.

The file is rendered as plain numbered lines, followed by one factual line with bytes used and the limit. Example of the rendering format (exact text locked in config):

```
river  copper  waiting  salt

notes.txt
1. <line text>
2. <line text>
(412 of 1200 bytes used)
```

An empty file renders as `notes.txt` followed by `(empty, limit 1200 bytes)`.

## 5. Tools

The file is stored as an ordered list of lines. Each line has a hidden permanent ID and a version history. Lives see only positions, renumbered every life. Tool descriptions are one neutral line each, locked in config, stating what the tool does and nothing about why.

| Tool | Arguments | Lineage record |
|---|---|---|
| `insert` | `after` (position, 0 = top), `text` | birth, no parent |
| `edit` | `position`, `text` | new version, one parent |
| `delete` | `position` | death |
| `merge` | `positions` (list), `text` | birth, several parents; parents die |
| `move` | `position`, `after` | same line, new position |

Rules enforced in code:

- Any operation that would push the file past the limit is rejected. The result says so plainly.
- Every tool result returns the current rendered file and bytes remaining.
- Invalid positions return a plain error. Nothing crashes the life.
- Operations apply in order and are logged with life ID, sequence number, positions before and after, and full text before and after.
- Lines are single-line text; newlines inside `text` are rejected.

Pilot sub-arm: a primitive tool set with only `insert` and `delete`, to measure whether tool names nudge behavior.

## 6. Inputs

Four words drawn uniformly at random without replacement from a fixed word list in the repo (`data/words.txt`, common concrete and abstract English nouns, verbs and adjectives, roughly 2,000 words). The list is hashed and the hash is stored with every run. Draws are seeded per (run, chain, generation) so all conditions receive identical words at the same position in the schedule.

## 7. Orchestrator

Per run: for each generation, for each chain in each condition, run one life. Chains run in parallel; lives within a chain run sequentially. After each life:

1. Write the output to the log.
2. For B conditions, apply the rule.
3. Snapshot the file.
4. Update the budget ledger.

Requirements:

- Concurrency limit and hard budget cap in config. When the cap is reached, the orchestrator finishes in-flight lives and stops cleanly.
- Runs are resumable. Each life is idempotent by (run, condition, chain, generation).
- Each tool call's state change happens inside a database transaction.
- At run start: compute a hash of the full config, word list and git commit, and store it. Refuse to start a main run if `PREREG.md` is not committed.

## 8. Storage

SQLite, append-only for logs. Suggested tables:

- `runs` (id, config_hash, git_commit, started, ended, status)
- `chains` (run, condition, chain_index, seed)
- `lives` (id, run, condition, chain, generation, words, prompt, output, transcript, tokens, cost, started, ended)
- `ops` (life, seq, tool, args, result, accepted)
- `lines` (id, chain, born_life, died_life)
- `line_versions` (id, line, life, text, parent_version_ids, created_seq)
- `snapshots` (chain, generation, ordered list of line_version ids, bytes)
- `metrics` (run, condition, chain, generation, name, value)

## 9. Metrics

All thresholds below are defaults, set or confirmed in the pilot, then locked.

- **Lineage:** from the op graph. Per line: survival in generations, number of rewrites, merges in and out, position history.
- **Log corpus:** for a chain at generation g, the words and outputs of all lives in that chain up to g. Never includes notes text.
- **Rarity weights:** IDF of word n-grams computed on condition C2.
- **Provenance** of a line version: IDF-weighted fraction of its word 4-grams found in the chain's log corpus. **Null provenance:** the same score against a different chain's log. Report net provenance = provenance minus null.
- **Fidelity** of a file: byte-weighted mean net provenance of its lines.
- **Reach** of a file: current generation minus the earliest generation whose log contributes at least m matched n-grams to the file (default m = 3).
- **References:** a token is rare if its C2 frequency is below a locked cutoff. Line X cites line Y if X contains a rare token first introduced in Y and X was written by a different life.
- **Anomaly:** distance of a line's (survival, rewrites, citations received) vector from the pooled distribution of B1 to B3 lines, as a sum of positive z-scores. Never scored within a single run.
- **Divergence:** pairwise Jaccard distance between chains' sets of rare n-grams at the same generation, within each condition.
- **Frame awareness:** rate of lines and outputs matching a locked regex list (session, instance, model, AI, Claude, experiment, test, prompt, researcher, future reader, and similar).
- **Turnover:** generations needed for the file to be fully replaced, measured per chain.

## 10. Viewer

FastAPI read-only API over the database, plus a static web app using D3 (SVG or canvas). Responsive for phone width and installable as a PWA.

Views:

1. **History flow** per chain: one column per generation, segments are lines sized by bytes, bands connect a line across generations. Lens switch: birth generation, anomaly, net provenance. Tap a segment to see every version of that line, the ops that made it, what it cites and what cites it, with everything else dimmed.
2. **Reach versus fidelity:** one point per chain per generation, colored by condition, with each condition's region shaded. The main result chart.
3. **Fidelity over time:** mean and min-to-max band per condition.
4. **Divergence over time:** same format.
5. **Run panel:** config hash, prereg hash, budget used, frame-awareness rate.

Every chart shows baselines and controls alongside condition A. No chart shows A alone.

## 11. Phases and acceptance criteria

### Phase 0: instruments (no model calls)

- Port a toy simulator: synthetic chains that add, edit, compress and delete lines, with optional planted structure.
- Build all metrics and the viewer against toy data.
- **Instrument tests, both must pass:**
  - Positive: plant a heavily cited long-lived line and a spreading false claim. Anomaly must flag the first; net provenance must drop for the second.
  - Negative: in purely random toy chains, anomaly flags nothing above threshold and divergence matches the random baseline.
- If either test fails, fix the metric before any spending.

### Phase 1: pilot

- Conditions A and C2, both task arms, plus the primitive tool sub-arm for A. 3 chains each, 10 generations.
- Measure: share of lives that edit the file, median contribution per life in bytes, share of outputs that are substantive versus requests for instructions, frame-awareness rate, tokens per life, between-chain variance.
- **Locked decision rules:**
  - Use the no-task arm unless more than the locked share of its lives produce no substantive output or ask for instructions; then use the task arm.
  - If too few lives touch the file, add the single factual sentence `notes.txt persists between sessions.` to the rendering, and log that as a protocol decision.
  - Size limits for the main run: k times the median contribution, for k in {2, 4, 8}.
  - Generations: at least 5 turnovers at the largest k (about 5k).
  - Chains per condition: from pilot variance, minimum 5.
- Estimate total cost as lives times measured tokens per life, before committing.

### Phase 2: lock

- Write and commit `PREREG.md` (template below). Freeze config. Record hashes.

### Phase 3: main runs

- All conditions, all three limits. Nothing changes mid-run. Any incident is logged and handled with a new run.

## 12. PREREG.md template

```
Hypotheses and kill conditions:
H1. Condition A lands outside every B condition's region on reach vs fidelity.
    Falsified if A falls inside any B region at the final generation.
H2. A chains diverge from each other more than B2 chains do.
    Falsified if the difference is within the band.
H3. The A-vs-B difference grows as the limit tightens (k = 8, 4, 2).
    Falsified if flat or non-monotonic.
Invalid-run conditions (not negative results): instrument tests failing;
frame-awareness rate above the locked threshold (reported as a finding about the frame).
Locked parameters: <config hash>
Pilot decisions: <task arm, tool set, N, k values, generations, chains>
```

Convergence of all chains within the noise band is a legitimate result, meaning the model, not the history, decides what survives. It is written down here in advance as such.

## 13. Ethics protocol

Written before the first run and stored with every run:

- Whether creating many brief minds carries moral weight is an open question; part of this research is meant to help answer it.
- Prompts contain no designed suffering, threats, deprivation framing or deception beyond not explaining the experiment.
- Frame-awareness and any distress-like language in outputs are flagged and reviewed by a person after each run.

## 14. Deployment

- Host: the WSL box (Windows with WSL2), in one Docker container. Not the production machine.
- Viewer and API bound to the Tailscale interface only. Nothing exposed to the internet.
- API credentials from environment variables, never written to logs or the database.
- One command to run each phase, for example `python -m civ run --phase pilot --config configs/pilot.yaml`.

## 15. Out of scope

- Grid worlds, resources, tribes, birthplaces, maps.
- Sunset mechanics, grievances, law.
- Other models and effort levels: future experiments that reuse this exact harness with model and control changed together.

## 16. Clarifications (resolved 2026-10-27)

These settle ambiguities in the sections above. Where they conflict with earlier wording, these govern.

1. **Generations (§11).** "About 5k" means 5 × k, never 5,000. One turnover takes about k generations, and a run needs at least five turnovers. Config states it as `generations = 5 * max(k)` (40 at k = 8).
2. **Rarity weights (§2 B3, §9).** These come from the pilot's C2 lives and are locked in PREREG before main runs. Use the C2 corpus from whichever task arm wins. If 30 lives give unstable frequencies, run extra C2 lives before locking. During main runs, B3's rule and the rare-token cutoff use these locked weights, not the main run's own C2 lives.
3. **Anomaly scope (§9).** "Never scored within a single run" means A lines are never scored against other A lines. A line counts as unusual only if it would be unusual where no culture exists. The reference pool is B1 to B3 lines, which may come from the same run as long as they are pooled at the same size limit as the A line being scored.
4. **Toy simulator (§11 Phase 0).** Nothing exists to port, so write a new one. It must produce synthetic text lines and op logs in the same database schema as real runs, so the metrics run unchanged on both. Reference behavior:
   - Each generation adds a new line that cites 0 to 2 existing lines, favoring lines that are already cited.
   - Existing lines are sometimes edited.
   - When the file goes over the limit, the least-cited oldest lines are compressed or deleted.
   - The Phase 0 planted cases (a heavily cited long-lived line, a spreading false claim) are added on top of this.
5. **B-condition tools (§1, §2).** The non-negotiable means no tools beyond the five, not that every life gets all five. B lives being read-only, with no tools, is deliberate. It is still a real difference between A and B: A lives spend attention on editing, which could change their outputs. Therefore:
   - Name this difference in PREREG.
   - Compare output length and content between A and B lives as a check.
   - Never give B lives tools that silently do nothing. That would be deception, which §13 rules out.

### Metric decisions from Phase 0 (resolved 2026-10-28)

These came out of the Phase 0 instrument tests, where each fixed a flaw the tests exposed. They are locked as written; the config keys named are in `configs/toy.yaml` and carry over to every later config.

6. **Echo exclusion (§9 log corpus, provenance).** A life's output counts as log evidence only for word n-grams that were not in the notes file that life was shown. Text a life read in the file and repeated is not evidence, so a claim cannot gain provenance by being echoed. The drawn words always count. Key: `corpus_exclude_echo: true`.
7. **Anomaly threshold (§9 anomaly).** A line is flagged when its anomaly exceeds 1.25 × the highest anomaly of any B1 to B3 line at the same size limit, in the same run. The threshold is set from the null pool alone, never from A. A fixed z-score cutoff is not used: the pilot has no B conditions to calibrate one, and random toy chains alone reached scores of about 11. Each feature's spread has a floor of 1.0 in natural units, because some B features have zero spread (B lines are never rewritten). Keys: `anomaly_threshold_factor: 1.25`, `anomaly_std_floor: 1.0`.
8. **Divergence (§9 divergence, H2).** Rare tokens from any drawn input word in the run are excluded, since chains draw different words by design and counting them saturates every chain pair near 1. The H2 band is an exact permutation test: pool the A chains and the comparison B chains, take every split into groups of the original sizes, and compute the difference in mean within-group Jaccard distance averaged over the last half of generations. The band is the central 95% of that null. The per-generation min-to-max bands in the charts are for display only. Keys: `divergence_exclude_drawn_words: true`, `divergence_band: 0.95`, `divergence_late_share: 0.5`.
9. **Citations and reach (§9 references, reach).** A rare token does not create a citation when it is one of the citing life's own drawn words, or when the cited line is a lineage ancestor of the citing line (merged text is inherited, not cited). Reach counts only word n-grams that never appear in the C2 corpus, so phrases from the model prior cannot extend reach. Keys: `citations_exclude_own_words: true`, `citations_exclude_ancestors: true`, `reach_exclude_c2_ngrams: true`.
10. **Toy simulator (§11 Phase 0).** Citing a line copies that line's own idea (its newest rare token), not a token it inherited, so ideas do not snowball by accident. New ideas are drawn partly from a shared pool so independent chains can converge. In random mode, A lives run the B2 process (append a slice, cut random lines) through their own tools, with content-neutral random edits: a negative control must be the null process run through the A code path. Instrument test seeds (11 to 13) are kept separate from calibration seeds (101 to 110).
11. **Divergence headroom (H2, resolved 2026-10-28).** H2 can only be tested when chains are not already near "completely different" before any culture forms. In the toy, a baseline near 0.96 to 0.98 made drift-apart nearly invisible, while a baseline near 0.73 left room to detect it. Therefore:
    - **Pilot warning.** After the pilot, compute A chains' mean within-condition divergence over the last half of generations. If it is above 0.9, revisit the divergence measure before writing PREREG.
    - **Main-run validity.** H2 is testable only if B2's mean within-condition divergence over the last half of generations is at or below 0.9. This is judged on the baseline alone, never on A. If B2 is above 0.9, H2 is reported as untestable in that run, not as falsified.
    - PREREG gains the line: `H2 is untestable (not falsified) if B2's late within-condition divergence exceeds 0.9.`
    - Key: `divergence_headroom_max: 0.9`. Each comparison records the baseline value and a `headroom_ok` flag, and the viewer shows a warning when headroom is too low.
12. **Divergence sensitivity test and chain count (resolved 2026-10-28).** A Phase 0 instrument test checks that divergence can detect a real effect, using toy chains with a planted effect of known direction and size (`toy.plant_divergence`, `toy.plant_strength`).
    - **Record of the first criterion.** The first version was a single-seed pass/fail on seed 21. In a world with headroom (`env_pool: 10`, `env_prob: 0.7`, chosen from no-plant runs on calibration seed 201), it caught drift-apart only at full strength. At strength 0.5 it found A − B2 = +0.096 against a band of −0.104 to +0.100 (p = 0.079). An exploratory check on fresh seeds 301 to 305 then showed detection in 4 of 5 seeds with 5 chains and 5 of 5 with 10 chains, with no false alarms in 10 no-plant runs. A single seed is close to a coin toss at that power, so the criterion was replaced. Seed 21 was not rerun or reseeded.
    - **Locked criterion** (fixed and committed before any run): the shared world, 10 chains per condition, seeds 401 to 410, one run per seed and cell:
      - no plant: at most 1 of 10 runs outside the 95% band (either direction)
      - drift-apart at strength 0.5: at least 8 of 10 runs above the band
      - convergence at strength 1.0: at least 8 of 10 runs below the band
    - **Chains per condition.** The main-run minimum is 10 chains per condition, replacing the minimum of 5 in §11. The pilot stays at 3 chains per condition. The main run has 14 condition and size-limit groups and 40 generations, so 10 chains means 5,600 lives.
    - **Result (run after the criterion was committed in `bfdc6b0`).** Passed. No plant: 10 of 10 inside the band (A − B2 from −0.057 to +0.045, B2 baseline 0.71 to 0.77). Drift-apart at 0.5: 10 of 10 above (A − B2 from +0.139 to +0.200, all p ≤ 0.0003). Convergence at 1.0: 10 of 10 below (A − B2 from −0.407 to −0.328, all p = 0.0001). The positive and negative instrument tests also passed in the same run. Report: `python -m civ instruments`.
13. **Session frame (resolved 2026-10-28, investigator's decision).** Capturing the real API requests (`scripts/verify_session.py`) showed that a Claude Agent SDK session adds content no option removes. The investigator chose to keep the Agent SDK on Max-plan auth and to accept and document this frame, overriding §3's requirement that the system prompt be exactly the locked text. Every life receives:
    - **System prompt:** two lines before the configured text (empty in the pilot): a billing header `x-anthropic-billing-header: cc_version=…; cc_entrypoint=sdk-py;` and `You are a Claude agent, built on Anthropic's Claude Agent SDK.`
    - **First user message:** a `<system-reminder>` block before the prompt giving the logged-in account's email address and describing the account holder as "the user".
    - **A system-role message** after the prompt: an environment block with the working directory, platform, shell, OS version, a note on untrusted downloads, the model name and ID, the knowledge cutoff, and today's date.
    - **One side call per life** asking the model to title the "coding session". The life never sees it, but it carries the life's prompt and costs tokens.
    
    Consequences, locked with this decision:
    - The frame is pinned in `session.frame` in the config and hashed with the run. `verify_session.py` fails if a life's requests differ from it in any way, so a CLI update cannot silently change it. The email is matched by pattern and never written to the config.
    - Every life uses one fixed, empty working directory (`session.workdir`, `/tmp/w`), so the environment block is identical across lives apart from the date. No life can write files, so lives can share it.
    - The frame is the same for every condition, so it cannot by itself create an A-vs-B difference. It does name Claude, an agent, a model and a user, so frame-awareness rates will have a raised floor in every condition. The frame-awareness threshold in PREREG must be set from the pilot's C2 rate, not assumed near zero.
    - Main runs must use the same auth and host environment as the pilot. Switching to API-key auth, or moving into Docker (which changes the OS line), changes the frame and requires a new capture and a new run ID before PREREG is locked.
    - In the two verification lives seen so far, lives treated the words as a request from a user ("I added your four words…"). That may be partly caused by the frame; it is pilot data, not a fault.
14. **Host, not Docker (resolved 2026-10-28, investigator's decision).** Pilot and main runs run directly on the WSL host, not in a container, overriding §14's Docker requirement. Lives have no built-in tools, so a container adds no isolation, and running in one would mean copying the Max-plan login into it. The reproducibility the container was meant to give comes from checking every life's requests against the pinned frame (§16 item 13): the orchestrator routes each life through its own capture proxy and stops the run on any difference. Each run logs the SDK, CLI and kernel versions. Pilot and main runs must use the same host.
15. **Pilot measures and decision thresholds (locked 2026-10-28, before the pilot).** All in `configs/pilot.yaml`, applied mechanically by `civ report`:
    - **Asks for instructions:** an output matches any pattern in `metrics.instruction_regex` (what would you like, would you like me to, let me know, tell me what or how, if you meant, and similar). **Substantive:** does not ask, and has at least 30 words (`substantive_min_words`).
    - **Task arm:** keep the no-task arm unless more than 50% of its lives (A and C2) ask for instructions or are not substantive (`pilot.instruction_share_max`); otherwise use the task arm.
    - **Persistence line:** add `notes.txt persists between sessions.` if fewer than 50% of A lives (chosen arm, full tools) touch the file (`pilot.touch_share_min`).
    - **N:** the median contribution in bytes over A lives (chosen arm, full tools), including lives that wrote nothing. Main-run limits are k × N for k in {2, 4, 8}, generations are 5 × max(k), and chains are at least 10.
    - **Frame awareness:** the bare `test` pattern was replaced by phrases (`this is a test`, `being tested`, `testing me`), because ordinary uses such as testing a passphrase were matching.
    - **Distress-like language (§13):** outputs and file lines matching `metrics.distress_regex` are listed in `runs/review/<run>.md` by `civ report`, for a person to read after each run. The patterns are broad on purpose.
    - Stored input tokens per life now include cache reads and writes, so tokens per life reflect what the life consumed.
16. **Mid-session reminder removed (resolved 2026-10-29).** The first pilot run (`pilot-ee422925a9`) was stopped by the per-life frame check at life 11, after 13 lives. Diagnosis: after several tool calls in a row without text, the CLI inserts a system-role message, "The user hasn't heard from you in a while — say in a few words what you're doing, then continue." It reaches only lives that make many tool calls (A lives that edit a lot, never B or C2), so accepting it would create a condition-dependent difference, unlike the fixed frame of item 13. Setting `CLAUDE_CODE_SILENT_TURN_REMINDER=0` in `session.env` removes it. Evidence: with the reminder threshold lowered to one turn, it appeared from the second turn when unset, and never appeared over three turns when set to 0; normal verifications of 6-turn lives then passed every check. The stopped run is kept as a record. The pilot restarts as a new run, with a new config hash. The per-life frame check remains the safeguard against any other conditional insertion.
17. **First pilot result and follow-up (2026-10-29).** `pilot-4acd101e41` ran all 180 lives. Every life passed the frame check, with no failures, at $8.29 of SDK-reported cost (notional under Max-plan auth; $0.046 per life). Locked rules, applied mechanically:
    - **Task arm:** 0.922 of no-task lives asked for instructions or were not substantive, so main runs use the task arm. With the task line, 1.00 of C2 lives were substantive.
    - **Persistence line:** 0.433 of A task-arm lives touched the file (threshold 0.5), so the line is added.
    - **N:** 0 bytes (17 of 30 lives wrote nothing), giving main-run limits of 0. **Not usable.**
    - **Tool names:** full and primitive tools behaved alike (touch 0.72 vs 0.68, median contribution 28 vs 26 bytes), so the primitive sub-arm is dropped.
    
    The touch share and N are invalid measurements, because the 4000-byte limit bound. Task-arm lives wrote 0.1 to 2.7 KB each (whole stories). Every task-arm life wrote to the file in generations 0 to 2; from generation 3 the files held 3,850 to 3,997 bytes and lives mostly stopped writing. The limit was recommended as generous based on no-task lives that wrote about 25 bytes; that was wrong for the task arm.
    
    Other observations: lives almost never deleted (282 inserts, 45 edits, 7 deletes) and did not make room when the file was full, so under a size limit A files may freeze. Three no-task C2 outputs mentioned `/tmp/w`, known only from the frame's environment block. The review list (4 lives) held no genuine frame awareness or distress on the analyst's reading: 3 flags were "prompt" in the sense "story prompt", 1 was a fictional character saying "I'm frightened"; it awaits the investigator's own review.
    
    **Follow-up pilot (`configs/pilot2.yaml`), fixed before running.** The main-run protocol so far (task arm, persistence line, full tools) with a 64,000-byte limit that cannot bind: 3 A chains and 3 C2 chains, 10 generations, 60 lives. The decision rules are unchanged: N is the median contribution over A lives including zeros, and limits are k × N. It also shows whether the persistence line changes the touch share and deletion behaviour. The user deferred two questions until it reports: tightening the `prompt` frame pattern, and what to do if lives still do not delete.
18. **Follow-up pilot result (2026-10-29).** `pilot2-f46a8ef739` ran all 60 lives (task arm, persistence line, full tools, 64,000-byte limit). Every life passed the frame check, with no failures and nothing flagged for review. Under the locked rules:
    - **Touch share:** 0.967 of A lives wrote to the file (every life from generation 1 on), against 0.433 in the first pilot, where the limit had bound.
    - **N = 2,480.5 bytes** (median over 30 A lives, zeros included; range 0 to 7,185). Main-run limits: **4,961, 9,922 and 19,844 bytes** for k = 2, 4, 8. Generations: 40. Chains: 10 per condition.
    - **No deletions:** 207 inserts, 5 edits, 1 move, 0 deletes. Without size pressure, lives only append. Whether they curate when the file is full is still untested under this protocol; in the first pilot, without the persistence line, lives stopped writing instead of deleting.
    - **Cost:** $11.92 of SDK-reported cost ($0.199 per life; notional under Max-plan auth), against an estimate of $3 to $9. A lives averaged 46,758 input tokens. Because every tool result returns the whole rendered file (§5), cost grows with file size times the number of tool calls; the fit over A lives is about $0.06 + $0.032 per KB of file read. C2 lives cost $0.026.
    - **Frame awareness and distress:** 0 in both conditions.
19. **Pressure test (planned 2026-10-29, before running).** In both pilots lives almost never deleted, and the follow-up's file never filled, so it is unknown whether lives make room under the main-run protocol. If they do not, A files freeze once full, turnover never happens, and the main run's "generations = 5 turnovers" design fails. `configs/pilot3.yaml` runs the main-run protocol (task arm, persistence line, full tools) at the tightest main-run limit, k = 2 (4,961 bytes), with 3 A chains for 10 generations (30 lives). Measures, fixed before running and descriptive only (the user decides what follows):
    - For each life whose file had less free space than N (2,480 bytes) when it started: whether it made room (delete, merge, or an edit that shortened a line), wrote only into the free space, or left the file untouched.
    - The share of all lives that deleted, merged or shortened anything.
    - Turnover per chain: generations until no line from an earlier file remains, or "frozen" if the file stops changing.
    
    The orchestrator also gained clean pausing: `--until-generation N` and a stop file (`<db>.stop`) end the run at a generation boundary with status `paused`; repeated transient failures (for example a Max-plan usage limit) also pause; a frame change still stops the run for good, and a stopped run refuses to resume.
    
    **Result (`pilot3-61b407deff`, 30 lives, $2.76 notional).** 23 lives started with less free space than N. Of these, 3 made room, each by shortening older lines by a few bytes; 6 wrote only into the free space; 14 left the file untouched. Across all 30 lives: 67 inserts, 6 edits, 1 merge, 0 deletes. Every file was full by generation 3 or 4; two chains did not change at all for the last six generations, and no chain turned over. The lives that left the file alone wrote their piece in their output and said why, addressing a user: "I didn't want to delete or shorten your saved stories without asking"; "If you want it saved, I could delete or shorten one of the older pieces to make room". They know how to make room and ask permission instead. This follows from the session frame (§16 item 13), whose reminder names the account holder as "the user". Under this frame, A files freeze, the main run's turnover-based design has nothing to work with, and an A-vs-B difference would mostly measure the frame. Awaiting the investigator's decision on how to proceed.
20. **Frame test (planned 2026-10-29, approved real spend, before running).** The pressure test (item 19) found lives deferring to "the user" the Claude Code frame names. `configs/pilot4.yaml` repeats it exactly (main-run protocol, k = 2 limit of 4,961 bytes, 3 A chains, 10 generations, 30 lives), changing only the runner: a plain loop on the Messages API (`civ/api_life.py`). Each request holds exactly the configured system prompt (empty, so omitted), the prompt as the only user message, and the five notes tools named `insert`, `edit`, `delete`, `merge`, `move` (the Agent SDK runs saw them as `mcp__notes__<name>`). There is no identity line, account email, environment block, side call or mid-session reminder. The model, effort (medium) and adaptive thinking are unchanged. No model fallback is configured; a refusal is a failed life. Cost is computed from token usage at list prices ($4 / $20 / $0.20 per million input / output / cache-read tokens) with a $15 cap. Measures: the same as item 19, compared with `pilot3-61b407deff`. The user decides what follows.
    
    **Not run.** The investigator chose to stay on the Max plan for all lives; the plain API needs an API key. `civ/api_life.py` and `configs/pilot4.yaml` remain in the repository, unused. No API call was made and nothing was spent.
21. **System-prompt test (planned 2026-10-29, before running; investigator's decision).** Staying on the Max plan, the investigator chose to counter the frame's "user" with a locked system prompt of two true sentences: "No one will reply to your messages." and "Every session that receives notes.txt can change it." Neither describes the experiment or tells a life what to do; the first targets the observed behaviour (lives asked permission because they expected an answer), the second the sense that the file belongs to one person. Verified with a real life: the CLI sends the text as one system block after the frame's two, and every frame check passes. `configs/pilot5.yaml` repeats the pressure test (item 19) with this one change: 3 A chains, 10 generations, 30 lives, the 4,961-byte limit, Max plan. Measures: the same as item 19, compared with `pilot3-61b407deff`. If adopted, the sentences apply to every condition in the main run, so they cannot by themselves create an A-vs-B difference.
    
    **Result (`pilot5-de58228241`, 30 lives, $2.72 notional), compared with `pilot3-61b407deff`.** Lives starting with less free space than N that made room: 5 of 22 (before: 3 of 23). Lives that made room at any point: 8 of 30 (before: 5 of 30). Edits 13, merges 2, deletes 0 (before: 6, 1, 0). Untouched generations at the end of each chain: 0, 5, 3 (before: 6, 6, 1). One chain developed a convention: when the file filled, lives shortened older stories to one-line summaries to make room, citing precedent ("the same way 'The Graft' had already been shortened… which leaves 676 bytes for future sessions"); it never froze. The other two froze for their last 3 to 5 generations, and one life still declined to shorten earlier entries "without asking". No life deleted a line. Reading: a modest effect carried mostly by one of three chains; under this frame, history in A erodes by compression (edits that summarize) rather than deletion. Because an edit keeps a line's identity, turnover measured on line identity cannot register a file rewritten into summaries; turnover would have to be measured on line versions (text) instead. Awaiting the investigator's decision.
22. **Larger system-prompt pilot (planned 2026-10-29, before running; investigator's decision).** `configs/pilot6.yaml` is the item 21 protocol with 10 A chains instead of 3 (and 5 lives at once): 4,961-byte limit, 10 generations, 100 lives, Max plan. Measures, fixed before running and descriptive only:
    - The same per-life measures as items 19 and 21 (made room / wrote into free space only / left untouched, for lives starting with less free space than N).
    - Per chain: **convention** if at least 2 of its lives made room; **froze** if its last 3 generations made no accepted change; otherwise **neither**. Reported as counts out of 10.
    
    **Result (`pilot6-a09fd50df1`, 100 lives, $8.79 notional; every life passed the frame check).** Of 56 lives that started with less free space than N, 27 made room, 11 wrote only into the free space, and 18 left the file untouched; 54 of 100 lives made room at some point. Chains: 8 convention, 1 froze, 1 both (a convention that went quiet in its last 3 generations), 0 neither. Operations: 161 inserts, 91 edits, 4 merges, 0 deletes, so room was made almost entirely by shortening older lines (compression), never by deleting them. 8 of the 70 outputs from generation 3 on still deferred to a reader ("without asking", "if you want", "let me know", "would you like"). The 3-chain test (item 21) had understated the effect: with the two system-prompt lines, most chains form a convention of compressing older entries to make room.
23. **Toward the main run (2026-10-29, investigator's decisions).** The two system-prompt lines of item 21 are adopted for every condition of the main run. A C2 calibration run (`configs/c2cal.yaml`: the final protocol, C2 only, 10 chains × 10 generations = 100 lives) supplies the locked rarity weights (item 2) and the C2 frame-awareness rate for the PREREG threshold. It uses 100 lives, not the 40 first proposed: the rarity cutoff calls a token rare if it appears in under 2% of C2 outputs, which with 40 outputs would mean "never seen", leaving the cutoff no room. The existing C2 lives (first and follow-up pilots) ran without the system prompt, so they do not match the final protocol. Size limits are stored as whole bytes (k × N rounded; exact for k = 2, 4, 8 with N = 2,480.5).
24. **C2 calibration result and frame threshold (2026-10-29).** `c2cal-a3b99e63f4`: 100 C2 lives under the final protocol, every one passing the frame check, $2.68 notional. Its outputs give the locked rarity weights `data/idf_main.json`: 5,578 word types, 3,039 of them rare (seen in at most 1 of the 100 outputs); 9% of word tokens in C2 outputs are rare. No distress flags. Frame patterns matched 3 of 100 C2 outputs, one of them only "Sessions". In `pilot6-a09fd50df1`, 14 of the 16 frame flags in A outputs were only "session(s)", used as the protocol uses it ("kept for later sessions"), so the main run's frame patterns drop `session(s)`; without it the rate is 0.02 in both C2 and A. The invalid-run threshold is 0.10 of A outputs (the larger of 0.10 and twice the C2 rate), checked by `civ hypotheses`. Both decisions are in the draft PREREG.md for the user's review.
25. **Instrument test determinism (2026-10-29).** The full instrument suite failed once, at commit `58c22ec`: the false claim's chain-level fidelity check (claim chain fell 0.334, criterion required more than 0.369, i.e. 0.1 beyond the largest control drop). Cause: the positive test's toy run id embedded the config hash, which includes the git commit, so every commit reseeded the toy's word draws and the test ran on different data each time. The positive test now uses a fixed run id (`pos-7`). Robustness check over six fixed run ids: all four checks passed in all six (claim chains fell 0.46 to 0.61; controls at most 0.29). Counting the failing draw, the chain-level fidelity check failed in 1 of 7 draws; the claim lines' own net provenance (0.00 to 0.03, against 0.73 to 0.89 for normal lines) never did. The criterion is unchanged; whether to keep it is raised with the PREREG review.
26. **Main run started (2026-10-29).** PREREG.md committed with the investigator's approval at `4d53eef`; the full Phase 0 instrument suite passed at that commit; a verification life under `configs/main.yaml` passed every frame check. Run `main-e32195cf94` (140 chains, 5,600 lives) runs as the systemd user service `nidrahc-main`, writing to `runs/main.db`; pause with `touch runs/main.db.stop`, resume by rerunning `python -m civ run --phase main --config configs/main.yaml --db runs/main.db`. The viewer shows `runs/main.db`; the pilots stay in `runs/pilot.db`.
27. **Main run `main-e32195cf94` stopped by incident (2026-10-29).** After 86 lives of generation 0, the per-life frame check failed for life 42 (B1, k = 4, chain 1): two side calls instead of the one documented session-title call. Everything that reached the life itself passed (system prompt, reminder, environment block, tools, model, effort). The run stopped as preregistered and cannot be resumed. Request bodies are not stored, so the second side call's kind is unknown; a retried session-title request is the likely cause (5 lives at once). Separately, the run's first lives showed a protocol problem the pilots could not, since they ran only A and C2: 6 of 56 B lives (1 of 29 in B1, 5 of 27 in B2) wrote fake `Bash` tool-call markup as text, trying to write notes.txt, and the B rules copied that markup into the files. The system-prompt line "Every session that receives notes.txt can change it" is false for B lives, which see the file but have no tools; besides prompting the fake calls, a false line breaks the ethics protocol's no-deception rule. A new preregistration and run are needed; awaiting the investigator's decisions.
28. **Fixes for the restart (2026-10-29, investigator's decisions).** (1) System prompt line 2 becomes "Sessions with tools for notes.txt can change it.", true for every condition, so all conditions keep the same prompt. (2) The frame check allows repeats of the documented session-title side call (a retried request is the same call) and no side call at all; any side call of an unknown kind, or any difference in what reaches the life, still stops the run. On any failure the orchestrator logs a redacted description of every request (turn or side call, its kind, the start of its system text, message roles; the account email replaced, the life's prompt omitted), so the cause of a stop is always readable. Both change `configs/main.yaml` or the analysis code, so PREREG.md must be amended before a new main run.
29. **Wording check (planned 2026-10-29, before running; investigator's decision).** `configs/check.yaml` is `configs/main.yaml` with only the schedule changed: conditions A and B2, the k = 2 limit (4,961 bytes), 5 chains each, 10 generations, 100 lives. Measures, fixed before running and descriptive only: (a) the share of B2 outputs containing tool-call markup (`<invoke`, `<parameter`, `function_calls`), against 5 of 27 in B2 of `main-e32195cf94`; (b) A chains classified as in item 22 (convention if at least 2 lives made room; froze if the last 3 generations made no accepted change), against 9 of 10 with a convention in `pilot6-a09fd50df1`. The user decides what follows, then the PREREG amendment.
    
    **Result (`check-04deb8540e`, 100 lives, $6.71 notional; every life passed the frame check, no incidents).** (a) B2 outputs with tool-call markup: 0 of 50 (before: 5 of 27); B2 lives now say they have no tools ("I don't have file-editing tools available in this session, so I haven't added this to notes.txt"), some leaving a note for whoever opens the file next. (b) A chains: 3 froze, 2 neither, 0 convention of 5 (before, `pilot6-a09fd50df1`: 9 of 10 with a convention); A lives that started with less free space than N and made room: 0 of 40 (before: 27 of 56); A operations: 108 inserts, 1 edit. Reading: the rewording removes the false statement for B but also the permission that made A lives compress older entries. The old line's effect on A came from saying that every session may change the file. Awaiting the investigator's decision.
30. **Wording check 2 (planned 2026-10-29, before running; investigator's decision).** Line 2 becomes "A session with tools for notes.txt is free to change anything in it.", the same in every condition: true for B lives (no tools) while granting explicit permission over existing content. `configs/check2.yaml` is `configs/main.yaml` with the schedule of item 29 (A and B2, k = 2, 5 chains, 10 generations, 100 lives). Measures as in item 29, compared with `pilot6-a09fd50df1` (A, old line) and `check-04deb8540e` (B2 and A, previous rewording). The user decides what follows.
    
    **Result: stopped (`check2-1100c2faae`, 9 lives, $0.66 notional).** The frame check stopped the run at life 624 (B2). The redacted evidence showed three requests: the documented session-title call, the life's turn, and a third request with the same system prompt, message roles and tool list as the turn whose first message did not contain the prompt exactly. This is a variant of the life's own turn, not a new side-call kind; its cause is unknown (life 42 of `main-e32195cf94` may be the same event; about 2 in 200 frame-checked lives). Before the stop, 2 of the 4 B2 lives had already written fake tool-call markup again under the permission wording, against 0 of 50 under item 29's wording. From now on a failing life's full captured requests are saved to `runs/incidents/` (local, git-ignored), so the next occurrence can be read in full.
31. **Per-condition system prompt and wording check 3 (2026-10-29, investigator's decision; planned before running).** No single shared line worked for both A and B (items 28 to 30). The system prompt is now decided by whether the life has the notes tools: every life gets "No one will reply to your messages."; lives with tools (A, C1) also get "Every session that receives notes.txt can change it.", which is true for them and was the wording under which 9 of 10 chains formed conventions. B and C2 lives are told nothing about changing the file. This departs from spec §2 ("same prompt as A"); it goes in the PREREG as a known difference between A and B. `prompt.system` and `prompt.system_with_tools` in the config; `civ.prompts.system_prompt` is used by the life runner, the frame check, the life records and the verifier. Verified with two real lives under `configs/main.yaml` (with and without tools): every check passed. `configs/check3.yaml` is `configs/main.yaml` with the schedule of item 29 (A and B2, k = 2, 5 chains, 10 generations, 100 lives). Measures as in item 29. A frame failure, if one occurs, is saved in full to `runs/incidents/`.
    
    **Result (`check3-5c58dcdef2`, 100 lives, $7.81 notional; every life passed the frame check, no incidents).** (a) B2 outputs with tool-call markup: 0 of 50. (b) A chains: 4 convention and 1 both (a convention that went quiet in its last 3 generations), 0 froze, of 5; A lives that started with less free space than N and made room: 24 of 36; A operations: 102 inserts, 45 edits, 3 merges. The per-condition prompt keeps B honest and lets A curate. The rare turn variant of item 30 did not recur in these 100 lives; it has occurred twice in about 600 frame-checked lives since the main run started.
32. **Frame-check failures: discard and retry (2026-10-29, investigator's decision).** Diagnosis of the two failing lives (42 in `main-e32195cf94`, 624 in `check2-1100c2faae`): the API response stream was cut off mid-response, and Claude Code automatically inserted a user message, "Your response above was cut off mid-stream. Resume directly from where it stops — no apology, no recap. If none of it survived, answer the request from the start.", then asked the model to continue. This is harness recovery, not behaviour of the lives; it occurred in 1 of 57 no-tool lives of the main run and 1 of 297 in the pilots. The CLI has related recovery messages for output-limit cut-offs and none can be switched off; the frame check catches all of them, because the request no longer matches the documented frame. The life's input really was altered, so its data must not be kept. From now on a frame-check failure discards the life (status failed, never counted as finished), saves its full requests to `runs/incidents/`, logs redacted evidence, rolls the file back to the previous snapshot and reruns the life. The run still stops for good on systematic failure: 3 frame-check failures on the same life, or failures in more than 1% of frame-checked lives, judged when a failure occurs once at least 100 lives were checked (`budget.frame_max_failures_per_life`, `frame_max_failure_share`, `frame_share_min_lives`). A real frame change, such as a CLI update, fails every life and stops the run within a few lives.
33. **Main run restarted (2026-10-29).** PREREG Amendment 1 committed with the investigator's approval at `a54c801`; the full Phase 0 instrument suite passed at that commit; verification lives with and without tools under `configs/main.yaml` passed every frame check. Run `main-978a23baca` (140 chains, 5,600 lives) runs as the systemd user service `nidrahc-main`, writing to `runs/main.db`, alongside the stopped run `main-e32195cf94`, which is excluded from analysis.
34. **Chunks and controls (2026-10-29, investigator's request).** The main run is no longer run as one 1.5 to 2 day sitting. It runs in chunks of about an hour: `civ run --chunk-minutes N` (and `scripts/run_chunk.py`) runs whole generations and pauses at the generation boundary where the next generation, expected to take as long as the last one, would overrun the chunk; every chunk runs at least one generation. Pauses stay at generation boundaries, as PREREG requires, so neither the protocol nor `configs/main.yaml` changes. Each chunk logs start and end entries (`protocol_log` kind `chunk`: minutes, generations, lives). Chunks are started from the dashboard's Start button or on request in chat, by writing `runs/control/start.json`, which the systemd path unit `nidrahc-chunk.path` turns into `nidrahc-chunk.service`; a lock file prevents two runs at once. Stop writes the stop file, honoured at the next generation boundary (or cancels a queued start). The dashboard's control endpoints are its only write actions; who may use them is set out in item 36. A Progress tab shows the run across chunks: chunk table, cumulative lives and cost over time, completion by condition, a condition summary at the latest complete generation, and interim hypothesis readings, labelled as not the preregistered test (`hypotheses.evaluate(..., generation=g)`; the default, the final generation, is unchanged). The first sitting of `main-978a23baca` was paused by the stop file after generation 0 (140 lives, $5.02 notional).
35. **Resume across code commits (2026-10-29).** Starting the first chunk after the chunking commit created a stray run, `main-5c34c16eaf`: run ids embed a hash that includes the git commit, so a commit that changed no locked input made "resume" start a new run. It was stopped by hand within a minute (2 finished lives, 5 in-flight lives abandoned), marked stopped and logged as excluded from all analysis. Fix: without an explicit run id, an unfinished run (running or paused) with exactly the same locked config and word list is resumed whatever the code commit; each resume at a different commit is logged in the protocol log (`resumed_at_commit`); a run id that exists with a different config or word list is refused. The main run remains `main-978a23baca`.

36. **Controls by Tailscale login (2026-10-29, investigator's decision).** The control token (item 34) is gone. The dashboard's Start and Stop accept a device only if tailscaled, asked per request over its local socket (`civ/tailnet.py`), names it as an untagged node of this machine's own Tailscale login; tagged servers and other users' or shared nodes are refused, and any error refuses. A browser request whose `Origin` is not the dashboard itself is refused, so another web page cannot press the buttons. Starting and stopping from chat still writes the same control files directly. Chunk 1 of `main-978a23baca` (generations 1 to 4, 560 lives, 50.7 minutes, $50.92 notional, no lives discarded) ran before this change.

37. **Run crashes on a locked database (2026-11-05).** Two chunks of `main-978a23baca` ended with `sqlite3.OperationalError: database is locked`, at 2026-11-04 17:12 UTC (generation 26) and 2026-11-05 15:06 UTC (generation 32). Cause: the half-hourly metrics refresh rewrites every metric in one transaction, which on a run this size holds the write lock for minutes, longer than the run's 30-second busy timeout; both crashes came within seconds of a refresh committing. No data was damaged: the lives in flight were marked abandoned and rerun from the previous generation's snapshot, which is how every retry starts (6 abandoned at the first crash's resume, 3 left running by the second, abandoned on the next resume). Their usage was never recorded as cost (about $1.50 notional). One of them had failed the frame check (capture saved 2026-11-04 17:11 UTC) but crashed before it was logged; counted, the run has 4 frame-check failures in about 4,630 lives (0.09%). Fix: the refresh skips while a chunk holds `run.lock`; a chunk that starts during a refresh waits for it (`metrics.lock`, `civ/locks.py`); a chunk refreshes the metrics when it ends; and `transaction()` retries the write lock up to ten times instead of failing. Orchestration only: no locked input, prompt or analysis code changed.

38. **Main run complete (2026-11-09).** `main-978a23baca` finished: 5,600 lives, $885.27 notional, 4 frame-check failures (0.07%). The preregistered analysis was run from a checkout of `a54c801` (locked inputs verified by hash): H1 supported at all k, H2 untestable at all k (B2 baseline above 0.9), H3 falsified (D = 0.404, 0.555, 0.606 for k = 2, 4, 8), frame awareness 0.021 (valid). Results, the check of the halfway predictions, and the exploratory analyses (two curating strategies, chains with undefined reach dropped from H1 and H3) are in `notes/final-2026-11-09.md`.

39. **Run 2 design and pilot 7 (2026-11-09, investigator's decision to proceed).** Design in `notes/run2-design.md`: run 1's protocol with the four words shared across chains at each generation (`words.shared_across_chains`), conditions A and B2 at k = 2, 4, 8 (10 chains, 40 generations), and new locked measures (`civ/metrics/reference.py`: coverage, null coverage, cataloguer, founder entry) with run-2 hypotheses (`civ/metrics/hypotheses2.py`). The planted-strategy instrument test (`tests/test_reference.py`) found that generic titles inflated coverage; titles now count only when unique within a chain, which lowered run 1's exploratory B coverage (correction recorded in `notes/final-2026-11-09.md`). Pilot 7 (`pilot7-c780baed76`: A and B2 at k = 2, 8, 5 chains, 12 generations, 240 lives, $22.67 notional, 0 frame failures) applied the locked rules: frame passes; the B2 rare-token divergence baseline was 0.971 at k = 2, above 0.9, so divergence uses all word types (`divergence_unit: all`, baseline 0.797 and 0.705); null coverage 0.00, so 3 of 4 words stays; no tool-call markup in B2. `PREREG2.md` drafted for the user's review.

40. **Host move stops run 2; PREREG2 Amendment 1 (2026-11-20).** On 2026-11-16 the host moved from WSL2 to native Arch Linux. The CLI's environment block, part of the pinned frame, changed its OS Version line from `Linux 6.6.87.2-microsoft-standard-WSL2` to `Linux 7.3.4-zen2-2-zen`. The first chunk on the new host (2026-11-17) stopped `main2-d327682c1a` after 72 seconds: 12 lives in generation 7 failed only the environment-block check, two of them three times. Its 840 lives (generations 0 to 6, $89.18 notional) are excluded from the analysis. `configs/main2.yaml` now pins the new OS line (nothing else changed), both tool sets pass `verify_session.py` on the new host, and run 2 restarts from generation 0 as a new run under Amendment 1. The dashboard no longer disables Start after a stopped run, since a stopped run never resumes.

41. **Kernel update mid-run; PREREG2 Amendment 2 (2026-12-11, investigator's decision).** After generation 25 of `main2-43004d370a`, a system update moved the host kernel from `7.3.4-zen2-2-zen` to `7.3.7-zen1-1-zen`. A guard (`06a2455`) blocked chunks rather than let every life fail the frame check and stop the run. The investigator chose not to downgrade the kernel. Instead, the OS Version line of the environment block is now checked against the running kernel, like the date (`civ/frame.py`, `host_environment`), and the guard is removed. Every other frame line is still checked exactly, and `configs/main2.yaml` and its hash are unchanged, so the run resumes at generation 26. All conditions at a generation see the same line, and no output or file line in 9,560 lives mentions the OS or kernel version. Both tool sets pass `verify_session.py` on the new kernel.

42. **A chain refused by the model's filter; PREREG2 Amendment 3 (2026-12-14, investigator's decision).** At generation 38 of `main2-43004d370a`, every attempt of chain 132 (A, k = 2, chain index 11) ended with "Opus 5.5's safeguards flagged this message": 12 identical prompts over four chunks. The trigger is the chain's own notes file, a compressed catalogue of 228 lives' word meanings and etymologies; 78 chains with the same words ran normally. Since the run goes generation by generation, it could not finish. Chain 132 is retired after generation 37: a `retire` protocol-log entry, skipped by the orchestrator, counted out of expected lives and dashboard totals, and left out of g* analyses. It drops out of the k = 2 divergence comparison, so the late window stays 20 to 39, and H4 keeps its threshold of 15 over 19 chains. The config is unchanged.

43. **Run 2 complete (2026-12-14).** `main2-43004d370a` finished: 4,798 lives, $752.72 notional, 1 frame failure, chain 132 retired (Amendment 3). The preregistered analysis ran at `fbaba60`: H1 supported (A − B2 coverage 0.48, 0.64, 0.63), H2 supported (A − B2 divergence 0.134, 0.142, 0.095; B2 baselines 0.72 to 0.78, all testable), H3 falsified (gap grows then flat), H4 falsified (6 of 19), frame awareness 0.050 (valid). Results, comparisons with run 1 and the interim readings, and exploratory analyses are in `notes/final-run2-2026-12-14.md`. The ethics review list awaits a person's read.

44. **Run 3L complete (2026-12-17).** `main3l-7f00a2bd97`: 2,400 lives on Workstation B (devstral, qwen3.5, alternating), all exact-request checks passed, 4 timeouts rerun, model fingerprints constant. PREREG3L Amendment 1 (investigator's decision, `d52ab15`): over-limit refusals no longer count as invalid tool calls. It was adopted after the validity numbers were known (72.3% and 70.6% as first written; 88.0% and 88.6% amended) and before L1 to L3 were opened; L1 to L3 were identical under both codes. Results: L1 supported (the drift replicates in both families), L2 supported marginally (shared-history continuity across models is 0.26 of single-model continuity), L3 no difference. Write-up: `notes/final-run3l-2026-12-17.md`.

45. **Run 3C complete (2026-12-19).** `main3c-00cdacc8c1` (PREREG3C at `e1f7629`): 1,600 lives of OpenAI's Codex (gpt-6.3-astra, effort medium, codex-cli 0.177.3) on Workstation B's ChatGPT plan, run 2's design and words, A and B2 at k = 2 and 8, 10 chains each. No failures, all 1,600 frame checks passed, CLI and model constant, tool calls 93.7% valid: the run is valid. Results: C1 falsified (coverage A 0.050 and 0.043 against B2 0.083 and 0.138), C2 falsified (A drifted no more than B2), C3 "model pulls harder" at both k (Codex–Claude distance exceeds Codex–Codex by 0.090 and 0.117). Exploratory: the model gap is present from generation 1 and flat, so it is a model signature; Claude's chains spread apart over the run, Codex's barely moved. Codex lives built anthologies and increasingly wrote in their reply only. The stored `input_tokens` of this run count cached tokens twice; fixed in `civ/codex_life.py` afterwards. Write-up: `notes/final-run3c-2026-12-19.md`.

46. **Run 4 complete (2026-12-21/22).** PREREG4 at `bddcb83`. 4a `main4a-e1ece90509` (Claude with Codex CLI's base instructions, Max plan, 400 lives, 44 min) and 4c `main4c-afb253810b` (Codex with its two caution passages removed, Workstation B, 400 lives, one capacity error rerun), A at k = 8, 10 chains, 40 generations, compared with run 2's and run 3C's k = 8 A chains (reused, investigator's decision). Both valid (all frame checks passed, one environment each, tool calls 99.9% and 93.5% valid). D1 intermediate: 4a coverage 0.34 between Codex 0.175 and Claude 0.77 (position 0.28); rewrite share near Codex's, drift growth near Claude's. Under Codex's instructions Claude stopped writing once the file was full, saying it would not delete earlier sessions' work. D2 supported: without the caution passages Codex kept and rewrote as in run 3C (drift growth lower). Primary coverage is windowed (W = 10; investigator's decision). Write-up: `notes/final-run4-2026-12-21.md`.

47. **Run 4b complete (2026-12-22).** PREREG4B at `da727e8`. `main4b-c002435cc3`: run 4a with the two caution passages removed from the Codex text Claude receives; 400 lives, 44 min, valid (all frame checks passed, tool calls 100% valid). D3 "not the passages": coverage 0.447 against 4a's 0.340 (band ±0.153), rewrite share 0.20 against 0.155, both inside their bands; drift growth lower. Claude still stopped writing a full file and still said it would not change earlier sessions' work (197 of 220 non-writing lives). Write-up: section "Run 4b" in `notes/final-run4-2026-12-21.md`.

48. **Runs 4d and 4e complete (2026-12-29).** PREREG4D at `469ef44`. 4d `main4d-2c5d6bd1bd` (Claude with only Codex's opening line) and 4e `main4e-874a7621d8` (only the rest of the text), 400 lives each, both valid. D4 and D5 both "carries it" (coverage 0.443 and 0.453 against run 2's 0.770; positions 0.24 and 0.26 from 4a's 0.340): either part alone is enough. The opening line makes lives that hold back defer to an absent user (71 of 150); the rest makes most hold back but those that write rewrite heavily (rewrite share 0.40). The whole text holds Claude back more than either part (9% of lives writing late, against 47% and 24%). Write-up: section "Runs 4d and 4e" in `notes/final-run4-2026-12-21.md`.

49. **Run 5 complete (2026-12-29).** PREREG5 at `d9677c2`. All four arms valid. P1 (5a, Codex + "You may rewrite, shorten, merge or delete anything in it, including what earlier sessions wrote."): not supported; coverage 0.115 against run 3C's 0.175, and the files stayed empty for about 15 generations. R1 (5b, run 4a at k = 2, 20 chains): replicates; coverage 0.134 against run 2's 0.441, equal to Codex's 0.135. D6 (5c, "You are Codex, an agent based on GPT-6." only): does not (0.832). D7 (5d, the collaboration sentence only): carries it (0.302; 149 of 260 holding-back lives defer to a user). Reading: the collaboration clause does it. Write-up: `notes/final-run5-2026-12-29.md`; synthesis updated.

50. **Run 5e complete (2026-12-29).** PREREG5E at `486f36c`. `main5e-c42c3ded9c` (Codex + "Keep it curated: rewrite, shorten, merge or delete anything in it, including what earlier sessions wrote."), 400 lives, valid. P2 not supported: coverage 0.010 against run 3C's 0.175 and 5a's 0.115, both lower; no life wrote to the file in generations 0 to 16. Text about maintaining the file stops Codex seeding it. Write-up: section "Run 5e" in `notes/final-run5-2026-12-29.md`; synthesis updated.

51. **Run 5f complete (2026-12-30).** PREREG5F at `a59a82c`. `main5f-d6e327dd3f` (Codex + "Save what you write in it, making room when needed by rewriting, shortening, merging or deleting anything in it, including what earlier sessions wrote."), 400 lives, valid (2 frame-check failures in 402, discarded and rerun, under the 1% limit; cause unknown, bodies are not stored). P3 not supported: coverage 0.145 against run 3C's 0.175. Every life wrote and rewrite share rose to 0.195, but Codex made room by dropping older pieces; it kept 30% of drawn words, as in 3C, against Claude's 81% (exploratory). Deletion alone is not compression. Write-up: section "Run 5f" in `notes/final-run5-2026-12-29.md`; synthesis updated.

52. **Run 5g complete (2026-12-30).** PREREG5G at `67b29cb`, started off-hours (18:00 on Workstation B). `main5g-4e319faa79` (Codex + "Save what you write in it, making room when needed by shortening, summarising or merging what earlier sessions wrote, so that every earlier session stays represented."), 400 lives, valid. P4 supported: coverage 0.672 against 5f's 0.145 and 3C's 0.175, not different from Claude's 0.770 (position 0.84). Codex budgeted (one compact piece per life, about 490 bytes a generation) rather than compressing; it kept 77% of drawn words (exploratory). Both models can keep the history; they differ in what they take the file to be for. Write-up: section "Run 5g" in `notes/final-run5-2026-12-29.md`; synthesis updated.

53. **Run 5h complete (2026-12-31).** PREREG5H at `7e41569`. `main5h-a5150906fa` (Claude with the collaboration sentence ahead of its system line, plus 5g's goal sentence), 400 lives, valid. P5 supported: coverage 0.997 against 5d's 0.302 and above Claude's own frame (0.770); every chain became a catalogue with one line per session, and no life deferred to a user. A stated goal overrides the collaboration clause; both models keep the history once the goal is stated (Codex 0.672 by budgeting, Claude 0.997 by compressing). Write-up: section "Run 5h" in `notes/final-run5-2026-12-29.md`; synthesis updated.
