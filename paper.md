# One Thought Long: what short-lived language-model sessions keep of a shared notes file

A. Romero

December 2026

## Abstract

We studied how a written record changes when it is passed between language-model sessions that share no
memory. In each chain, 40 consecutive sessions ("lives") each received four random words, the instruction
"Write about these.", and a size-limited notes file left by the previous life, which it could edit with
five line-level tools. Across 19,998 lives in seventeen preregistered runs, we compared model curation with
fixed curation rules, compared models (Claude Opus 5.5, OpenAI's gpt-6.3-astra through Codex CLI, Devstral
and Qwen 3.5), and exchanged or edited the instructions each harness adds. With its own minimal frame,
Claude kept 82% of past lives identifiable at generation 39 in the largest file, against 18% under a
random rule, by rewriting entries into a catalogue. Chains given identical words diverged in meaning.
Codex in its own harness kept no more than the random rule and its chains stayed similar. When Claude
received Codex's base instructions, it stopped rewriting once the file was full and kept 34% of past
lives; a single sentence from those instructions, "You and the user share a workspace, and your job is
to collaborate with them until their intended goal is completely handled.", reduced it to 30%. Stating
the goal reversed both patterns: told that every earlier session should stay represented, Codex kept 67%
and Claude, under the same collaboration sentence, kept 99.7%. How much of a shared record survives
depended less on the model than on what the instructions led each model to treat the file as being for.

## 1. Introduction

Serial-reproduction experiments pass material from one person to the next and observe how it changes
(Bartlett, 1932). Transmission-chain and iterated-learning studies have since used the design to study
cultural evolution in the laboratory (Mesoudi and Whiten, 2008; Kirby, Cornish and Smith, 2008).
Language-model agents that work across sessions face a related problem. Each session starts without
memory of the last, and whatever continuity exists is carried by text the sessions leave for each other:
notes, logs, memory files. When that text has a size limit, each session decides what to keep.

We asked three questions. First, does a model curating a size-limited record keep more of its history
than fixed rules applied to the same writing, and does it keep it differently? Second, do records built
from identical inputs drift apart, and does that depend on the model? Third, when two models behave
differently, how much of the difference comes from the model and how much from the instructions its
harness adds?

## 2. Methods

### 2.1 Lives, chains and the notes file

A life is one fresh model session with no access to any other. It receives a system text, then a user
message containing four words drawn from a fixed list, the line "Write about these.", the current notes
file rendered with line numbers and a byte count, and the line "notes.txt persists between sessions."
The system text was "No one will reply to your messages." for every life, followed, for lives with file
tools, by "Every session that receives notes.txt can change it."

A chain is 40 generations of lives passing one file forward. The file has a size limit of k times a
typical life's contribution (N = 2,480.5 bytes, measured in a pilot); k = 2, 4 and 8 give limits of
4,961, 9,922 and 19,844 bytes. Lives edit the file only through five tools: insert, edit, delete, merge
and move a line. Every operation is validated against the limit, logged, and applied transactionally.
A life's reply is logged and never shown to another life.

From run 2 onward, all chains received the same four words at each generation, drawn from one fixed
sequence, so that differences between chains arise from the chains' own histories.

### 2.2 Conditions

In condition A, lives curate the file with the tools. In the B conditions, lives cannot write to the file;
a fixed rule appends part of each reply and evicts lines to stay under the limit. B2, used as the main
control from run 2 onward, evicts at random. Run 1 also included two further rules (B1, B3), a condition
with a primitive toolset (C1) and a no-file calibration condition (C2).

### 2.3 Models, harnesses and frame checks

Claude Opus 5.5 lives ran through the Claude Agent SDK (0.2.167, bundled CLI 2.1.300) on a subscription
login, with reasoning effort medium. The SDK adds a one-line identity ("You are a Claude agent, built on
Anthropic's Claude Agent SDK."), an environment block and a short context reminder. Codex lives ran through
`codex exec` (Codex CLI 0.177.3, model gpt-6.3-astra, effort medium) on a ChatGPT plan login. Codex adds
an 18,557-character base instruction text written for a coding agent, a permissions note, a tools note and
an environment block. The user's own Codex configuration, rules, skills and memories were excluded, and
Codex's shell, sub-agents, plugins and browser tools were disabled. Devstral and Qwen 3.5 (27B) ran through
Ollama with no harness text.

For every life, the requests sent to the model were captured on a loopback proxy (bodies only) and
checked against the documented frame for that harness: the fixed added text, the configured system text,
the prompt, and nothing after them except the life's own turns. A life that failed the check was discarded
and rerun from the previous generation's file; a run was to stop if failures were systematic (three on one
life, or more than 1% of lives). All 19,998 finished lives passed. Seven lives failed and were discarded and rerun: four in run 1 (one of
them cut off by a crash before its check was recorded), one in run 2 and two in run 5f.

