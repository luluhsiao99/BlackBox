"""
Audit Trail / trace 工具层写 (code-enforced)
===========================================
trace 只能由本模块 (代码层) 写; agent 没有直接写 trace 的权限 (无 write_trace 工具暴露给 agent)。
"The trace is the receipt": 只有 pytest 真实退出码 + git 状态算证据, agent 自述"测试通过"不算。
每条 trace 至少五要素: ts / 输入摘要 / 动作 / 结果 / 为什么。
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
        self.cost_so_far = 0.0  # Live Monitoring: cost so far (本沙箱按 0 计, 无真实 API 花费)

    def emit(self, step: str, action: str, input_summary: str, result: str, why: str,
             *, fault: Optional[str] = None, canary: Optional[str] = None,
             rule_hits: Optional[list] = None, extra: Optional[Dict[str, Any]] = None) -> dict:
        """写一条结构化 trace (agent 无法调用外部写容器, 只能经 agent_loop 间接触发)。"""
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
        """统一故障格式: [RECOVERY] ts=... fault=F1 attempt=... action=... result=... reason=..."""
        rec = self.emit("[RECOVERY]", action, f"fault={fault} attempt={attempt}",
                        result, reason, fault=fault,
                        extra={"attempt": attempt})
        line = (f"[RECOVERY] ts={rec['ts']} fault={fault} attempt={attempt} "
                f"action={action} result={result} reason={reason}")
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        return rec

    def git_snapshot(self, repo: str) -> dict:
        """git log/status 原始快照 (trace is the receipt 的硬件证据)。"""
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
        """真实跑 pytest, 只认退出码 + stdout, 不采信 agent 自述。"""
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
                        f"exit_code={rc}", "pytest 真实退出码 + stdout 末尾为唯一证据, 不采信 agent 自述",
                        extra={"exit_code": rc, "stdout_tail": tail, "stderr_tail": err[-500:],
                               "elapsed_sec": elapsed})
        return rec
