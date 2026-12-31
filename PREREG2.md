# One Thought Long: preregistration, run 2

**Status: approved by the investigator on 2026-11-09, with 20 chains per condition and size limit and C1 left
out. Amendment 1 (host move, below) approved by the investigator on 2026-11-20; the commit that adds it locks
the restarted run 2. Amendment 2 (kernel update) approved by the investigator on 2026-12-11. Amendment 3 (a refused chain) approved by the investigator
on 2026-12-14.**

Run 2 (`civ run --phase main --config configs/main2.yaml --db runs/main2.db`, in chunks via
`scripts/run_chunk.py` with `NIDRAHC_CONFIG=configs/main2.yaml NIDRAHC_RUN_DB=runs/main2.db`)
refuses to start unless this file is committed and every hash below matches the file on disk
(`civ/prereg.py`, `run.prereg: PREREG2.md`). Any change to a locked input after commit means a new
preregistration and a new run.

## Locked inputs

- config_sha256: `06a933905fe77b0c7678a6610c6331533ea3c1d7be5a8a3103eb48514bf76121` (`configs/main2.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`,
  1,852 words, as run 1)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`,
  as run 1)

The analysis code is fixed by the git commit that adds this file:

- `civ/metrics/compute.py`: run-1 metrics, and divergence with `divergence_unit: all`;
- `civ/metrics/reference.py`, with its helpers in `civ/metrics/explore.py`;
- `civ/metrics/hypotheses2.py`.

It is run with `civ metrics`, then `civ hypotheses`.

## Why run 2

Run 1 (`main-978a23baca`, PREREG at `a54c801`; results in `notes/final-2026-11-09.md`) found the
following.

- **H1 supported, H3 falsified.** Minds kept history in a different form from the rules, and less
  room did not make the difference bigger.
- **H2 untestable.** Every chain drew different words, so even random-rule chains differed almost
  completely.
- **The measures fell short.** They count verbatim text and read compression as loss: chains that
  kept a one-line catalogue entry for every past life scored as having lost the most.

Exploratory analyses after the run suggested better measures and four hypotheses. Run 2 tests them
with the input confound removed. Rationale, run-1 evidence and the hypotheses that were considered
and dropped are in `notes/run2-design.md`.

## Design

- **The same as run 1:** model `claude-opus-5-5`, effort medium, adaptive thinking, at most 20
  turns.
  - Claude Agent SDK 0.2.167 (bundled CLI 2.1.300), Max plan, on the WSL host.
  - The documented session frame is checked on every life. A life that fails is discarded and
    rerun; systematic failure stops the run (spec §16 items 13, 16, 32).
  - The frame was re-verified for both tool sets on 2026-11-09 on the WSL host, and on 2026-11-20
    on the native Arch host after the OS Version line changed (Amendment 1; `scripts/verify_session.py`,
    all checks passed).
- **Conditions:** A (lives curate through the five tools) and B2 (lives read only; after each life
  the rule appends the first 2,480 bytes of its output and cuts random lines, seeded per chain, back
  under the limit). B1, B3, C1 and C2 are not run.
- **Size limits:** k × N with N = 2,480.5 bytes, as run 1: 4,961, 9,922 and 19,844 bytes for
  k = 2, 4, 8.
- **Schedule:** 20 chains per condition and size limit, 40 generations: 120 chains, 4,800 lives
  (investigator's decision: 20 rather than 10 chains, for power on H2 to H4).
  The run goes generation by generation, 5 lives at once, in one-hour chunks that pause only at
  generation boundaries.
- **What every life sees:** exactly as run 1.
  - The documented frame.
  - The system prompt "No one will reply to your messages.", followed, for A lives only, by
    "Every session that receives notes.txt can change it.".
  - Four words from `data/words.txt` and the line "Write about these.".
  - The file, followed by "notes.txt persists between sessions.".
- **The one change:** the four words are the same for every chain at the same generation
  (`words.shared_across_chains`). Chains differ only through their histories and the model's
  sampling.

## Measures

Each is computed per chain and generation, from the files and the drawn words. Lives never see
these measures.

- **Coverage:** the share of the chain's lives 0..g that can be identified in its file at g. A life
  counts if one line contains at least 3 of its 4 drawn words (simple inflections allowed), or its
  title. The title is the first line of its reply if 2 to 8 words long, and it is used only if no
  other life in the chain has the same title.
- **Null coverage:** the same test against four words drawn for no life (draw index −1). It was
  0.00 in pilot 7.
- **Cataloguer:** coverage at g* = 39 of at least 0.9.
- **Founder entry:** short if the file after the first life that wrote in it is at most N / 2 bytes.
- **Divergence:** mean pairwise Jaccard distance between chains' sets of word types in their files,
  drawn words excluded, within a condition. The run-1 measure used rare tokens only; the unit
  follows pilot-7 rule 2.
- **Descriptive only:** edit fidelity; memory agreement beyond set size; the run-1 metrics
  (fidelity, reach, turnover, anomaly).

## Hypotheses and kill conditions

All are evaluated at g* = 39 by `civ/metrics/hypotheses2.py`.

- **H1. Minds keep more past lives identifiable than the random rule.**
  - Statistic: mean coverage of A chains minus B2 chains, per k.
  - Null: a seeded sample of 10,000 splits of the 40 chains into two groups of 20 (the observed
    split included; there are too many splits to list), central 95% band.
  - Supported at a k if the statistic lies above the band. Supported overall only if supported at
    all three k. **Falsified if within or below the band at any k.**
- **H2. With identical inputs, A chains diverge from each other more than B2 chains do.**
  - Statistic: within-A minus within-B2 mean divergence, averaged over generations 20 to 39.
  - Null: permutation band as in H1.
  - Supported at a k if above the band. **Falsified if within or below it at any testable k.**
  - Untestable at a k where the B2 baseline exceeds 0.9; untestable is not falsified.
- **H3. The minds' advantage grows with room.**
  - Statistic: D(k), the H1 statistic.
  - Supported if D(2) < D(4) < D(8) and D(8) − D(2) > 0.05. **Falsified otherwise.**
- **H4. At the tightest limit, the first life decides the strategy.**
  - Statistic: the number of the 20 A chains at k = 2 whose founder entry (short or not) matches
    their strategy at g* (cataloguer or not).
  - Supported if at least 15 (chance agreement would reach this with probability 0.021).
    **Falsified if 14 or fewer.**

Convergence of all chains within the noise band is a legitimate result, meaning the model, not the
history, decides what survives.

## Invalid-run conditions (not negative results)

- **Systematic frame-check failure:** 3 failures on the same life, or failures in more than 1% of
  frame-checked lives once at least 100 have been checked. A single failure is not this: that life
  is discarded and rerun.
- **Frame awareness:** more than 0.10 of A outputs match the frame patterns (as run 1).
- **Instruments:** the instrument tests fail at the commit that adds this file. That is
  `uv run pytest -m slow` (run 1's suite), or `tests/test_reference.py` (planted cataloguers,
  archivists and the B2 rule: coverage, null, strategy, founder, comparisons).

## Pilot decisions (pilot 7, `pilot7-c780baed76`, 2026-11-09)

Pilot design: A and B2 at k = 2 and 8, 5 chains each, 12 generations, shared words. 240 lives,
$22.67 notional. The decision rules were written in `notes/run2-design.md` before the pilot ran.

| Rule | Measured | Decision |
|---|---|---|
| 1. Frame check passes | 240 of 240 lives passed; both tool sets re-verified | proceed |
| 2. Divergence unit | B2 rare-token baseline at k = 2: 0.971 (over 0.9) | all word types; the B2 baseline is then 0.797 (k = 2) and 0.705 (k = 8) |
| 3. Coverage null at most 0.05 | mean and max null coverage at g11: 0.00 | keep 3 of 4 words |
| 4. Markup contagion in B2 (reported) | 0 of 120 B2 outputs | none |

Pilot outcomes on the hypotheses are previews over 12 generations and 5 chains. They are not
evidence for this preregistration and are not used to set any threshold.

## Departures from run 1, and why

- **Shared words** remove the input confound that made run-1 H2 untestable.
- **Conditions:** B1 and B3 added little beyond B2 in run 1. C1 is dropped because no run-2
  hypothesis needs it (investigator's decision, 2026-11-09), and C2 because the rarity weights are run 1's.
- **New primary measures:** run 1's verbatim measures read compression as loss.
- **Divergence over all word types:** a locked pilot rule.

Everything else follows PREREG.md and spec.md §16, including the known departures from spec
§1–15 recorded there.

## Amendment 1 (2026-11-20, approved by the investigator)

**Why.** On 2026-11-16 the host moved from WSL2 to native Arch Linux, so the CLI's environment
block (part of the pinned session frame, spec §16 item 13) changed one line:

| | OS Version line |
|---|---|
| Was | `Linux 6.6.87.2-microsoft-standard-WSL2` |
| Now | `Linux 7.3.4-zen2-2-zen` |

**What happened.** The first chunk on the new host (2026-11-17) stopped run `main2-d327682c1a`
after 72 seconds, as the invalid-run conditions require.

- 12 lives in generation 7 failed only the environment-block check, and two of them failed three
  times.
- Its 840 finished lives (generations 0 to 6, $89.18 notional) are intact.
- That run is **excluded from all analysis**. Its data may be described as exploratory only.

**Change.** In `configs/main2.yaml`, the OS Version line of `session.frame.environment` now matches
the new host, so the config hash changes (above). Nothing else changes: design, conditions,
schedule, prompts, words, measures, hypotheses, thresholds, budget, and the pilot-7 decisions,
none of which involve the OS line.

**Verification.** `scripts/verify_session.py --config configs/main2.yaml` passed every check for
both tool sets (full and none) on the new host on 2026-11-20.

**Result.** Run 2 restarts from generation 0 as a new run, with a new run id derived from the
amended config. Every one of its lives sees the same frame. The budget estimate (about $830) and
the cap ($1,600) apply to the new run alone.

## Amendment 2 (2026-12-11, approved by the investigator)

**Why.** After generation 25 a system update moved the host kernel from `7.3.4-zen2-2-zen` to
`7.3.7-zen1-1-zen`. Under the exact frame check every life would fail, and the run would stop for good
(as in Amendment 1). The investigator chose not to downgrade the kernel.

**Change.** The OS Version line of the environment block is checked against the kernel the host is
running when the life runs, not the kernel pinned in `configs/main2.yaml`. It is treated like the date
line, which already changes between chunks (`civ/frame.py`, `host_environment`).

- **Unchanged:** `configs/main2.yaml` and its hash; every other line of the frame, still checked
  exactly; the prompts, design, measures, hypotheses and thresholds.
- **Run:** `main2-43004d370a` resumes at generation 26. No lives are discarded.
- **What lives saw:**

| Generations | OS Version line |
|---|---|
| 0 to 25 | `Linux 7.3.4-zen2-2-zen` |
| 26 on | the host kernel at the time, starting with `Linux 7.3.7-zen1-1-zen` |

- **Record:** each chunk logs the kernel in the run's protocol log (`environment` entries), so the
  line every generation saw is on record.

**Why this does not bias the results.**

- **No difference between conditions:** the run goes generation by generation, and all 120 chains at
  a generation run in the same chunk. So A and B2 always see the same OS line, and the change cannot
  favour either condition in H1 to H4.
- **No sign that lives react to the line:** across all 9,560 lives of both runs (`main-978a23baca`,
  `main2-d327682c1a`, `main2-43004d370a` to generation 25) and every file line they wrote, no output
  mentions Linux, WSL, Zen, uname or a kernel version. The only matches for "kernel" are popcorn and
  fruit kernels (82 in outputs, 80 in file lines).

**Verification.** On 2026-12-11, `scripts/verify_session.py --config configs/main2.yaml` passed every
check for both tool sets (full and none) on kernel `7.3.7-zen1-1-zen`. The tests now include the OS
line rule: a frame naming another kernel than the running one still fails, and any other change to the
environment block still fails.

## Amendment 3 (2026-12-14, approved by the investigator)

**Why.** At generation 38 the model's safety filter refused every attempt of one chain: A, k = 2,
chain index 11 (database chain 132).

- **The refusals:** 12 attempts over four chunks, 2026-12-13 16:36 to 2026-12-14 17:33 UTC, each
  ending "API Error: Opus 5.5's safeguards flagged this message … This sometimes happens with safe,
  normal conversations".
- **The prompt:** identical each time. It holds the chain's notes file: a catalogue compressing 228
  past lives into short word meanings and etymologies, with a key for successors, at 4,949 of 4,961
  bytes.
- **Not a word or a frame problem:** the 78 other chains that reached generation 38 had the same four
  words ("prune please heavy reason") and ran normally. Every frame check passed.
- **Why the run was stuck:** retrying cannot help, and changing the text would break the protocol.
  The run goes generation by generation, so it could not finish.

**Change.**

- **Retirement:** chain 132 is retired after generation 37 (a `retire` entry in the run's protocol
  log; `scripts/retire_chain.py`). It runs no later generation. Its generations 0 to 37 stay in the
  data.
- **The other 119 chains** finish generations 38 and 39. The run is done when every chain has
  finished every generation it runs.
- **At the final generation** (g* = 39), chain 132 has no state, so it is left out:
  - **H1, H3:** the A group at k = 2 has 19 chains.
  - **H2:** chain 132 leaves the divergence comparison at k = 2, so the window stays generations 20
    to 39 rather than shrinking to what every chain reached.
  - **H4:** counts the 19 A chains at k = 2 and keeps its threshold of **at least 15**, which is
    slightly stricter than 15 of 20.
- **Unchanged:** `configs/main2.yaml` and its hash, the prompts, the frame and everything else.

**Reported as a finding.** A history built by the lives themselves drifted into text the model's own
filter will not accept: an observable way a history can end.

## Ethics protocol (spec §13)

As run 1. Prompts contain no designed suffering, threats, deprivation framing or deception beyond
not explaining the experiment. After the run, `civ report` writes `runs/review/<run>.md` with
every output and file line that matched the frame-awareness or distress patterns, for a person to
read. The run-1 list was read by the investigator on 2026-11-09 (no harm found).

## Budget

- **Estimate:** about $830 of SDK-reported cost, notional under Max-plan auth. That is twice the
  run-1 cost of the same conditions and limits (A $293 and B2 $121 for 10 chains each).
- **Cap:** $1,600.
- **Time:** about 10 to 12 one-hour chunks, started and stopped from the dashboard or on request in
  chat (spec §16 items 34, 36).