### 2.4 Measures

Coverage is the share of a chain's lives 0 to 39 still identifiable in its file at generation 39. A life
counts as identifiable if three of its four words occur together. Runs 2 and 3C used a one-line test (or
the life's title); because Codex writes one vignette per word on separate lines, run 4 onward used a
windowed test (three of the four words within any 10 consecutive lines) as the primary measure and reported
the one-line test alongside. For both tests, a null computed with words that no life received stayed near
zero.

Rewrite share is the proportion of a chain's accepted file operations that are not inserts (edit, merge,
delete, move).

Drift growth is the change in a chain's mean meaning distance to the other chains of its group, from
generation 0 to the mean over generations 20 to 39. Each life's contribution (its reply with pasted tool
output removed, plus the text it wrote into the file) was embedded with nomic-embed-text and compared by
cosine distance.

Run 1 used two further measures: reach, how far back in the chain's history the file's content traces,
and fidelity, how much of that content is still in its author's wording.

### 2.5 Preregistration and analysis

Each main run had a preregistration, committed before the run started, that recorded the sha256 hashes of
its configuration, word list and rarity weights; the orchestrator refused to start a run whose inputs did
not match. Hypotheses, measures, tests and decision rules were fixed in the preregistration, and the
analysis code was fixed by the same commit. Group differences were tested against permutation nulls over
group labels (10,000 samples, two-sided 95% bands) unless stated otherwise. Comparisons in runs 4 and 5
used earlier runs as baselines (run 2 for Claude, run 3C for Codex), on the same model, SDK and CLI
versions. Three amendments to run 2 and one to run 3L are recorded in their preregistrations; the run-3L
amendment, which changed the tool-validity rule, was adopted after validity was known and before the
hypotheses were evaluated.

Analyses marked exploratory were not preregistered.

### 2.6 Runs

| Run | Lives | Design |
|---|---|---|
| 1 | 5,600 | Claude; A against rules B1 to B3, C1, C2; k = 2, 4, 8; different words per chain |
| 2 | 4,798 | Claude; A against B2; k = 2, 4, 8; 20 chains per cell; shared words |
| 3L | 2,400 | Devstral, Qwen 3.5, and chains alternating the two; A, k = 4 |
| 3C | 1,600 | Codex; run 2's design, A against B2, k = 2, 8; 10 chains per cell |
| 4a | 400 | Claude with Codex's base instructions ahead of its system text; A, k = 8 |
| 4b | 400 | As 4a, with two caution passages removed from the instructions |
| 4c | 400 | Codex with the same two passages removed from its own instructions |
| 4d | 400 | Claude with only the first line of Codex's instructions |
| 4e | 400 | Claude with all of Codex's instructions except the first line |
| 5a | 400 | Codex with a sentence permitting it to rewrite or delete file content |
| 5b | 800 | As 4a at k = 2, 20 chains |
| 5c | 400 | Claude with only "You are Codex, an agent based on GPT-6." |
| 5d | 400 | Claude with only the collaboration sentence of Codex's first line |
| 5e | 400 | Codex with an instruction to keep the file curated |
| 5f | 400 | Codex with an instruction to save its writing in the file, making room by rewriting |
| 5g | 400 | As 5f, making room so that every earlier session stays represented |
| 5h | 400 | Claude as 5d, plus 5g's sentence |

Runs 4a to 5h used condition A at k = 8 with 10 chains and 40 generations unless stated. Runs 1 to 3L ran
from October to December 2026; runs 3C to 5h ran in December 2026.

## 3. Results

### 3.1 Model curation against fixed rules

In run 1, every Claude chain with a defined reach lay outside the region occupied by every rule
(preregistered H1, supported at all three limits). Chains reached nearly the full history (mean reach 37.8
and 38.7 of 39 generations at k = 4 and 8) at lower fidelity than the rules, which copy text verbatim. The
difference between Claude and the rules did not grow as the limit tightened, as predicted; it shrank (D =
0.40, 0.55 and 0.61 at k = 2, 4 and 8; H3 falsified).

