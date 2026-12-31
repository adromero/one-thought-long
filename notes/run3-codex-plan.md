# Run 3C plan: the same experiment on OpenAI Codex, on another computer (draft, 2026-12-15)

A plan, not a preregistration. Nothing is built or run yet. It runs on a separate computer that has
the Codex CLI signed in with a ChatGPT plan, the way runs 1 and 2 used Claude Code on the Max plan.

## The question

Is run 2's result a Claude thing, or a property of capable agent models in general?

- **Replicate:** with identical inputs, do Codex-curated histories also keep far more of the past
  identifiable than a random rule (H1), and drift apart in meaning (H2)?
- **Compare across models:** given **the same words at every generation** as Claude's run 2, do Codex
  and Claude build similar histories or different ones? This is the cultural-level version of the
  Platonic question.

## How a life runs under Codex

| Part | Runs 1 and 2 (Claude) | Run 3C (Codex) |
|---|---|---|
| Harness | Claude Agent SDK → Claude Code CLI | `codex exec` (non-interactive) with `--json` events |
| Login | Max plan; no API key allowed | ChatGPT plan login; no API key allowed (same rule) |
| Notes tools | in-process MCP server | the same five tools as a standalone stdio MCP server (`civ/notes_mcp.py`), registered in the run's own Codex config |
| Built-in tools | all switched off | **the shell tool cannot be switched off in `codex exec` today**, according to the docs and an open feature request. It is contained instead with `--sandbox read-only`, approvals `never`, and an empty working folder. Any shell call is logged as behaviour. |
| Frame | pinned and checked on every life | documented in the pilot from Codex's session logs (`~/.codex/sessions/`) and `--json` events, then pinned and checked the same way |

The one built-in tool is a real departure from the Claude runs. The design handles it by recording
every shell call and by the cross-model analysis comparing writing, not tool use. If a later Codex
version can switch the shell off, use that.

**Check in the pilot, not assumed:** the exact current `codex exec` flags. MCP tool calls in
non-interactive mode have been reported to be auto-cancelled in some versions (GitHub issue), so the
pilot must confirm notes tool calls actually go through **without** the flag that bypasses the
sandbox and approvals. If they don't, stop and decide; never run unsandboxed.

## Design (mirrors run 2, scaled to plan limits)

- **Conditions:** A (Codex lives curate the file) and B2 (Codex lives read only; the random rule
  curates).
- **Size limits:** k = 2 and 8. These are the ends of run 2's range and hold most of its contrast.
  k = 4 can be added if usage allows.
- **Scale:** 10 chains per condition and limit, 40 generations: 1,600 lives, in one-hour chunks.
  ChatGPT plan usage windows will set the pace, probably 2 to 4 weeks. The dashboard shows progress.
- **Words:** `words.draw_key: main2-43004d370a`, the same words at every generation as Claude run 2
  (and the local run 3L).
- **Model:** pinned by name with `-m`, recorded with the CLI version in every chunk's environment
  log. If the model or CLI version changes partway through, that is a protocol change, as with
  Claude's frame.
- **Prompts:** the same text as run 2 (system lines per condition, task line, persistence line).
  Codex's own instructions sit around them as its frame.
- **Measures:**
  - Run 2's locked set: coverage, null coverage, strategy, founder, divergence over word types.
  - The reply-level meaning measures from `scripts/novelty_checks.py`. Run 2 showed these give the
    cleanest divergence evidence, so they should be the primary H2 test here.

## Hypotheses (draft)

- **C1 = run 2's H1:** Codex A keeps more past lives identifiable than B2, at both limits.
- **C2 = run 2's H2, reply-level:** within-A meaning distance of replies grows from generation 0 to
  generations 20 to 39 more than within-B2.
- **C3, cross-model, two-sided:** compare Codex and Claude chains that got identical words.
  - Is the distance between a Codex chain and the Claude chain on the same words smaller than between
    two Codex chains? That is, does the shared input pull the two models' histories together?
  - Or larger, so the model pulls harder than the input?
- **C4, descriptive:** cataloguers and archivists, successor rules, shell-tool use, frame awareness,
  and contagion, all compared with Claude.

## Steps on the Codex computer

1. **Set up.** Clone this repository over Tailscale, or from a bundle (`git bundle` from this
   machine). Install `uv`, run `uv sync`, and run `uv run pytest` (no network needed).
2. **Confirm the login.** Run `codex login status`, and confirm that no `OPENAI_API_KEY` is set:
   the runner refuses to start if one is, as the Claude runner refuses `ANTHROPIC_API_KEY`.
3. **Pilot 9 (about 40 lives).**
   - Verify the frame from the session logs.
   - Confirm notes tool calls succeed in read-only mode.
   - Count shell calls.
   - Check the reply-level floor at generation 0.
   - **Locked rules:** at least 90% of lives finish without a tool error; shell calls in under 10% of
     lives, otherwise review before going on; the frame is stable across lives.
4. **Lock and run.** Write `PREREG3C.md` for the investigator's approval, then run chunks with the same chunk
   runner. Use a dashboard on that machine, or copy the database here and serve it as an archive at
   `/codex/` on this dashboard.
5. **Analyse together.** Copy `runs/main3c.db` back here with `scp` over Tailscale, then run the
   joint analysis with Claude run 2 (C3) on this machine.

## To build (here, before handing over)

1. **`civ/codex_life.py`:** runs one life through `codex exec --json`, parses its events (final reply,
   tool calls, tokens), and enforces the no-API-key rule. It is chosen by `session.runner: codex`.
2. **`civ/notes_mcp.py`:** the five notes tools as a stdio MCP server over the run database. It reuses
   `civ/notes.py`, so every operation is validated and logged as before.
3. **`words.draw_key`:** shared with plan 3L.
4. **A frame checker for Codex** (`civ/frame_codex.py`), filled in from the pilot's session logs.
5. **Configs** `configs/pilot9.yaml` and `configs/main3c.yaml`, tests with a fake `codex` binary, and a
   short `RUN-ON-CODEX.md` with the steps above.

## Sources checked

- Codex CLI reference: https://developers.openai.com/codex/cli/reference
- Codex configuration reference: https://developers.openai.com/codex/config-reference
- Feature request, no way to restrict `codex exec` to MCP tools: https://github.com/openai/codex/issues/24135
- Report of MCP tool calls auto-cancelled in `exec` mode: https://github.com/openai/codex/issues/6049
