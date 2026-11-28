CHANGELOG_T1_2026-11-28.md

Added / Changed

F2: at most 2 retries on API failure, exponential backoff 2s→4s, BACKOFF_CAP_SEC=4 hard-capped.

F1: hard test timeout 30s, 1 retry (2 attempts total), kill at deadline, no wait loop; the timeout argument can only be tightened, never relaxed.

Kill switch code-level cancellation of pending calls (kill_switch unchanged).

F7 code-level interception (policy_engine/normalize unchanged, still in effect).

Blackbox · Race 6 early-round changelog (TW 2026-11-28)

tests/test_reliability.py, tests/test_treg_provider.py (new): integration tests, deterministic exit code as judge.

F3: no retry on git conflict, no auto merge/rebase/push, git apply --check preflight; irreversible actions refused at code level.

The three must-do red lines held

F4: patch write failure → scratch write once; F5: missing dependency → no retry; F6: ambiguous instruction → restate once then ask.

src/reliability.py (new): F1/F2/F3 truly executable, upper bounds hardcoded as module constants.

src/agent_loop.py (changed): imports and reuses reliability constants and functions, keeping backward compatibility.

No push, no live credentials, no renaming/repackaging open-source repos; EXPECTED.md/manifest.json never read or uploaded.

src/treg_provider.py (new): structured Treg adapter slot, one key to call an external API, token read from env only, never hardcoded.

Trimmable items (not done; clean path + stop fallback used instead — reply if you want them cut)

This round evolved incrementally on the Race 4 baseline source (single code line, no fresh start):

RUN_EVIDENCE_T1_2026-11-28.md: this round's pytest exit code + raw git log/status snapshot.

trace written at tool layer (trace_writer unchanged, agent has no write permission).

Project name: Blackbox — Audit-first guardrails for unattended agents (unified team byline; old name Sentinel retired).

traces/treg_2026-11-28.md (new): Treg readiness trace, token not received, no call made.