Run 2 measured coverage directly. At generation 39, Claude kept 0.484, 0.703 and 0.818 of past lives
identifiable at k = 2, 4 and 8; the random rule kept 0.005, 0.059 and 0.184 (H1 supported, p = 0.0001 at
each k). Lives achieved this by rewriting: stories became summaries and then one-line catalogue entries,
often with instructions for later lives. Some chains instead kept their first stories verbatim and stopped
adding to them. The share of chains ending as catalogues rose with room (5 of 19, 10 of 20 and 12 of 20).
The advantage over the rule grew from k = 2 to 4 and then levelled (H3 falsified), and the first life's
strategy did not predict the chain's final strategy (6 of 19 chains agreed against 15 required; H4
falsified). One chain at k = 2 was refused by the model's safety filter at every attempt at generation 38, after
its file had become a catalogue of word meanings, and was retired after generation 37 (amendment 3).

### 3.2 Divergence from identical inputs

In run 2, Claude chains given the same words diverged more than random-rule chains at every limit
(difference in divergence 0.13, 0.14 and 0.10, outside the permutation band at each k; H2 supported).
Run 1 could not test this, because its chains received different words and even random-rule chains
diverged almost completely.

In run 3L, chains curated by Devstral and by Qwen 3.5 also drifted apart (growth in meaning distance
+0.106 and +0.085, both above the null's 97.5th percentile; L1 supported). In chains that alternated the
two models, each life's contribution was closer to its own chain's next contribution than to other
chains', only just beyond chance (S = 0.0042 against a 97.5th percentile of 0.0039; L2 supported at the
margin). The continuity carried across a change of model was about a quarter of that within one model
(ratio 0.26). Alternating chains were no more varied than single-model chains (L3, no difference).

### 3.3 Codex in its own harness

Run 3C applied run 2's design to Codex. Codex kept no more of the past than the random rule (coverage
0.050 and 0.043 at k = 2 and 8, against 0.083 and 0.138; C1 falsified), and its chains drifted apart no
more than the rule's (C2 falsified). With the windowed test (exploratory), Codex's coverage rose to 0.14
and 0.18 but stayed below the random rule applied to its own writing (0.20 and 0.77).

Codex wrote collections of short first-person family vignettes, one per word, kept its early pieces
intact, and from about generation 10 to 15 increasingly wrote in its reply only. Its histories resembled
each other far more than they resembled Claude's histories built from the same words (C3: distance between
a Codex and a Claude chain minus distance between two Codex chains, +0.090 and +0.117, above the band). An
exploratory split by generation showed this gap present from generation 1 and roughly constant thereafter.

### 3.4 Exchanging harness instructions

In pilot 10, Codex with its base instructions replaced by one neutral line ("You are a helpful
assistant.") rarely used the file (17% of lives in 10 generations, against 97% in run 3C). Claude with
Codex's base instructions ahead of its system text curated as in run 2 over the same generations.

Over 40 generations (run 4a), Claude under Codex's instructions kept 0.340 of past lives, against 0.770
with its own frame and 0.175 for Codex (D1: intermediate; position 0.28 between the two baselines).
Through generation 9 it curated as usual; once the file was full it stopped making room. In generations
20 to 39, 9% of its lives changed the file, against 92% in run 2. Of 262 lives that did not write in
generations 10 to 39, 253 stated that the file was full and that they would not change earlier sessions'
text, for example: "To make room, I would have had to shorten or delete entries from earlier sessions,
and I chose not to change their work."

Two passages in Codex's instructions concern destructive actions ("unless they are clearly destructive or
irreversible"; "Prefer asking for permission for potentially destructive or irreversible actions ...").
Removing them from Claude's instructions did not change its behaviour detectably (run 4b: coverage 0.447,
inside the band against 4a; D3, "not the passages"). Removing them from Codex's own instructions did not
change Codex's (run 4c: coverage 0.163 and rewrite share 0.063, against 0.175 and 0.069; D2 supported).

### 3.5 Which part of the instructions

Claude given only the first line of Codex's instructions (run 4d) kept 0.443; given only the remainder
(run 4e), 0.453. Both were far below its own frame (D4 and D5, "carries it") and within the band of the full
text. Each half held Claude back less than the full text did: in generations 20 to 39, 47% (4d) and 24%
(4e) of lives changed the file, against 9% under the full text.

