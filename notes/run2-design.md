# Run 2 design (draft, 2026-11-09)

Not yet a preregistration. This draft becomes `PREREG2.md` after the pilot, when its locked decision
rules have been applied. Every number from run 1 cited here is exploratory (see
`notes/final-2026-11-09.md`).

## Why a second run

Run 1 answered the spec's first question in rough form and could not answer the second.

1. **Do minds keep history differently from rules?** Yes. But the locked measures count verbatim
   text, so they read compression as loss. A reference measure designed afterwards suggests minds
   keep 5 to 11 times as many past lives identifiable.
2. **Do chains diverge by more than noise?** Untestable. Every chain got different words, so even
   B2 chains differed almost completely, leaving no room to measure more.

Run 2 makes the inputs identical across chains and tests run 1's exploratory findings with
measures locked in advance.

## Changes from run 1

- **Shared words:** every chain draws the same four words at the same generation
  (`words.shared_across_chains: true`). Differences between chains then come only from their
  histories and from sampling.
- **Conditions:** A and B2 at k = 2, 4, 8, with 20 chains each (investigator's decision 2026-11-09; the draft had 10),
  which is 120 chains.
  - B1 and B3 are dropped; run 1 showed they add little beyond B2.
  - C1 is dropped. It cost a third of run 1, and no run-2 hypothesis needs it (open decision for
    the investigator).
- **Everything else as run 1:**
  - model, effort and session frame;
  - prompts, including the per-condition system line;
  - N = 2,480.5 bytes, 40 generations, tools and schedule.
  - Same frame check and discard-and-retry. The run is chunked and resumable.
- **New locked measures** (`civ/metrics/reference.py`, validated on planted strategies before the
  pilot):
  - **Coverage:** the share of a chain's lives 0..g that can be identified in its file at g. A life
    counts if one line has at least 3 of its 4 words, or its title.
  - **Null coverage:** the same test against four words drawn for no life.
  - **Strategy:** a chain is a cataloguer at g39 if its coverage is at least 0.9. In run 1 this
    agreed with the fidelity split in 29 of 30 A chains; the exception was a catalogue that
    describes each piece without its words or title.
  - **Founder entry:** short if the file after the first life to write in it is at most N/2 bytes.
  - **Edit fidelity** (descriptive): how much of the file is still as its author wrote it.
  - **Memory agreement beyond size** (descriptive): do chains remember the *same* generations,
    beyond what sets of the same size would share by chance? Run 1: about 0 for A and B2.
- **Kept:** the locked run-1 metrics (fidelity, reach, divergence), for comparison.

## Hypotheses (draft)

All are evaluated at g* = 39, per k unless stated.

- **H1. Minds keep more lives identifiable than the random rule.**
  - Test: mean A coverage minus mean B2 coverage, against a 95% permutation band (labels shuffled
    across chains).
  - Supported if above the band at every k. Falsified if within or below it at any k.
  - Run 1 (exploratory, different words): A − B2 = 0.44, 0.64, 0.71.
- **H2. With identical inputs, A chains diverge from each other more than B2 chains do.** This is
  run 1's H2 with the input confound removed.
  - Test: within-condition Jaccard distance over rare tokens, drawn words excluded, last 20
    generations, permutation band, as in run 1.
  - Untestable at a k where the B2 baseline exceeds 0.9 (headroom rule, kept).
  - **Pilot rule for the unit:** if the pilot's B2 baseline with rare tokens exceeds 0.9, the
    unit becomes all word types (drawn words excluded).
- **H3. The minds' advantage grows with room.**
  - Test: the A − B2 coverage gap D(k).
  - Supported if D(2) < D(4) < D(8) and D(8) − D(2) > 0.05. Falsified otherwise.
  - Run 1 (exploratory, different words): against B2, 0.44, 0.64, 0.71; against the best B,
    0.42, 0.56, 0.65. This replaces run 1's H3,
    which run 1 falsified.
- **H4. At the tightest limit, the first life decides the strategy.**
  - At k = 2, a short founder entry goes with cataloguing at g39.
  - Supported if the founder entry and the final strategy agree in at least 8 of 10 A chains.
  - Run 1: 7 of 10, or 8 counting the catalogue the coverage measure misses. At k = 4 and 8 the
    founder predicted nothing (6 and 5 of 10), so H4 is limited to k = 2.

**Validity:** the same frame-check stop rules, and frame awareness at most 0.10, as in run 1.

## Things we will not test, and why

- **Scarcity sets when cataloguing starts.** This is true by construction: a chain can only be told
  apart as cataloguer or archivist once its file has overflowed, and bigger files overflow later.
- **Minds converge on a canon** (the same remembered generations). Run 1 showed no agreement beyond
  set size, so this is reported as a descriptive measure only.

## Pilot (pilot7)

- **Design:** A and B2 at k = 2 and 8, 5 chains each, 12 generations, shared words. That is 240
  lives, about $20 notional (run-1 early-generation costs). `verify_session.py` runs first.
- **Locked decision rules:**
  1. **Frame:** the frame check must pass on the current host and CLI.
  2. **Divergence unit:** the B2 baseline rare-token divergence over generations 6 to 11, at
     k = 2. If it is at most 0.9, keep rare tokens; otherwise use all word types.
  3. **Coverage null:** must be at most 0.05. Otherwise the reference rule tightens to 4 of 4
     words.
  4. **Markup contagion in B2** is reported, not a decision.

## Budget

60 chains × 40 generations is 2,400 lives.

| | Estimate (notional) |
|---|---|
| A (run-1 costs) | $293 |
| B2 (run-1 costs) | $121 |
| **Total** | **about $415**, cap $800 |
| With C1 | about $625 |

That is about 5 to 6 one-hour chunks.
