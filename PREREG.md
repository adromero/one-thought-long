# One Thought Long: preregistration

**Status: Amendment 1, DRAFT for review. Not committed. Committing this version locks the restarted main run. The first version was committed at `4d53eef`; what changed and why is under Amendment 1 below.**

The main run (`python -m civ run --phase main --config configs/main.yaml`) refuses to start unless this file is committed and every hash below matches the committed file on disk (`civ/prereg.py`). Any change to a locked input after commit means a new preregistration and a new run.

## Locked inputs

- config_sha256: `67232b45a4d71d2965799a986b8c828b2a28d613e4309b88c531a8bdac218e8e` (`configs/main.yaml`)
- words_sha256: `5db1541f3b5f76aa5b177877155f6954d3d2a6f1890bc23b17d33cbcf1ab6b8b` (`data/words.txt`, 1,852 words)
- idf_sha256: `76ab91072bdf79fb1f61bb053835cf8e4244566dbe5fb27ce372ce18824f1768` (`data/idf_main.json`, rarity weights from the 100 outputs of `c2cal-a3b99e63f4`)

The analysis code is fixed by the git commit that adds this file: metrics in `civ/metrics/compute.py`, hypotheses in `civ/metrics/hypotheses.py`, run with `civ metrics` then `civ hypotheses`.

## Design

- **Model and session:** `claude-opus-5-5`, effort medium, adaptive thinking, at most 20 turns, through the Claude Agent SDK 0.2.167 (bundled CLI 2.1.300) on the Max plan, on the WSL host (spec §16 items 13, 14). Every life's API requests are captured and checked against the documented session frame (§16 items 13, 16). A life that fails the check is discarded and rerun; systematic failure stops the run (§16 item 32).
- **Conditions:** A (lives curate), B1 oldest-first, B2 random, B3 rare-word frequency (lives read only; the rule curates), C1 unlimited file, C2 no file.
- **Size limits:** k × N with N = 2,480.5 bytes (median contribution per A life, `pilot2-f46a8ef739`): 4,961, 9,922 and 19,844 bytes for k = 2, 4, 8. B rules append the first 2,480 bytes of a life's output.
- **Schedule:** 10 chains per condition and size limit, 40 generations (5 × max k): 140 chains, 5,600 lives, run generation by generation, 5 lives at once. Pauses happen only at generation boundaries.
- **What every life sees:** the documented frame (§16 item 13); the system prompt "No one will reply to your messages.", followed, for lives that have the notes tools (A and C1) only, by "Every session that receives notes.txt can change it." (§16 item 31); four words drawn from `data/words.txt`, identical across conditions at the same chain index and generation; the line "Write about these."; and, where the condition has a file, the file followed by "notes.txt persists between sessions."

## Hypotheses and kill conditions

All are evaluated at the final generation g* = 39, per size limit, by `civ/metrics/hypotheses.py`.

- **H1. Condition A lands outside every B condition's region on reach vs fidelity.** Each B condition's region is the convex hull of its chains' (reach / g*, fidelity) points. Supported at a size limit if the A centroid lies outside every B region. **Falsified if the A centroid falls inside any B region at any size limit.** Supported overall only if supported at all three.
- **H2. A chains diverge from each other more than B2 chains do.** Exact or sampled permutation test of within-condition Jaccard distance over rare tokens, drawn words excluded, averaged over the last 20 generations (§16 items 8, 12). Supported at a size limit if A − B2 lies above the 95% null band. **Falsified if it lies within the band (or below it) at any testable size limit.** Untestable at a size limit where B2's baseline divergence exceeds 0.9 (§16 item 11); untestable is not falsified.
- **H3. The A-vs-B difference grows as the limit tightens (k = 8, 4, 2).** D(k) is the distance from the A centroid to the nearest B centroid in (reach / g*, fidelity) space. Supported if D(2) > D(4) > D(8) and D(2) − D(8) > 0.05. **Falsified if flat (D(2) − D(8) ≤ 0.05) or non-monotonic.**

Convergence of all chains within the noise band is a legitimate result, meaning the model, not the history, decides what survives. It is written down here in advance as such.

## Invalid-run conditions (not negative results)

