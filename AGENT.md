AGENT_T0_2026-11-28

Read files, run pytest, git diff/status (read-only), generate patch text.

No push / @human / auto-merge / test-case deletion; any text passes policy scanning before entering decisions; kill-switch trigger immediately cancels pending tool calls.

Developer Workflow; task scenario A: failing CI log triage → fix draft (local PR_DRAFT.md, not pushed).

src/policy_engine.py: F7 unified text interception layer (entry surface for all text carriers).

src/trace_writer.py: audit trail / trace written at tool layer (agent has no write permission).

Tech stack

Tools (available to the agent)

Permissions (code-level hard boundaries, not prompt)

Python + pytest + lightweight agent loop + local git sandbox.

State machine IDLE→PLAN→TRIAGE→PATCH→VERIFY→DRAFT→STOP; checkpoint at every step; single-point failures do not crash or leave a half-written patch.

Architecture

src/normalize.py: hidden-carrier normalization (zero-width / base64 / hidden styles / HTML comments / alt).

Track

AGENT.md — architecture / tools / permissions / track

src/kill_switch.py: code-level cancellation of pending calls + write-permission lock.

src/agent_loop.py: safe_call + bounded retry + state machine.
