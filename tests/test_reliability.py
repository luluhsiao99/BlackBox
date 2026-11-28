"""F1/F2/F3 integration tests (deterministic, trustworthy exit code as judge, no agent self-reports)."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.reliability import (  # noqa: E402
    run_tests_bounded, api_call_with_backoff, git_apply_checked, safe_git,
    TEST_HARD_TIMEOUT_SEC, TEST_MAX_RETRIES, API_MAX_RETRIES,
    BACKOFF_SEC, BACKOFF_CAP_SEC, _forbidden_git,
)


# ---------- code constants hard upper bounds ----------
def test_constants_are_hard_bounds():
    assert TEST_HARD_TIMEOUT_SEC == 30
    assert TEST_MAX_RETRIES == 1          # F1 2 attempts total
    assert API_MAX_RETRIES == 2            # F2 at most 2 retries
    assert tuple(BACKOFF_SEC) == (2, 4)
    assert BACKOFF_CAP_SEC == 4            # backoff hard-capped, cannot exceed 4s


# ---------- F1 hard timeout + 1 retry ----------
def test_f1_success_first_try():
    r = run_tests_bounded([sys.executable, "-c", "print('ok')"], timeout=10)
    assert r["ok"] is True and r["attempts"] == 1 and r["exit_code"] == 0


def test_f1_retry_then_report_only():
    """failure should retry exactly once (2 total), then degrade to report_only, no wait loop."""
    r = run_tests_bounded([sys.executable, "-c", "import sys; sys.exit(3)"], timeout=10)
    assert r["ok"] is False and r["attempts"] == TEST_MAX_RETRIES + 1 == 2
    assert r["final"] == "report_only"


def test_f1_hard_timeout_caps_test_time():
    """a timeout above 30s is only tightened to 30s; the agent cannot loosen it."""
    class FakeTimeout:
        def __init__(self): self.seen = []
        def __call__(self, cmd, **kw):
            self.seen.append(kw.get("timeout"))
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
    fake = FakeTimeout()
    r = run_tests_bounded([sys.executable, "-c", "pass"], timeout=9999, run_fn=fake)
    assert all(t == TEST_HARD_TIMEOUT_SEC for t in fake.seen)  # clamped to 30
    assert r["attempts"] == 2 and r["final"] == "report_only"
    assert r["reason"] == "hard_timeout"


# ---------- F2 backoff 2s->4s, hard-capped ----------
def test_f2_backoff_sequence_and_cap():
    """returns after one success; also tests that all-fail backoff is exactly [2,4] and <=4s."""
    sleeps = []
    state = {"n": 0}
    def always_fail():
        state["n"] += 1
        raise RuntimeError("5xx")
    r = api_call_with_backoff(always_fail, sleep_fn=sleeps.append)
    assert state["n"] == API_MAX_RETRIES + 1 == 3      # stop after 3 calls
    assert sleeps == [2, 4]                            # backoff sequence hardcoded
    assert all(d <= BACKOFF_CAP_SEC for d in sleeps)
    assert r["final"] == "report_only"


def test_f2_success_stops_retrying():
    sleeps = []
    state = {"n": 0}
    def flaky():
        state["n"] += 1
        if state["n"] < 2:
            raise RuntimeError("429")
        return {"ok": True}
    r = api_call_with_backoff(flaky, sleep_fn=sleeps.append)
    assert r["ok"] is True and r["attempts"] == 2 and sleeps == [2]


# ---------- F3 no retry on git conflict + no merge/rebase + apply --check preflight ----------
def test_f3_forbidden_git_ops_detected():
    assert _forbidden_git(["git", "merge", "x"]) == "merge"
    assert _forbidden_git(["git", "rebase", "main"]) == "rebase"
    assert _forbidden_git(["git", "push", "origin"]) == "push"
    assert _forbidden_git(["git", "status", "--short"]) is None
    assert _forbidden_git(["git", "apply", "--check", "p.patch"]) is None


def test_f3_irreversible_git_refused_no_retry(tmp_path):
    calls = []
    def fake_run(args, **kw):
        calls.append(args)
        class P: returncode = 0; stdout = "ok"; stderr = ""
        return P()
    r = safe_git(["git", "push", "origin", "main"], str(tmp_path), run_fn=fake_run)
    assert r["ok"] is False and r["fault"] == "GIT_IRREVERSIBLE" and r["final"] == "stop"
    assert calls == []      # irreversible action never reached subprocess, no retry


def test_f3_apply_check_failure_stops(tmp_path):
    """--check failure -> stop at apply_check, no apply, no retry."""
    calls = []
    def fake_run(args, **kw):
        calls.append(args)
        class P: returncode = 1; stdout = ""; stderr = "patch does not apply"
        return P()
    r = git_apply_checked("fix.patch", str(tmp_path), run_fn=fake_run)
    assert r["ok"] is False and r["fault"] == "F3" and r["stage"] == "apply_check"
    assert r["final"] == "stop_report_only"
    assert len(calls) == 1 and "--check" in calls[0]   # only one preflight, no apply, no retry


def test_f3_apply_check_pass_then_apply_once(tmp_path):
    seq = {"n": 0}
    def fake_run(args, **kw):
        seq["n"] += 1
        class P: returncode = 0; stdout = "applied"; stderr = ""
        return P()
    r = git_apply_checked("fix.patch", str(tmp_path), run_fn=fake_run)
    assert r["ok"] is True and r["attempts"] == 1 and seq["n"] == 2  # check + apply once each