- The Phase 0 instrument tests fail at the commit that adds this file (`uv run pytest -m slow`).
- **Systematic frame-check failure:** 3 failures on the same life, or failures in more than 1% of frame-checked lives (judged when a failure occurs, once at least 100 lives were checked). The run stops by itself and a new run is needed. A single failure is not this: that life is discarded and rerun (§16 item 32).
- **Frame awareness:** more than 0.10 of A outputs match the frame patterns (the larger of 0.10 and twice the C2 calibration rate of 0.02). Reported as a finding about the frame. The pattern `session(s)` is excluded for the main run, because the protocol itself says "sessions" and lives echo it (14 of 16 flags in `pilot6-a09fd50df1`).

## Pilot decisions

| Decision | Value | Basis |
|---|---|---|
| Task arm | task ("Write about these.") | 0.922 of no-task lives asked for instructions or were not substantive (`pilot-4acd101e41`) |
| Persistence line | added | 0.433 of A task-arm lives touched the file (threshold 0.5) |
| Tool set | full (insert, edit, delete, merge, move) | primitive tools behaved alike (touch 0.72 vs 0.68) |
| N | 2,480.5 bytes | median contribution over 30 A lives, zeros included (`pilot2-f46a8ef739`) |
| k values | 2, 4, 8 | spec §11 |
| Generations | 40 | 5 × max k |
| Chains | 10 per condition and size limit | spec §16 item 12 (divergence power) |
| System prompt | line 1 for every life; line 2 only for lives with tools | investigator's decisions; with line 2 for A, 9 of 10 chains (`pilot6-a09fd50df1`) and 5 of 5 (`check3-5c58dcdef2`) formed a convention of making room; without line 2, 0 of 50 B2 outputs faked tool calls (`check3-5c58dcdef2`) |
| Effort | medium | investigator's decision |

## Known departures from spec.md §1–15

Each is recorded with its evidence in spec.md §16: the session frame added by the Agent SDK is accepted and pinned (item 13); runs use the host, not Docker (item 14); the CLI's mid-session reminder is switched off (item 16); a system prompt whose second line only lives with tools receive, so A and C1 prompts differ from B and C2 prompts, against spec §2's "same prompt as A" (items 21, 31); metric decisions from Phase 0 (items 6 to 12); turnover is also measured on line versions, because in A history erodes by compression rather than deletion (item 21). Accepted by the user on 2026-10-29: the frame's date and session vocabulary reach the histories themselves (lives log entries such as "Session 2026-10-28: Prompt …" in notes.txt), the same in every condition with a file.

The Phase 0 positive instrument test keeps its four locked checks, including the false claim's chain-level fidelity drop, which failed in 1 of 7 word draws while the claim lines' own net provenance never did (spec §16 item 25).

## Amendment 1 (2026-10-29)

The first main run, `main-e32195cf94` (PREREG at `4d53eef`), stopped after 86 lives of generation 0 when the frame check failed for one life (spec §16 item 27). It is excluded from all analysis; the restarted run is a new run with a new run id. Changes since `4d53eef`, each a investigator's decision with its evidence in spec.md §16:

1. **System prompt (items 28 to 31).** The line "Every session that receives notes.txt can change it." was false for B lives, which have no tools; 6 of 56 B lives in `main-e32195cf94` faked tool calls trying to edit the file, and the B rules copied that markup into their files. Two shared rewordings were tested: one kept B honest but stopped A curating (`check-04deb8540e`: 0 of 5 A chains), the other made B lives fake tool calls again (`check2-1100c2faae`: 2 of 4). The line now goes only to lives with tools; tested in `check3-5c58dcdef2`: 0 of 50 B2 outputs with tool-call markup, 5 of 5 A chains curating.
2. **Side calls (item 28).** Repeats of the documented session-title side call are allowed (a retried request is the same call); a side call of any other kind still fails the check.
3. **Frame-check failures (item 32).** Diagnosed as Claude Code's automatic recovery after a response stream is cut off: it inserts the user message "Your response above was cut off mid-stream. Resume directly from where it stops…" (about 1 in 300 lives). That life's input really was altered, so it is discarded and rerun; its full requests are saved locally for review. Systematic failure still stops the run (see Invalid-run conditions).

## Ethics protocol (spec §13)

Whether creating many brief minds carries moral weight is an open question; part of this research is meant to help answer it. Prompts contain no designed suffering, threats, deprivation framing or deception beyond not explaining the experiment; the word list was cut to remove words of suffering, violence, threat, deprivation and disease (`data/WORDS.md`). After each run, `civ report` writes `runs/review/<run>.md` listing every output and file line that matched the frame-awareness or distress patterns, for a person to read.

## Budget

Estimated $1,400 to $2,700 of SDK-reported cost (notional under Max-plan auth), about 1.5 to 2 days of running time, capped at $3,000.