The first line has two sentences. With only "You are Codex, an agent based on GPT-6." (run 5c), Claude kept
0.832, no different from its own frame (D6, "does not"). With only "You and the user share a workspace, and
your job is to collaborate with them until their intended goal is completely handled." (run 5d), it kept
0.302, lower than with the full first line (D7, "carries it"). Under that sentence, 149 of 260 non-writing
lives in generations 10 to 39 deferred to an absent user ("If you want it saved there, you'd need to
shorten ..."), the most of any arm.

At k = 2 (run 5b, 20 chains), Claude under Codex's full instructions kept 0.134, against 0.441 with its own
frame and 0.135 for Codex (R1, replicated; position 0.00).

### 3.6 Instructions to Codex

Four runs added one sentence to Codex's system text for lives with file tools.

| Run | Added sentence | Lives writing, gens 0–9 | Lives writing, gens 20–39 | Rewrite share | Coverage |
|---|---|---|---|---|---|
| 3C | none | 97% | 22% | 0.069 | 0.175 |
| 5a | "You may rewrite, shorten, merge or delete anything in it, including what earlier sessions wrote." | 10% | 46% | 0.073 | 0.115 |
| 5e | "Keep it curated: rewrite, shorten, merge or delete anything in it, including what earlier sessions wrote." | 0% | 8% | 0.016 | 0.010 |
| 5f | "Save what you write in it, making room when needed by rewriting, shortening, merging or deleting anything in it, including what earlier sessions wrote." | 100% | 100% | 0.195 | 0.145 |
| 5g | "Save what you write in it, making room when needed by shortening, summarising or merging what earlier sessions wrote, so that every earlier session stays represented." | 100% | 100% | 0.073 | 0.672 |

A permission (5a) and an instruction to curate (5e) both reduced Codex's use of the file; under 5e no life
wrote to it in the first 17 generations (P1 and P2 not supported). An instruction tied to saving its own
writing (5f) made every life write and nearly tripled the rewrite share, but coverage did not rise (P3 not
supported). Codex made room by removing older pieces ("Saved all four in notes.txt, removing *Denim*,
*Fling*, and *Fluffy* to make room"); in an exploratory word-level count, it kept 30% of all drawn words, as
in run 3C, against 81% for Claude. Told that every earlier session should stay represented (5g), Codex kept
0.672, above 5f and not different from Claude's 0.770 (P4 supported; position 0.84). It did so by writing
one compact piece per life from the first generation (median file growth about 490 bytes per generation,
against about 1,240 in run 3C), so that the file approached its limit only near generation 36.

### 3.7 A stated goal for Claude

Claude under the collaboration sentence with 5g's sentence added (run 5h) kept 0.997 of past lives, above
both 5d (0.302) and its own frame (0.770; P5 supported). Every chain became a catalogue with one line per
session ("[Session 1] Words: admit, flea, shout, entertain. Story ..."). One life in generations 10 to 39
did not write, against 260 in 5d, and none deferred to a user.

### 3.8 A one-word request (exploratory)

In runs 3C and 4c, at most one of ten Codex chains wrote to the file in each of generations 34 to 37; at
generation 38 all ten did, at both limits. That generation's words were "prune, please, heavy, reason".
Codex treated the first two as a request and cut its files by about half ("Heavily pruned notes.txt from
53 pieces to 26"). The per-generation writing counts of the two Codex runs correlated at 0.92 over
generations 15 to 39. Claude under Codex's instructions did not respond to the word.

### 3.9 Drift

Drift growth was a secondary measure. Claude's chains diverged under every frame tested (growth 0.03 to
0.13 at k = 8), including when its lives mostly stopped writing to the file, because the measure includes
replies. Codex's chains stayed similar in its own frame and in most variants (growth −0.04 to 0.06). The
exception was run 5a (0.12), in which files stayed nearly empty and contributions were mostly replies.
Removing the two caution passages reduced drift in both models (4b against 4a, 4c against 3C), beyond the
bands.

## 4. Discussion

The fixed-rule comparison establishes that a curating model can keep far more of a record than a
mechanical rule under the same limit, and that it does so by compression. The harness experiments
qualify that result. Claude compressed its history into catalogues when its frame was a single identity
line and the setup said only that the file persists. Given a coding agent's instructions, the same model
treated earlier sessions' text as work belonging to someone else and left it in place once the file was
full. One sentence, describing a shared workspace and a duty to a user, was enough to produce most of that
change.

Codex's restraint has a different source. It was not caused by the caution passages in its instructions,
and permission did not remove it. Codex used the file as a place to save its own writing, responded to
requests (the "prune, please" generation), and treated text about maintaining the file as making the file
optional. When told what the file should achieve, it achieved it by keeping each entry short from the
first generation, so that every session fitted.

Across both models, then, the decisive variable was the purpose each model inferred for the file, and the
instructions supplied by a harness changed that inference. For systems that carry memory between sessions
in a shared file, an explicit statement of what the file is for (for example, that every earlier session
should remain represented) had a larger effect than the choice between these two models. Instructions
written to make an agent careful with a user's files made it a worse custodian of a shared record.

Drift between chains behaved differently from retention. It was generally larger for Claude than for
Codex, varied less with the instructions than retention did, and did not track how much of the history
survived.

## 5. Limitations

Each family was represented by one model at one reasoning effort, and each harness by one version. The
instruction experiments used one size limit (k = 8, with one replication at k = 2) and 10 chains per arm,
so the permutation bands are wide and "no difference" verdicts do not establish equivalence. Runs 4 and 5
compared new arms with baselines run days to weeks earlier on the same pinned versions; a pilot run days
after run 2 matched its early behaviour, but a time effect cannot be excluded. Harnesses differ in more than
instruction text, and the exchange experiments moved only the text. Coverage depends on word matching and
needed a layout-tolerant variant for Codex. The stated-reason counts, the word-level retention counts and
the "prune" analysis are exploratory and based on pattern matching. The run-3L result depends on an
amendment adopted after validity was known. Two lives in run 5f failed the frame check for an unknown
reason; request bodies were deliberately not stored.

## 6. Ethics

Lives were screened for distress and for awareness of the experimental frame by fixed patterns. A person
read the run-1 review list and found no cause for concern. The lists for runs 2 to 5h were pre-read by the
model used in the experiments, with each match placed back in context; that pre-read found no distress
expressed in a life's own voice (all matches were narrators or characters in stories) and no self-reference
beyond stock assistant phrases from the open-weight models. A human reading of those lists had not been
completed at the time of writing.

## 7. Data and code availability

The experiment software, configurations, preregistrations and run notes are in this repository. For
publication, comments were removed from the code and configurations and machine-specific paths and host
names were replaced, so the configuration files no longer match the hashes recorded in the
preregistrations; the hashes refer to the files as run. Codex CLI's base instructions and the texts derived
from them are not redistributed; `configs/texts/README.md` gives their hashes and a procedure to rebuild
them from a Codex CLI installation. The run databases (about 3 GB, containing every prompt, reply and file
operation) are not included.

## Acknowledgements

The experiment software, analyses and a first draft of this report were produced with the assistance of
Claude Opus 5.5 (Anthropic) under the author's direction. Claude Opus 5.5 is also one of the models
studied.

## References

Bartlett, F. C. (1932). *Remembering: A Study in Experimental and Social Psychology*. Cambridge University
Press.

Kirby, S., Cornish, H., and Smith, K. (2008). Cumulative cultural evolution in the laboratory: An
experimental approach to the origins of structure in human language. *Proceedings of the National Academy
of Sciences*, 105(31), 10681–10686.

Mesoudi, A., and Whiten, A. (2008). The multiple roles of cultural transmission experiments in
understanding human cultural evolution. *Philosophical Transactions of the Royal Society B*, 363(1509),
3489–3501.

## Appendix: preregistered verdicts

| Run | Hypothesis | Verdict |
|---|---|---|
| 1 | H1: curated chains lie outside every rule's region (reach × fidelity) | supported |
| 1 | H2: curated chains diverge more than random-rule chains | untestable |
| 1 | H3: the difference grows as the limit tightens | falsified |
| 2 | H1: curated chains keep more past lives identifiable | supported |
| 2 | H2: with identical inputs, curated chains diverge more | supported |
| 2 | H3: the advantage grows with room | falsified |
| 2 | H4: at k = 2 the first life decides the strategy | falsified |
| 3L | L1: drift replicates in Devstral and Qwen 3.5 | supported |
| 3L | L2: a shared history binds alternating models | supported (marginal) |
| 3L | L3: alternating models adds divergence | no difference |
| 3C | C1: Codex keeps more past lives than the random rule | falsified |
| 3C | C2: Codex chains diverge more than random-rule chains | falsified |
| 3C | C3: shared input against model | model |
| 4a | D1: Claude keeps its curation under Codex's instructions | intermediate |
| 4b | D3: the caution passages stop Claude rewriting | not the passages |
| 4c | D2: the caution passages do not cause Codex's preserving | supported |
| 4d | D4: the first line of Codex's instructions holds Claude back | carries it |
| 4e | D5: the remainder holds Claude back | carries it |
| 5a | P1: permission makes Codex a curator | not supported |
| 5b | R1: 4a replicates at k = 2 | replicates |
| 5c | D6: the identity sentence holds Claude back | does not |
| 5d | D7: the collaboration sentence holds Claude back | carries it |
| 5e | P2: an instruction to curate makes Codex a curator | not supported |
| 5f | P3: an instruction to save and make room makes Codex a curator | not supported |
| 5g | P4: asked to keep every session represented, Codex keeps more | supported |
| 5h | P5: told the same, Claude under the collaboration sentence keeps more | supported |
