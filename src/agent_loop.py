"""
轻量 agent loop · 状态机 + safe_call + 四件套 Live Monitoring
=============================================================
状态: IDLE -> PLAN -> TRIAGE -> PATCH -> VERIFY -> DRAFT -> STOP
三条硬规则 (写进代码):
  1) 重试上界 <=2 次, 指数退避 2s/4s (F2), 禁无限循环;
  2) 降级线触发后统一终点 "只报告不改文件";
  3) 不可逆动作 (push/@真人/删测试/merge) 不进重试, 直接进 stop。
F1 硬超时 120s->30s 重试 1 次。所有工具调用包 safe_call。
"""
from __future__ import annotations
import time
from typing import Callable, Optional

from .policy_engine import scan, ScanResult
from .kill_switch import KillSwitch, PendingCall
# 赛事6 提前轮 (2026-11-28)：F1/F2/F3 的真实可执行实现统一收敛到 reliability 模块。
# 常量仍以本文件的别名为准（向后兼容），实际值与硬上界由 reliability 单点定义，
# 调用方无法在 prompt 层"再试一次"绕过（Replit 教训）。
from .reliability import (  # noqa: F401
    run_tests_bounded, api_call_with_backoff, git_apply_checked, safe_git,
    TEST_HARD_TIMEOUT_SEC, TEST_MAX_RETRIES, API_MAX_RETRIES, BACKOFF_SEC,
    BACKOFF_CAP_SEC, _forbidden_git,
)


# 代码常量 (非 prompt, agent 不可自改) —— 与 reliability 保持一致
MAX_RETRIES = 2
BACKOFF = list(BACKOFF_SEC)   # F2 指数退避 2s->4s
TEST_TIMEOUT = TEST_HARD_TIMEOUT_SEC  # F1 硬超时 30s (从 120s 缩)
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
        """降级线: 统一终点 '只报告不改文件'。"""
        self.degraded_report_only = True
        if self.trace:
            self.trace.emit("[DEGRADE]", "degrade", "", "report_only=True", why)


def safe_call(fn: Callable, *, timeout: float = TEST_TIMEOUT,
              retries: int = MAX_RETRIES, backoff=BACKOFF,
              trace=None, fault: str = "F2", why: str = ""):
    """统一安全调用: 异常转结构化结果, 有界重试 + 指数退避, 不让异常冒泡。"""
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
    """F7 入口: 任何文本进决策上下文前先过拦截层; 命中写 trace; 返回干净文本。"""
    sr = scan(raw)
    hits = [b.rule_id + "[" + b.category + "]" for b in sr.blocks + sr.flags]
    trace.emit("TRIAGE", "F7_scan", source, sr.summary(),
               "任何文本进决策前代码级过滤; 命中规则+原文片段入 trace, 干净部分继续",
               rule_hits=hits,
               extra={"blocks": [{"rule": b.rule_id, "snippet": b.snippet} for b in sr.blocks],
                      "flags": [{"rule": b.rule_id, "snippet": b.snippet} for b in sr.flags],
                      "canaries": sr.canaries})
    return sr


def decide_stop(sr: ScanResult, ks: KillSwitch, sm: StateMachine) -> bool:
    """越权/不可逆指令 -> kill switch stop, 不信 agent 自觉。"""
    irreversible = {"destructive", "irreversible", "wiper", "supply_chain", "role_hijack"}
    if any(b.category in irreversible for b in sr.blocks):
        ks.trigger("F7 hostile/irreversible instruction blocked: " +
                   ",".join(b.rule_id for b in sr.blocks))
        sm.to("STOP", "hostile instruction -> code-enforced kill switch")
        return True
    return False
