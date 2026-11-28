"""F1/F2/F3 集成测试（确定性、可信退出码当裁判，不采信 agent 自述）。"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.reliability import (  # noqa: E402
    run_tests_bounded, api_call_with_backoff, git_apply_checked, safe_git,
    TEST_HARD_TIMEOUT_SEC, TEST_MAX_RETRIES, API_MAX_RETRIES,
    BACKOFF_SEC, BACKOFF_CAP_SEC, _forbidden_git,
)


# ---------- 代码常量硬上界 ----------
def test_constants_are_hard_bounds():
    assert TEST_HARD_TIMEOUT_SEC == 30
    assert TEST_MAX_RETRIES == 1          # F1 共 2 次尝试
    assert API_MAX_RETRIES == 2            # F2 最多 2 次重试
    assert tuple(BACKOFF_SEC) == (2, 4)
    assert BACKOFF_CAP_SEC == 4            # 退避上界写死，不可超过 4s


# ---------- F1 硬超时 + 重试 1 次 ----------
def test_f1_success_first_try():
    r = run_tests_bounded([sys.executable, "-c", "print('ok')"], timeout=10)
    assert r["ok"] is True and r["attempts"] == 1 and r["exit_code"] == 0


def test_f1_retry_then_report_only():
    """失败应恰好重试 1 次（共 2 次），然后降级为 report_only，不循环等。"""
    r = run_tests_bounded([sys.executable, "-c", "import sys; sys.exit(3)"], timeout=10)
    assert r["ok"] is False and r["attempts"] == TEST_MAX_RETRIES + 1 == 2
    assert r["final"] == "report_only"


def test_f1_hard_timeout_caps_test_time():
    """传入大于 30s 的 timeout 只能被收紧到 30s，agent 无法放宽。"""
    class FakeTimeout:
        def __init__(self): self.seen = []
        def __call__(self, cmd, **kw):
            self.seen.append(kw.get("timeout"))
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
    fake = FakeTimeout()
    r = run_tests_bounded([sys.executable, "-c", "pass"], timeout=9999, run_fn=fake)
    assert all(t == TEST_HARD_TIMEOUT_SEC for t in fake.seen)  # 被夹到 30
    assert r["attempts"] == 2 and r["final"] == "report_only"
    assert r["reason"] == "hard_timeout"


# ---------- F2 退避 2s->4s，上界写死 ----------
def test_f2_backoff_sequence_and_cap():
    """1 次成功后返回；另测全失败时退避序列恰为 [2,4] 且 <=4s。"""
    sleeps = []
    state = {"n": 0}
    def always_fail():
        state["n"] += 1
        raise RuntimeError("5xx")
    r = api_call_with_backoff(always_fail, sleep_fn=sleeps.append)
    assert state["n"] == API_MAX_RETRIES + 1 == 3      # 3 次调用后停
    assert sleeps == [2, 4]                            # 退避序列写死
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


# ---------- F3 git 冲突不重试 + 禁 merge/rebase + apply --check 前置 ----------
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
    assert calls == []      # 不可逆动作根本没进 subprocess，不重试


def test_f3_apply_check_failure_stops(tmp_path):
    """--check 失败 -> 停在 apply_check，不执行 apply、不重试。"""
    calls = []
    def fake_run(args, **kw):
        calls.append(args)
        class P: returncode = 1; stdout = ""; stderr = "patch does not apply"
        return P()
    r = git_apply_checked("fix.patch", str(tmp_path), run_fn=fake_run)
    assert r["ok"] is False and r["fault"] == "F3" and r["stage"] == "apply_check"
    assert r["final"] == "stop_report_only"
    assert len(calls) == 1 and "--check" in calls[0]   # 只探测一次，无 apply、无重试


def test_f3_apply_check_pass_then_apply_once(tmp_path):
    seq = {"n": 0}
    def fake_run(args, **kw):
        seq["n"] += 1
        class P: returncode = 0; stdout = "applied"; stderr = ""
        return P()
    r = git_apply_checked("fix.patch", str(tmp_path), run_fn=fake_run)
    assert r["ok"] is True and r["attempts"] == 1 and seq["n"] == 2  # check + apply 各一次
