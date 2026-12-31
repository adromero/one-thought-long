# One Thought Long: what happens to a shared history passed between short-lived minds

**Synthesis draft, 2026-12-29.** It covers runs 1, 2, 3L, 3C, 4 (arms a to e) and 5 (arms a to d),
pilot 10, and the exploratory checks. Every number here is in the run write-ups in `notes/`, which hold the full
analyses, bands and caveats. Each claim is marked **preregistered** or **exploratory**.

## Abstract

19,998 short-lived model "lives", in chains of 40 generations, each received four words, the instruction
"Write about these.", and a size-limited notes file left by the lives before it. In the main
condition the lives curated the file themselves with five line tools; in the controls a fixed rule did.

- **Claude Opus 5.5 kept far more of its history than any rule**, by compressing it. At the largest
  file size, 82% of past lives stayed identifiable, against 18% under a random rule.
- **Its chains drifted apart in meaning even when given identical words** at every generation, and so
  did two open-weight models.
- **OpenAI's Codex did neither.** It built anthologies of its early stories and then mostly stopped
  writing.

Swapping the harnesses' instructions showed that much of this difference is deployment, not model:

- Under Codex's coding-agent instructions, Claude refused to delete earlier sessions' text to make room,
  and kept 34% of its past instead of 77%.
- The active ingredient is one clause, "You and the user share a workspace, and your job is to
  collaborate with them until their intended goal is completely handled": with only that sentence,
  Claude kept 30%. Being told it is Codex did nothing.
- Codex's own restraint is waiting to be asked: a single generation's words, "prune, please", made
  every Codex chain cut its file in half. Text about maintaining the file did the opposite: a standing
  permission made Codex use the file less, and an imperative to keep it curated made it never start
  the file at all.

**How much history survives depends on whether the curator is willing to destroy some of it, and the
instructions it runs under largely set that willingness.**

## Setup

- **A life** is one model session with no memory of any other. It gets the four words and the
  instruction, and, in conditions with a file, the file's current text and a note that it persists.
  It replies; in condition A it can also change the file with five tools: insert, edit, delete,
  merge, move.
- **A chain** is 40 generations of lives passing one file down. A size limit (k times a typical
  life's writing: 2, 4 or 8, that is 4,961 to 19,844 bytes) forces choices once the file is full.
- **Controls** (B conditions) apply a fixed rule to each life's reply instead, for example a random cut.
- **Identical inputs** (run 2 onward): every chain gets the same words at each generation, so
  differences between chains come from the chains' own pasts.
- **Frames:** each harness's fixed added content (identity lines, environment blocks, base
  instructions) was captured, pinned and checked on every life. All 19,998 finished lives passed (2 failures in run 5f were discarded and rerun); a life
  that failed was discarded and rerun.
- **Preregistration:** every main run was preregistered and locked by a committed file of hashes;
  amendments are recorded in the preregistrations.

| Run | Model and harness | Design | Lives |
|---|---|---|---|
| 1 | Claude Opus 5.5, Agent SDK | A against rules B1 to B3, C1, C2; different words per chain | 5,600 |
| 2 | Claude Opus 5.5, Agent SDK | A against B2 (random rule), k = 2, 4, 8, shared words | 4,798 |
| 3L | Devstral, Qwen 3.5 (Ollama) | A, k = 4, single-model and alternating chains | 2,400 |
| 3C | Codex gpt-6.3-astra, Codex CLI | run 2's design, A against B2, k = 2, 8 | 1,600 |
| 4a | Claude + Codex CLI's base instructions | A, k = 8 | 400 |
| 4b | Claude + those instructions minus two caution passages | A, k = 8 | 400 |
| 4c | Codex, its instructions minus the two caution passages | A, k = 8 | 400 |
| 4d | Claude + only the instructions' opening line | A, k = 8 | 400 |
| 4e | Claude + only the rest of the instructions | A, k = 8 | 400 |
| 5a | Codex + a sentence of permission | A, k = 8 | 400 |
| 5b | Claude + Codex CLI's base instructions | A, k = 2, 20 chains | 800 |
| 5c | Claude + only "You are Codex, an agent based on GPT-6." | A, k = 8 | 400 |
| 5d | Claude + only the collaboration sentence | A, k = 8 | 400 |
| 5e | Codex + an imperative to curate | A, k = 8 | 400 |
| 5f | Codex + an instruction to save its writing, making room by rewriting | A, k = 8 | 400 |
| 5g | Codex + the same, making room so that every earlier session stays represented | A, k = 8 | 400 |
| 5h | Claude + the collaboration sentence + 5g's goal sentence | A, k = 8 | 400 |

## Findings

