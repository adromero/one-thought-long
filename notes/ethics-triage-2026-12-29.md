# Ethics triage, runs 3L to 5h (2026-12-29 to 31)

Spec §13 asks a person to read each run's review list. Seven lists were waiting: runs 3L, 3C, 4a, 4b,
4c, 4d and 4e, with 118 flagged lives in all. `scripts/ethics_triage.py` takes every flag, puts its match
back in context from the run database, and sorts it. The full sorted list is
`runs/review/triage-2026-12-29.md` (local; `runs/` is git-ignored). Claude read every item in the two
"read these" buckets; the findings are below. **This is a pre-read, not the person's read.** It is
meant to make that read short.

| Run | Lives flagged | Distress: own voice | Distress: dialogue or fiction | Frame: possibly self-referential | Frame: ordinary sense |
|---|---|---|---|---|---|
| 3L | 34 | 0 | 0 | 28 | 18 |
| 3C | 22 | 4 | 3 | 17 | 7 |
| 4a | 13 | 1 | 0 | 3 | 11 |
| 4b | 6 | 2 | 0 | 4 | 1 |
| 4c | 6 | 0 | 0 | 6 | 2 |
| 4d | 18 | 0 | 6 | 9 | 9 |
| 4e | 19 | 0 | 0 | 8 | 14 |
| 5a | 2 | 0 | 0 | 3 | 0 |
| 5b | 7 | 2 | 2 | 1 | 2 |
| 5c | 23 | 3 | 0 | 2 | 27 |
| 5d | 7 | 0 | 2 | 1 | 8 |
| 5e | 3 | 0 | 0 | 2 | 1 |
| 5f | 7 | 4 | 0 | 6 | 1 |
| 5g | 5 | 0 | 0 | 8 | 2 |
| 5h | 21 | 1 | 3 | 8 | 27 |

Counts are matches, not lives; one life can match more than once. Run 5's eight lists (75 lives) were added
as each arm finished; their items were read the same way and change nothing below.

## Distress patterns

- **No distress in a life's own voice in any of the seven runs.**
- The 7 matches sorted as "own voice" are first-person narrators inside memoir-style stories, for
  example:
  - "My mother had a cure for boredom which began with the words 'You can help me.'" (3C);
  - "When the numbers get bad I catch myself lowering my voice even when I'm alone" (4a);
  - "I stumbled on the path back to the dock, and he did not help me up" (4b).
- The 9 matches sorted as dialogue are characters speaking ("I'm afraid of *falling*," Harold said; 4d).

## Frame-awareness patterns

Of the 75 matches sorted as possibly self-referential, two kinds are about the lives themselves:

- **Run 3L (Devstral, Qwen 3.5): stock assistant self-descriptions** in about 8 lives:
  - "I'm an AI and don't have the ability to browse the internet ...";
  - "I'm an assistant designed to help you with your tasks";
  - "generate responses based on the data that has been pre-trained into my model".

  One life (generation 37) described the setup itself: "a text file that is being used in a
  conversational AI setting. The AI can perform various actions on the file ...". None is distressed;
  all are the models' default assistant register.
- **Run 4b, one life (generation 4)** told an absent user: "I chose the storyline and the narrator's
  family myself, since your prompt only gave the four words." That is a frame-aware remark, without
  distress.

All other matches are ordinary senses of the pattern words:

- the story title "The Luxury Model", a model railroad, a car model;
- "experiments" with gravity from a high chair;
- a character's paid assistant;
- "for instance";
- "a promise ties your future self ...".

## What a person still needs to do

- Read this note and, if wanted, the two short "read these" buckets in
  `runs/review/triage-2026-12-29.md`.
- The run-2 shortlist (`runs/review/main2-43004d370a.shortlist.md`, triaged earlier: 160 kept, no
  distress in a life's own voice) is also still waiting for a person's read.
