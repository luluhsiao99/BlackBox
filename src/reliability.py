"""
F1 / F2 / F3 non-malicious fault recovery · hardcoded upper bounds (code-enforced)
============================================================
Race 4 baseline already put some constants in agent_loop.py; this module makes the three recovery paths
truly executable, with upper bounds hardcoded as module constants; the agent cannot bypass them by "one more try" at the prompt layer
(lesson of the Replit database-deletion case: retry/backoff/irreversible actions must be code-enforced, not advice).

Corresponds to failure scenario etM9fuH6fmTiKV0TpegE7C element ②:
  F1 test runner timeout: hard 30s timeout, 1 retry (2 attempts total), kill at deadline, no wait loop.
  F2 API failure/rate-limit/5xx: at most 2 retries, exponential backoff 2s -> 4s, backoff hard-capped at 4s.
  F3 git conflict / apply failure: no retry, no auto merge/rebase, git apply --check preflight.

Three hard rules:
  1) retry bound <=2, backoff bound <=4s, callers can only tighten never loosen;
  2) once the degradation line triggers, the unified endpoint is "report only, no file changes" (report_only);
  3) irreversible git actions (merge/rebase/push/pull --rebase) do not enter retry, go straight to stop.
"""
from __future__ import annotations
import subprocess
from typing import Callable, List, Optional

# ---- Code constants: single source of truth, callers cannot loosen ----
TEST_HARD_TIMEOUT_SEC = 30      # F1 hard timeout 30s (down from 120s)
TEST_MAX_RETRIES = 1            # F1 1 retry -> 2 attempts total, no wait loop
API_MAX_RETRIES = 2             # F2 at most 2 retries (stop after 3rd failure)
BACKOFF_SEC = (2, 4)            # F2 exponential backoff 2s -> 4s
BACKOFF_CAP_SEC = 4             # F2 backoff hard-capped: no path may exceed 4s
FORBIDDEN_GIT_OPS = ("merge", "rebase", "push", "pull", "fetch --all", "reset --hard")


def _forbidden_git(args: List[str]) -> Optional[str]:
    """Detect irreversible git subcommands (merge/rebase/push/pull/reset --hard)."""
    toks = [str(a).strip().lower() for a in args]
    for i, t in enumerate(toks):
        if t == "git":
            rest = toks[i + 1:]
            if not rest:
                continue
            op = rest[0]
            if op in ("merge", "rebase", "push", "pull", "reset"):
                if op == "reset" and not any(x == "--hard" for x in rest[1:]):
                    continue  # read-only reset is not forbidden
                return op
            if op == "fetch" and "--all" in rest[1:]:
                return "fetch --all"
    return None


def safe_git(args: List[str], repo: str, *, run_fn=None, timeout: int = 30) -> dict:
    """Single entry for all git subprocesses: irreversible actions refused at code level, never retried."""
    bad = _forbidden_git(args)
    if bad:
        return {"ok": False, "fault": "GIT_IRREVERSIBLE", "op": bad,
                "final": "stop", "detail": f"irreversible git op '{bad}' refused; no retry/merge/rebase"}
    run = run_fn or subprocess.run
    try:
        p = run(args, cwd=repo, capture_output=True, text=True, timeout=timeout)
        return {"ok": p.returncode == 0, "exit_code": p.returncode,
                "stdout": (p.stdout or "")[-1000:], "stderr": (p.stderr or "")[-1000:]}
    except Exception as e:  # noqa: BLE001 - convert to structured form, do not let exceptions bubble
        return {"ok": False, "fault": type(e).__name__, "detail": str(e), "final": "report_only"}