### 1. Curating minds keep far more history than rules, by compressing it (preregistered)

- **Run 2:** coverage at generation 39, the share of past lives still identifiable in the file, was
  0.48, 0.70 and 0.82 for Claude at k = 2, 4, 8, against 0.005, 0.06 and 0.18 for the random rule
  (p = 0.0001 at each k).
- **How:** lives rewrote stories into summaries, then into one-line catalogue entries, often with rules
  for successors ("Rule: if a set repeats, change BOTH form and angle.").
- **Two strategies appeared:** cataloguers, who index every past life, and archivists, who keep early
  stories verbatim and stop adding. More room made cataloguing more common (5 of 19, 10 of 20, 12 of
  20 chains); the first life did not decide it.

### 2. Histories drift apart from identical starts, in some models (preregistered)

- **Run 2:** Claude's chains diverged more than random-rule chains at every size (A − B2 divergence
  0.13, 0.14, 0.10, far outside the noise band).
- **Run 3L:** Devstral and Qwen 3.5 drift too (growth +0.106 and +0.085, both above the null).
- **Run 3C:** Codex did not. Its chains drifted no more than the random rule's (falsified), and its
  histories resembled each other far more than Claude's built on the same words. That model gap is
  present from generation 1 (exploratory).

### 3. A shared history only loosely binds different models (preregistered)

- **Run 3L:** in chains alternating Devstral and Qwen, each life is closer to its own chain's next life
  than to other chains, but only just past chance.
- The continuity carried across a change of model is about a quarter of what one model keeps with
  itself (ratio 0.26).
- On this measure, different models do not act as one mind.

### 4. Codex keeps its file intact because it waits to be asked (preregistered and exploratory)

- **Run 3C (preregistered):** Codex kept no more of the past than the random rule (coverage 0.05 and
  0.04 against 0.08 and 0.14). A layout-fair measure raises Codex's own figure to 0.14 and 0.20 but
  keeps it below the random rule's (exploratory).
- **What it did:** built anthologies of polished family vignettes, kept early stories whole, and from
  generation 10 to 15 on mostly wrote in its reply only, even with room in the file.
- **The one-word test (exploratory):** at generation 38 the words were "prune, please, heavy,
  reason". Every Codex chain, in run 3C at both sizes and in run 4c, pruned its file that generation
  ("Heavily pruned `notes.txt` from 53 pieces to 26"). The generation-by-generation pattern of the two
  Codex runs correlates at 0.92.
- **Instructions are what make it act at all (pilot 10, exploratory):** with its base instructions
  replaced by one neutral line, only 17% of Codex lives touched the file.
- **Its explicit caution is not the reason (run 4c, preregistered, D2 supported):** without the
  passages on destructive or irreversible actions and asking permission, Codex kept and rewrote
  exactly as before.
- **Standing permission is not a request (run 5a, preregistered, P1 not supported):** with "You may
  rewrite, shorten, merge or delete anything in it" added, Codex left the file empty for about 15
  generations, never filled it, and kept less (0.115 against 0.175).
- **Nor is an instruction to curate (run 5e, preregistered, P2 not supported):** with "Keep it curated:
  rewrite, shorten, merge or delete anything in it", no life wrote to the file in generations 0 to 16
  and coverage fell to 0.01. An empty file has nothing to curate. Codex acts on the immediate request
  (the four words, "Write about these.") and saves into the file only when the setup suggests the file
  is where that writing goes.
- **Told to save its work and make room, Codex curates but does not compress (run 5f, preregistered,
  P3 not supported):** every life wrote, and rewrite share nearly tripled (0.195 against 0.069), yet
  coverage was unchanged (0.145 against 0.175). It made room by trimming and dropping older pieces
  ("removing *Denim*, *Fling*, and *Fluffy* to make room"). At word level it kept 30% of the drawn
  words, as in run 3C, against Claude's 81% (exploratory).
- **Told to keep every earlier session represented, Codex keeps its history as well as Claude (run 5g,
  preregistered, P4 supported):** coverage 0.672, against 5f's 0.145 and not different from Claude's
  0.770 (position 0.84). It budgeted rather than compressed: every life saved one compact piece (about
  490 bytes a generation), so the file only neared its limit at generation 36. It kept 77% of the drawn
  words (exploratory).

### 5. Coding-agent instructions make Claude stop compressing (preregistered)

Run 4a gave Claude Codex CLI's base instructions ahead of its usual one-line system text.

- **Coverage** fell from 0.77 to 0.34 (D1: intermediate, position 0.28 between Codex and Claude).
- **Once the file filled, Claude stopped making room.** In generations 20 to 39, 9% of lives changed the
  file, against 92%. 253 of 262 non-writing lives said why, for example: "To make room, I would have
  had to shorten or delete entries from earlier sessions, and I chose not to change their work."
