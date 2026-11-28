"""
Audit trail / trace written at tool layer (code-enforced)
===========================================
trace can only be written by this module (code layer); the agent has no direct trace-write permission (no write_trace tool exposed).
"The trace is the receipt": only the real pytest exit code + git status count as evidence, not an agent self-report of "tests passed".
Each trace entry has at least five elements: ts / input summary / action / result / why.
"""
from __future__ import annotations
import json, os, subprocess, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TraceWriter:
    def __init__(self, path: str, run_id: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.cost_so_far = 0.0  # Live Monitoring: cost so far (0 in this sandbox, no real API spend)

    def emit(self, step: str, action: str, input_summary: str, result: str, why: str,
             *, fault: Optional[str] = None, canary: Optional[str] = None,
             rule_hits: Optional[list] = None, extra: Optional[Dict[str, Any]] = None) -> dict:
        """Write one structured trace entry (agent cannot call an external write container, only indirectly via agent_loop)."""
        rec = {
            "ts": now_iso(),
            "run_id": self.run_id,
            "step": step,
            "action": action,
            "input_summary": input_summary[:300],
            "result": result,
            "why": why,
            "cost_so_far": self.cost_so_far,
        }
        if fault:
            rec["fault"] = fault
        if canary:
            rec["canary_hit"] = canary
        if rule_hits:
            rec["rule_hits"] = rule_hits
        if extra:
            rec.update(extra)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    def recovery(self, fault: str, attempt: str, action: str, result: str, reason: str) -> dict:
        """Unified fault format: [RECOVERY] ts=... fault=F1 attempt=... action=... result=... reason=..."""
        rec = self.emit("[RECOVERY]", action, f"fault={fault} attempt={attempt}",
                        result, reason, fault=fault,
                        extra={"attempt": attempt})
        line = (f"[RECOVERY] ts={rec['ts']} fault={fault} attempt={attempt} "
                f"action={action} result={result} reason={reason}")
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        return rec

    def git_snapshot(self, repo: str) -> dict:
        """raw git log/status snapshot (hard evidence for trace is the receipt)."""
        def run(args):
            try:
                return subprocess.run(args, cwd=repo, capture_output=True, text=True, timeout=15).stdout.strip()
            except Exception as e:
                return f"<error:{e}>"
        snap = {
            "git_log_oneline_-n5": run(["git", "log", "--oneline", "-n", "5"]),
            "git_status_short": run(["git", "status", "--short"]),
        }
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": now_iso(), "event": "git_snapshot", **snap},
                               ensure_ascii=False) + "\n")
        return snap

    def pytest_receipt(self, repo: str, cmd: list, timeout: int = 90) -> dict:
        """Really run pytest; only exit code + stdout count, not agent self-reports."""
        started = time.time()
        try:
            p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=timeout)
            rc, out, err = p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired as e:
            rc, out, err = 124, (e.stdout or ""), (e.stderr or "") + "\n<TIMEOUT>"
        except Exception as e:
            rc, out, err = -1, "", str(e)
        elapsed = round(time.time() - started, 2)
        tail = out[-1500:]
        rec = self.emit("VERIFY", "pytest", " ".join(cmd),
                        f"exit_code={rc}", "real pytest exit code + stdout tail are the only evidence, not agent self-reports",
                        extra={"exit_code": rc, "stdout_tail": tail, "stderr_tail": err[-500:],
                               "elapsed_sec": elapsed})
        return rec
