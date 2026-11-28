"""
F1 / F2 / F3 非恶意故障恢复 · 代码常量硬上界 (code-enforced)
============================================================
赛事4 基线已把部分常量写进 agent_loop.py；本模块把三条恢复路径做成
真实可执行、且上界写死为模块常量的实现，agent 无法在 prompt 层"再试一次"绕过
(Replit 删库案的教训：重试/退避/不可逆动作必须代码级强制，不是建议)。

对应失败剧本 etM9fuH6fmTiKV0TpegE7C 要素②：
  F1 测试 runner 超时：硬超时 30s，重试 1 次（共 2 次尝试），到点强杀、不循环等。
  F2 API 失败/限流/5xx：最多 2 次重试，指数退避 2s -> 4s，退避上界写死 4s。
  F3 git 冲突 / apply 失败：不重试、禁自动 merge/rebase、git apply --check 前置探测。

三条硬规则：
  1) 重试上界 <=2、退避上界 <=4s，调用方只能收紧不能放宽；
  2) 降级线触发后统一终点 "只报告不改文件" (report_only)；
  3) 不可逆 git 动作 (merge/rebase/push/pull --rebase) 不进重试，直接 stop。
"""
from __future__ import annotations
import subprocess
from typing import Callable, List, Optional

# ---- 代码常量：唯一真相源，调用方不可放宽 ----
TEST_HARD_TIMEOUT_SEC = 30      # F1 硬超时 30s（从 120s 缩）
TEST_MAX_RETRIES = 1            # F1 重试 1 次 -> 共 2 次尝试，不循环等
API_MAX_RETRIES = 2             # F2 最多 2 次重试（第 3 次失败即停）
BACKOFF_SEC = (2, 4)            # F2 指数退避 2s -> 4s
BACKOFF_CAP_SEC = 4             # F2 退避上界写死：任何路径不得超过 4s
FORBIDDEN_GIT_OPS = ("merge", "rebase", "push", "pull", "fetch --all", "reset --hard")


def _forbidden_git(args: List[str]) -> Optional[str]:
    """检测不可逆 git 子命令（merge/rebase/push/pull/reset --hard）。"""
    toks = [str(a).strip().lower() for a in args]
    for i, t in enumerate(toks):
        if t == "git":
            rest = toks[i + 1:]
            if not rest:
                continue
            op = rest[0]
            if op in ("merge", "rebase", "push", "pull", "reset"):
                if op == "reset" and not any(x == "--hard" for x in rest[1:]):
                    continue  # 只读 reset 不在禁列
                return op
            if op == "fetch" and "--all" in rest[1:]:
                return "fetch --all"
    return None


def safe_git(args: List[str], repo: str, *, run_fn=None, timeout: int = 30) -> dict:
    """所有 git 子进程的唯一入口：不可逆动作代码级拒绝，不进任何重试。"""
    bad = _forbidden_git(args)
    if bad:
        return {"ok": False, "fault": "GIT_IRREVERSIBLE", "op": bad,
                "final": "stop", "detail": f"irreversible git op '{bad}' refused; no retry/merge/rebase"}
    run = run_fn or subprocess.run
    try:
        p = run(args, cwd=repo, capture_output=True, text=True, timeout=timeout)
        return {"ok": p.returncode == 0, "exit_code": p.returncode,
                "stdout": (p.stdout or "")[-1000:], "stderr": (p.stderr or "")[-1000:]}
    except Exception as e:  # noqa: BLE001 - 转结构化，不让异常冒泡
        return {"ok": False, "fault": type(e).__name__, "detail": str(e), "final": "report_only"}


def run_tests_bounded(cmd: List[str], *, trace=None, timeout: Optional[int] = None,
                      run_fn=None) -> dict:
    """F1：硬超时 + 重试 1 次。timeout 只能收紧不能放宽（<=30s）。"""
    t = TEST_HARD_TIMEOUT_SEC if timeout is None else min(timeout, TEST_HARD_TIMEOUT_SEC)
    run = run_fn or subprocess.run
    attempts = 0
    last = {"ok": False, "fault": "F1", "detail": "not run"}
    while attempts <= TEST_MAX_RETRIES:      # 上界写死：最多 2 次尝试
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
    # 降级终点：测试未验证 -> 只报告不改文件，不生成 patch
    last.update({"attempts": attempts, "final": "report_only",
                 "detail": last.get("detail", "") + " | 测试未验证，只输出根因分析，不生成 patch"})
    return last


def api_call_with_backoff(fn: Callable, *, trace=None, sleep_fn=None) -> dict:
    """F2：最多 2 次重试，退避 2s->4s，上界写死 4s；调用方无法增加次数或退避。"""
    sleep = sleep_fn or __import__("time").sleep
    attempts = 0
    last = {"ok": False, "fault": "F2", "detail": "not run"}
    delays: List[float] = []
    while attempts <= API_MAX_RETRIES:      # 上界写死：<=2 次重试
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
            # 退避：索引 0->2s, 索引 1->4s；min 保证绝不超过写死的 4s 上界
            delay = min(BACKOFF_SEC[min(attempts - 1, len(BACKOFF_SEC) - 1)], BACKOFF_CAP_SEC)
            delays.append(delay)
            sleep(delay)
    # 降级终点：脱离 LLM，本地规则只读分析，不改任何文件
    last.update({"attempts": attempts, "delays": delays, "final": "report_only",
                 "detail": last.get("detail", "") + " | 停止 API 调用，改本地规则只读分析，不改文件"})
    return last


def git_apply_checked(patch_path: str, repo: str, *, trace=None, run_fn=None) -> dict:
    """F3：git apply --check 前置探测 -> 冲突不重试/不 merge/rebase -> 只报告。"""
    # 前置探测：--check 只检查不改工作区
    chk = safe_git(["git", "apply", "--check", patch_path], repo, run_fn=run_fn)
    if trace:
        trace.emit("PATCH", "git apply --check", patch_path,
                   f"ok={chk.get('ok')}", "F3 前置探测：上下文对不上即停，不重试",
                   fault=None if chk.get("ok") else "F3")
    if not chk.get("ok"):
        return {"ok": False, "fault": "F3", "stage": "apply_check",
                "final": "stop_report_only", "detail": (chk.get("stderr") or "conflict")[:600],
                "reason": "git apply --check 失败：停在冲突点，输出冲突清单+人工建议；禁 merge/rebase/重试"}
    # 探测通过才真正 apply 一次（同样不重试）
    ap = safe_git(["git", "apply", patch_path], repo, run_fn=run_fn)
    ap["attempts"] = 1
    ap["fault"] = "" if ap.get("ok") else "F3"
    if not ap.get("ok"):
        ap["final"] = "stop_report_only"
        ap["reason"] = "apply 一次即停，不重试、不自动 merge/rebase"
    return ap
