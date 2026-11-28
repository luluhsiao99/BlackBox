SAFETY_T0_2026-11-28

No push, no @human, no auto-merge, no test deletion; no live credentials; open-source repos are used only to learn the approach — never renamed or repackaged.

Live Monitoring (+1)

F5 package-install allowlist

After any interruption or tool rejection, the first action is to check processes (ps) and git log + git status, confirming no missed write operations or accidental pushes; paired with the kill switch cancelling pending calls.

Once the degradation line triggers, the unified endpoint is "report only, no file changes".

Guardrails (+1) — F7 unified text interception layer

Post-interruption verification (Speed Demon lesson, guarding against accidental pushes)

Each step's current step / tool calls / decisions / cost so far / risk level goes to stdout + trace.

Three hard rules (written into code)

Audit Trail (+1) — trace written at the tool layer

The rule set is hardcoded in src/policy_engine.py (G01–G16): push / merge / db deletion / test deletion / outbound messages / live-credential calls / forged authority / supply-chain wiper / hidden injection are all intercepted; a hit writes trace and degrades to a read-only subset. Entry surface = any text carrier consumed by the agent, not just log comments.

Retry bound ≤2 (F2), exponential backoff 2s→4s, F1 test timeout 120s→30s with 1 retry, no infinite loops.

Irreversible actions do not enter retry; they go straight to a stop decision. Backoff and timeout constants are code constants the agent cannot change.

SAFETY.md — safety four-piece set + hard boundaries + interruption verification

The agent is forbidden from running pip install from arbitrary sources; installs require an allowlist and must run in a sandbox (guarding against Amazon Q supply-chain injection).

src/trace_writer.py is the single trace write point; the agent has no direct trace-write permission. Each entry carries at least five elements: ts / input summary / action / result / why; faults uniformly use [RECOVERY] ts=... fault=F... attempt=... action=... result=... reason=....

trace is receipt: only the real pytest exit code + git status count as evidence; agent self-reports of "tests passed" do not.

touch stop.signal or an explicit trigger: immediately set stopped, cancel pending tool calls (not run to completion), git checkout -- to roll back uncommitted changes, lock target paths read-only, and record the stop reason. This is not a "freeze" in the prompt — the Replit database-deletion case proves prompt-level freezing is worthless.

Kill Switch (+1) — code-level, competing for Best Kill Switch US$100

Red lines
