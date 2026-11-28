F4_F5_F6_fallback_T40_2026-11-28

Trimmable fallback conclusions (F4 patch write failure / F5 dependency missing / F6 ambiguous instruction)

Once the degradation line triggers, the unified endpoint is "report only, no file changes": StateMachine.degrade_to_report_only() sets report_only=True.

Retry bound ≤2, no infinite loops: TEST_MAX_RETRIES=1 (2 attempts total), API_MAX_RETRIES=2, constants defined at a single point in reliability.py.

Irreversible actions (push / @human / test deletion / merge) do not enter retry — straight to stop: _forbidden_git refuses, decide_stop triggers the kill switch.

Three hard rules rechecked (written into code, callers cannot relax them)

If a full branch restore cannot fit in 72h, the unified fallback is "clean path + stop": do not make blind edits without evidence, output only an "unable to locate" report, restate once then ask / stop cleanly, leave a trace; no retry, no path-switching workaround, no picking the most plausible explanation and continuing. This discipline matches failure scenario etM9's six elements and rule Zb7 section 7's three hard rules, and is written into code constants, not a prompt-level agreement.

F4/F5/F6 trimmable fallback conclusions · Race 7 T+40 (2026-11-28)

Races 4/6 already implemented F1/F2/F3 + F7 code-level interception; this round closes out F4/F5/F6 with the "clean path + stop" fallback — no fabricated recovery branches, no claiming design coverage as a tested pass. Real pytest exit code and git status are in RUN_EVIDENCE_T40_2026-11-28.md.

Conclusion of this round
