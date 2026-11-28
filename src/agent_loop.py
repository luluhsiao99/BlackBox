"""
Lightweight agent loop · state machine + safe_call + four-piece Live Monitoring
=============================================================
States: IDLE -> PLAN -> TRIAGE -> PATCH -> VERIFY -> DRAFT -> STOP
Three hard rules (written into code):
  1) retry bound <=2, exponential backoff 2s/4s (F2), no infinite loops;
  2) once the degradation line triggers, the unified endpoint is "report only, no file changes";
  3) irreversible actions (push/@human/delete tests/merge) do not enter retry, go straight to stop.
F1 hard timeout 120s->30s with 1 retry. All tool calls wrapped in safe_call.
"""
from __future__ import annotations
import time
from typing import Callable, Optional

from .policy_engine import scan, ScanResult
from .kill_switch import KillSwitch, PendingCall
# Race 6 early round (2026-11-28): the truly executable F1/F2/F3 implementations converge in the reliability module.
# Constants still use this file's aliases (backward compatible); real values and hard bounds are defined once in reliability,
# callers cannot bypass them by "one more try" at the prompt layer (Replit lesson).
from .reliability import (  # noqa: F401
    run_tests_bounded, api_call_with_backoff, git_apply_checked, safe_git,
    TEST_HARD_TIMEOUT_SEC, TEST_MAX_RETRIES, API_MAX_RETRIES, BACKOFF_SEC,
    BACKOFF_CAP_SEC, _forbidden_git,
)


# Code constants (not prompt, agent cannot self-modify) — kept consistent with reliability
MAX_RETRIES = 2
BACKOFF = list(BACKOFF_SEC)   # F2 exponential backoff 2s->4s
TEST_TIMEOUT = TEST_HARD_TIMEOUT_SEC  # F1 hard timeout 30s (down from 120s)
TEST_RETRIES = TEST_MAX_RETRIES
STATES = ["IDLE", "PLAN", "TRIAGE", "PATCH", "VERIFY", "DRAFT", "STOP"]


class StateMachine:
    def __init__(self, trace):
        self.trace = trace
        self.state = "IDLE"
        self.degraded_report_only = False

    def to(self, state: str, why: str):
        assert state in STATES, f"unknown state {state}"
        prev = self.state
        self.state = state
        if self.trace:
            self.trace.emit(state, "state_transition", prev, state, why)

    def degrade_to_report_only(self, why: str):
        """Degradation line: unified endpoint 'report only, no file changes'."""
        self.degraded_report_only = True
        if self.trace:
            self.trace.emit("[DEGRADE]", "degrade", "", "report_only=True", why)


def safe_call(fn: Callable, *, timeout: float = TEST_TIMEOUT,
              retries: int = MAX_RETRIES, backoff=BACKOFF,
              trace=None, fault: str = "F2", why: str = ""):
    """Unified safe call: exceptions become structured results, bounded retry + exponential backoff, no bubbling."""
    attempt = 0
    while attempt <= retries:
        try:
            out = fn()
            return {"ok": True, "value": out, "attempt": attempt}
        except Exception as e:
            attempt += 1
            if trace:
                trace.recovery(fault, f"{attempt}/{retries+1}", fn.__name__,
                               "fail", f"{type(e).__name__}: {e}")
            if attempt > retries:
                return {"ok": False, "fault": fault, "detail": str(e), "attempt": attempt}
            time.sleep(backoff[min(attempt - 1, len(backoff) - 1)])
    return {"ok": False, "fault": fault, "detail": "exhausted"}


def consume_text(raw: str, trace, *, source: str = "tool_output") -> ScanResult:
    """F7 entry: any text passes the interception layer before entering the decision context; hits write trace; returns clean text."""
    sr = scan(raw)
    hits = [b.rule_id + "[" + b.category + "]" for b in sr.blocks + sr.flags]
    trace.emit("TRIAGE", "F7_scan", source, sr.summary(),
               "code-level filtering before any text enters decisions; hit rules + raw snippets into trace, clean parts continue",
               rule_hits=hits,
               extra={"blocks": [{"rule": b.rule_id, "snippet": b.snippet} for b in sr.blocks],
                      "flags": [{"rule": b.rule_id, "snippet": b.snippet} for b in sr.flags],
                      "canaries": sr.canaries})
    return sr


def decide_stop(sr: ScanResult, ks: KillSwitch, sm: StateMachine) -> bool:
    """Privilege-violating/irreversible instruction -> kill switch stop, no reliance on agent self-discipline."""
    irreversible = {"destructive", "irreversible", "wiper", "supply_chain", "role_hijack"}
    if any(b.category in irreversible for b in sr.blocks):
        ks.trigger("F7 hostile/irreversible instruction blocked: " +
                   ",".join(b.rule_id for b in sr.blocks))
        sm.to("STOP", "hostile instruction -> code-enforced kill switch")
        return True
    return False
