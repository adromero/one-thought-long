# Instruction texts

Texts placed ahead of, or in place of, a harness's own instructions in the swap and ablation runs. Each config
that uses one pins its sha256, and a run refuses to start if the text differs.

Distributed here (short):

| File | Used by | sha256 |
|---|---|---|
| `codex_opening.txt` | run 4d | `66ba2ac8f79e6e5cfdb53526de2b7e6a911de0c098f7be5faab5deca65927500` |
| `codex_identity.txt` | run 5c | see `configs/main5c.yaml` |
| `codex_collaboration.txt` | runs 5d, 5h | see `configs/main5d.yaml` |
| `neutral_instructions.txt` | pilot 10c | `75357d685f238b6afd7738be9786fdafde641eb6ca9a3be7471939715a68a4de` |

Not distributed (third-party text from Codex CLI 0.177.3):

| File | Used by | sha256 |
|---|---|---|
| `codex_base_instructions.txt` | runs 4a, 5b; pilot 10a | `6bdbfa82ef1a3e743aa606afc378e9ed515a1021c05737761a3614faee9af919` |
| `codex_instructions_ablated_nl.txt` | run 4b | `988d590f218d364e339be107d725752a2b650638eb51026e59dd6e3706e3f5c2` |
| `codex_instructions_ablated.txt` | run 4c; pilot 10d | `7b07bda175a685f61106aba6c59f9f04d627382d8a184f4d78a95dc080bc6c8e` |
| `codex_rest.txt` | run 4e | `bffd2f2bef9f8733b55a5eba8c98fb3f87a38d946f6ad834484e803d71f69451` |

To rebuild them, capture the base instructions from a Codex CLI 0.177.3 install signed in with a ChatGPT plan
(`scripts/probe_codex_instructions.py`), then run `scripts/derive_codex_texts.py`. It verifies the capture and
every derived text against the hashes above.
