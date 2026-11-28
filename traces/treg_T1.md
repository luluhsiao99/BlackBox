traces_treg_T1_2026-11-28.md

Adapter slot: src/treg_provider.py — a structured tool-provider adapter, token read only from env TREG_TOKEN, never hardcoded, never into the repo; TregProvider.search/read/call + TregConfig.readiness().

Treg integration progress trace (Race 6 early round · TW 2026-11-28)

Docs read: https://treg.to/llms.txt and https://treg.to/skill.md; three-step search→read→call (treg catalog search "job" / treg catalog get <id> / treg call <id> --query k=v or --data '{...}'; scripts use treg --json call to read the _treg.charged_micro cost).

Opt-in: LuLu submitted on TW 11/28 04:22 at tally.so/r/db95ed with lulu.hsiao@bomaiinfo.com (confirmation screenshot as evidence). As of 04:25 no credits/key email had arrived (neither inbox nor spam of QQ 858261958).

Race 7 (TW 11/29 18:30) follow-up: once the credits/key email arrives, run treg login --token <TREG_TOKEN>, do one search+call, and record the command/return/X-Treg-Cost-Micro into traces/treg_<date>.md.

Not done (honestly marked as unavailable): treg login, real catalog search/catalog get/call, cost receipt — because no token has arrived; never fabricate "Treg call succeeded", never block the three must-do items.

CLI: curl -fsSL https://treg.to/install.sh | sh succeeded, treg 1.0.0-beta.5 installed to ~/.local/bin/treg; treg echoes account: not signed in.

Conclusion: adapter slot written, CLI installed, token not received, no real call made (trace is the receipt).