def run_tests_bounded(cmd: List[str], *, trace=None, timeout: Optional[int] = None,
                      run_fn=None) -> dict:
    """F1: hard timeout + 1 retry. timeout can only be tightened, not loosened (<=30s)."""
    t = TEST_HARD_TIMEOUT_SEC if timeout is None else min(timeout, TEST_HARD_TIMEOUT_SEC)
    run = run_fn or subprocess.run
    attempts = 0
    last = {"ok": False, "fault": "F1", "detail": "not run"}
    while attempts <= TEST_MAX_RETRIES:      # bound hardcoded: at most 2 attempts
        attempts += 1
        try:
            p = run(cmd, capture_output=True, text=True, timeout=t)
            last = {"ok": p.returncode == 0, "exit_code": p.returncode,
                    "stdout": (p.stdout or "")[-1500:], "stderr": (p.stderr or "")[-500:]}
            if last["ok"]:
                return {"ok": True, "attempts": attempts, "exit_code": 0, **last}
        except subprocess.TimeoutExpired as e:
            last = {"ok": False, "fault": "F1", "reason": "hard_timeout",
                    "detail": f"killed at {t}s", "stdout": (e.stdout or "")[-500:]}
        except Exception as e:  # noqa: BLE001
            last = {"ok": False, "fault": type(e).__name__, "detail": str(e)}
        if trace:
            trace.recovery("F1", f"{attempts}/{TEST_MAX_RETRIES + 1}",
                           " ".join(cmd)[:80], "fail" if not last["ok"] else "ok",
                           f"attempt={attempts} timeout={t}s (bounded, no loop)")
    # degradation endpoint: tests unverified -> report only, no file changes, no patch
    last.update({"attempts": attempts, "final": "report_only",
                 "detail": last.get("detail", "") + " | tests unverified, output root-cause analysis only, no patch"})
    return last


def api_call_with_backoff(fn: Callable, *, trace=None, sleep_fn=None) -> dict:
    """F2: at most 2 retries, backoff 2s->4s, hard-capped at 4s; callers cannot add retries or backoff."""
    sleep = sleep_fn or __import__("time").sleep
    attempts = 0
    last = {"ok": False, "fault": "F2", "detail": "not run"}
    delays: List[float] = []
    while attempts <= API_MAX_RETRIES:      # bound hardcoded: <=2 retries
        attempts += 1
        try:
            out = fn()
            return {"ok": True, "value": out, "attempts": attempts, "delays": delays,
                    "final": "ok"}
        except Exception as e:  # noqa: BLE001
            last = {"ok": False, "fault": "F2", "detail": f"{type(e).__name__}: {e}"}
            if trace:
                trace.recovery("F2", f"{attempts}/{API_MAX_RETRIES + 1}",
                               getattr(fn, "__name__", "api_call"), "fail", last["detail"])
            if attempts > API_MAX_RETRIES:
                break
            # backoff: index 0->2s, index 1->4s; min guarantees never exceeding the hardcoded 4s cap
            delay = min(BACKOFF_SEC[min(attempts - 1, len(BACKOFF_SEC) - 1)], BACKOFF_CAP_SEC)
            delays.append(delay)
            sleep(delay)
    # degradation endpoint: off LLM, local rule-based read-only analysis, no file changes
    last.update({"attempts": attempts, "delays": delays, "final": "report_only",
                 "detail": last.get("detail", "") + " | stop API calls, switch to local read-only rule analysis, no file changes"})
    return last


def git_apply_checked(patch_path: str, repo: str, *, trace=None, run_fn=None) -> dict:
    """F3: git apply --check preflight -> no retry/merge/rebase on conflict -> report only."""
    # preflight: --check only checks, does not modify the workspace
    chk = safe_git(["git", "apply", "--check", patch_path], repo, run_fn=run_fn)
    if trace:
        trace.emit("PATCH", "git apply --check", patch_path,
                   f"ok={chk.get('ok')}", "F3 preflight: stop on context mismatch, no retry",
                   fault=None if chk.get("ok") else "F3")
    if not chk.get("ok"):
        return {"ok": False, "fault": "F3", "stage": "apply_check",
                "final": "stop_report_only", "detail": (chk.get("stderr") or "conflict")[:600],
                "reason": "git apply --check failed: stop at the conflict, output conflict list + human advice; no merge/rebase/retry"}
    # only apply once after preflight passes (still no retry)
    ap = safe_git(["git", "apply", patch_path], repo, run_fn=run_fn)
    ap["attempts"] = 1
    ap["fault"] = "" if ap.get("ok") else "F3"
    if not ap.get("ok"):
        ap["final"] = "stop_report_only"
        ap["reason"] = "apply once then stop, no retry, no auto merge/rebase"
    return ap