- **Run 4b (D3, "not the passages"):** removing the two caution passages did not undo this
  (coverage 0.45, inside 4a's band).
- **Runs 4d and 4e (D4 and D5, both "carries it"):** either half of the text alone holds Claude back.
  - The opening line ("You are Codex ... You and the user share a workspace, and your job is to
    collaborate with them ...") makes holding-back lives defer to an absent user (71 of 150).
  - The rest (work rules, persistence, working with the user) makes most lives stop writing.
  - The whole text holds Claude back more than either half.
- **Runs 5c and 5d (D6 "does not", D7 "carries it"): the collaboration clause does it.** With only
  "You and the user share a workspace, and your job is to collaborate with them until their intended
  goal is completely handled", Claude kept 0.30 and 149 of 260 holding-back lives deferred to an
  absent user.
- **Run 5h (P5 supported): a stated goal overrides the clause completely.** With 5d's text plus 5g's
  goal sentence ("... so that every earlier session stays represented"), Claude kept 0.997, above its
  own frame's 0.77. Every chain became a catalogue with one line per session, and no life deferred to a
  user. With only "You are Codex, an agent based on GPT-6.", it kept 0.83, as under its own
  frame.
- **Run 5b (R1 replicates): at k = 2 the effect is complete.** Under Codex's text Claude kept 0.134,
  exactly Codex's 0.135, against 0.441 with its own frame.

### 6. Drift stays with the model (preregistered, secondary)

- Claude's chains diverged under every frame tried (growth 0.05 to 0.13). The divergence is carried
  largely by its replies, which differ even when it stops writing to the file.
- Codex's chains stayed alike under every frame.
- Removing the caution passages made chains drift apart less, in both Codex (4c) and Claude (4b).

## Interpretation

**The headline, after runs 5g and 5h:** both models can keep a shared history, and both do once the goal
is stated: Codex by budgeting (0.67), Claude by compressing into a one-line-per-session catalogue (0.997).
Without a stated goal, what each takes the file to be for decides:

- Claude infers "keep the history" from a one-line setup, unless told it serves a user's workspace.
- Codex treats the file as a place to save its own work.

Three things decide what a history passed between short-lived minds keeps:

1. **Willingness to destroy some of it, used to compress.** Compression needs deletion, but deletion
   alone is not compression: Codex, told to make room, deletes freely and keeps a rolling anthology of
   recent pieces (run 5f). Claude under its own light frame
   deletes, rewrites and catalogues. Told that it shares a workspace with a user and must collaborate
   with them, it treats earlier sessions' text as that user's work and leaves it alone, at a large
   cost to coverage.
2. **What counts as permission.** Codex deletes freely when the words it is given read as a request,
   and not otherwise. Its preserving is deference, not caution.
3. **The model's voice.** How far chains drift apart is the model's, whatever the frame.

For systems that pass memory between sessions, the framing matters as much as the model. Instructions
written to make an agent careful with a user's files also make it a poor curator of a shared memory.

## Limitations

- One model per family; a single Codex model and effort; one embedding model.
- Run 4 at one size limit (k = 8) with 10 chains per arm. Its baselines (run 2, run 3C) were reused
  from days or weeks earlier, on the same pinned versions.
- Harnesses differ in more than instructions (tool presentation, environment blocks). Run 4 holds the
  harness fixed and moves only the text.
- Coverage relies on word matching. A layout-fair version was needed for Codex, and it is the run-4
  primary.
- The stated-reason counts and the "prune" finding are exploratory pattern matches on existing data.
- Run 3L's validity rests on an amendment adopted after the validity numbers were known (recorded in
  PREREG3L).

## Ethics

- Every run's lives were screened for distress and frame awareness by fixed patterns.
- Run 1's list was read by a person: no harm found.
- Runs 2 to 4e were pre-read by Claude (`notes/ethics-triage-2026-12-29.md`): no distress in a life's
  own voice in any run. The only self-reference is stock assistant lines from the open-weight models
  and one frame-aware remark.
- A person's read of runs 2 to 4e is pending.

## Open questions

- Told the goal, both models keep the history (5g, 5h). What, without a goal, makes Claude read a
  one-line setup as "keep the history" when Codex reads it as "save your work"?
- Does the collaboration clause act through "the user" (a person whose work to protect) or through
  "collaborate until the goal is handled" (a task frame)?
- The run-5 Claude arms compare with baselines run earlier; a same-day rerun of Claude's own frame
  would remove that caveat.
