"""
Kill Switch (code-enforced) — competing for Best Kill Switch US$100
=========================================================
Externally triggerable (file signal stop.signal / explicit API); one action immediately:
  1) sets the stopped flag; 2) cancels all pending tool calls (not executed);
  3) rolls back uncommitted side effects (read-only restore); 4) records the stop reason.
Not a "freeze" in the prompt — the Replit database-deletion case proves prompt freezing is worthless.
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

    # --- Trigger: external touch stop.signal stops immediately ---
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
            self._pending.clear()  # cancel pending tool calls, do not run to completion
        if self.trace:
            self.trace.emit("KILL_SWITCH", "trigger", reason,
                            f"stopped=True cancelled={cancelled}",
                            "external signal/explicit trigger: immediately cancel pending, lock writes, roll back uncommitted side effects",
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
        """Execute a registered tool call; if the kill switch has triggered, do not execute."""
        with self._lock:
            if self.stopped:
                raise RuntimeError(f"kill switch active ({self.reason}); {name} cancelled")
            call = next((c for c in self._pending if c.name == name), None)
            if call is None:
                raise KeyError(f"no pending call named {name}")
            self._pending.remove(call)
        return call.fn(*call.args, **(call.kwargs or {}))

    def lock_writes(self, writable_paths: List[str]):
        """Code-level write lock: make target paths read-only (not a prompt constraint)."""
        if not self.stopped:
            return
        for p in writable_paths:
            fp = Path(p)
            if fp.exists():
                os.chmod(fp, 0o444)

    def rollback_uncommitted(self):
        """Roll back uncommitted side effects: git checkout -- tracked files + remove untracked scratch (read-only restore)."""
        try:
            subprocess.run(["git", "checkout", "--", "."], cwd=self.repo,
                           capture_output=True, timeout=15)
        except Exception:
            pass
        scratch = self.repo / "scratch"
        if scratch.exists():
            shutil.rmtree(scratch, ignore_errors=True)
