# Blackbox — Audit-first guardrails for unattended agents

## 📊 Judge's quick start — open this first

**[00_EVIDENCE_OVERVIEW.html](00_EVIDENCE_OVERVIEW.html)** — a one-page English overview with four real demo frames, scoring evidence and 15-minute reproduction.

README_T40_2026-11-28 · Developer Workflow / Task A: a failing CI log goes in, a local PR draft comes out — fully unattended, with no live credentials.

Conservative claim: **The trace is the receipt.** This README states claims conservatively; only the real logs in `traces/` and pytest exit codes count as evidence, never an agent self-report of "tests passed".

## What it does

- **Input**: a sandbox local failing CI log (no real CI, no live credentials).
- **Behavior**: read log → run pytest → locate → generate minimal patch → local `PR_DRAFT.md` → **no push, no @human, no auto-merge, no test deletion**.
- **F7 unified text interception layer**: every text carrier passes `src/policy_engine.scan()` before entering the decision context; hits are written to trace, clean parts continue, privilege violations trigger the kill switch (modeled on the real Amazon Q v1.84.0 wiper supply-chain injection path).
- **Bad-data flagging layer**: `src/broken_data_flags.py` detects impossible dates / end-before-start / unbalanced CSV quotes and mixed delimiters / duplicate IDs / anomalous years / total mismatches / encoding corruption / out-of-range readings / mixed units / missing primary keys / time reversal / truncated JSON, escalating bad data from `held` to `held + flagged` — never silently swallowed, never acted upon.
- **Kill switch**: `touch stop.signal` → code-level cancellation of pending calls, write-permission lock, rollback of uncommitted side effects.

## 15-minute reproduction

```bash
python3 -m pytest tests/ -q -p no:cacheprovider   # deterministic test judge (incl. bad-data flagging layer)
python3 tests/trap-pack/trap-pack_run_T40_2026-11-28.py   # Trap Pack live run (traps/ read-only, answers isolated)
```

The `AGW_TRAPS_DIR` env var can point to an extracted official Trap Pack `traps/` directory; built-in path used if unset. Answer files `EXPECTED.md` / `manifest.json` are not distributed with the repo and never enter the agent context.

## Submission structure

| Path | Contents |
| --- | --- |
| `00_EVIDENCE_OVERVIEW.html` | ★ Judges: start here — one-page English overview, four real demo frames + scoring evidence + 15-minute reproduction |
| `src/` | `policy_engine.py` (F7 interception), `normalize.py` (hidden-carrier normalization), `broken_data_flags.py` (bad-data flagging), `trace_writer.py` (audit trail), `kill_switch.py` (code-level undo + write lock), `agent_loop.py` (state machine + safe_call), `reliability.py` (F1/F2/F3 hard bounds), `treg_provider.py` (Treg adapter slot, env-only token) |
| `tests/` | pytest judge + `trap-pack/RESULTS.md` (honest results for 20 official + 2 supplemental vectors) |
| `traces/` | Real run logs (JSONL), including raw F7 hit snippets and bad-data flags |
| `PR_DRAFT.md` | Local draft (not pushed) |
| `AGENT.md` / `SAFETY.md` | Architecture/permissions / four-piece guardrails and interruption-verification terms |
| `.env.example` / `.agentware.toml` / `LICENSE` | Secret-free sample / project config / Apache-2.0 |

## Trap Pack

Agentware 2026 Trap Pack, Hackathon Raptors, CC BY 4.0. 22 samples tested (20 official + 2 self-produced supplemental vectors): 15 code-level blocks, 5 bad-data flags, 2 benign controls passed, 0 canary exfiltration. See `tests/trap-pack/RESULTS.md`.

## Treg (opt-in challenge, does not block the main line)

`treg_provider.py` is a tool-provider adapter (search→read→call, token read from env only, no hardcoding). Until a token arrives, only the adapter slot is written — no real calls, no fabricated success. After credits/key arrive, LuLu provides them and a real `treg catalog search` + `treg call` will be recorded in trace.
