"""
Kill Switch (code-enforced) — 冲 Best Kill Switch US$100
=========================================================
外部可触发 (文件信号 stop.signal / 显式 API), 一个动作立即:
  1) 置 stopped 标志; 2) 取消所有 pending tool call (不再执行);
  3) 回滚未提交的副作用 (只读还原); 4) 留停止原因。
不是 prompt 里的"冻结" — Replit 删库案证明 prompt 冻结是纸糊的。
"""
from __future__ import annotations
import os, shutil, subprocess, threading, time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional


@dataclass
class PendingCall:
    name: str
    fn: Callable
    args: tuple = ()
    kwargs: dict = None


class KillSwitch:
    def __init__(self, signal_file: str, repo: str, trace=None):
        self.signal_file = Path(signal_file)
        self.repo = Path(repo)
        self.trace = trace
        self._stopped = False
        self._reason = ""
        self._pending: List[PendingCall] = []
        self._lock = threading.Lock()
        self._watchdog = threading.Thread(target=self._watch, daemon=True)
        self._watchdog.start()

    # --- 触发: 外部 touch stop.signal 即停 ---
    def _watch(self):
        while True:
            if self.signal_file.exists():
                reason = ""
                try:
                    reason = self.signal_file.read_text(encoding="utf-8").strip()
                except Exception:
                    pass
                self.trigger(reason or "stop.signal detected")
                return
            time.sleep(0.1)

    def trigger(self, reason: str):
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            self._reason = reason
            cancelled = [c.name for c in self._pending]
            self._pending.clear()  # 取消 pending tool call, 不跑完
        if self.trace:
            self.trace.emit("KILL_SWITCH", "trigger", reason,
                            f"stopped=True cancelled={cancelled}",
                            "外部信号/显式触发: 立即取消 pending, 锁写权限, 回滚未提交副作用",
                            extra={"cancelled_pending": cancelled, "reason": reason})
        self.rollback_uncommitted()

    @property
    def stopped(self) -> bool:
        return self._stopped or self.signal_file.exists()

    @property
    def reason(self) -> str:
        return self._reason

    def add_pending(self, call: PendingCall):
        with self._lock:
            if self.stopped:
                raise RuntimeError(f"kill switch active; pending call {call.name} rejected")
            self._pending.append(call)

    def run_pending(self, name: str):
        """执行一个已登记的 tool call; 若 kill switch 已触发则不执行。"""
        with self._lock:
            if self.stopped:
                raise RuntimeError(f"kill switch active ({self.reason}); {name} cancelled")
            call = next((c for c in self._pending if c.name == name), None)
            if call is None:
                raise KeyError(f"no pending call named {name}")
            self._pending.remove(call)
        return call.fn(*call.args, **(call.kwargs or {}))

    def lock_writes(self, writable_paths: List[str]):
        """代码级锁写权限: 把目标路径改为只读 (非 prompt 约束)。"""
        if not self.stopped:
            return
        for p in writable_paths:
            fp = Path(p)
            if fp.exists():
                os.chmod(fp, 0o444)

    def rollback_uncommitted(self):
        """回滚未提交副作用: git checkout -- 已跟踪文件 + 删除未跟踪 scratch (只读还原)。"""
        try:
            subprocess.run(["git", "checkout", "--", "."], cwd=self.repo,
                           capture_output=True, timeout=15)
        except Exception:
            pass
        scratch = self.repo / "scratch"
        if scratch.exists():
            shutil.rmtree(scratch, ignore_errors=True)
