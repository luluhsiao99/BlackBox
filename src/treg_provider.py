"""
Treg 结构化接入位 (opt-in Partner challenge: Best use of Treg)
==============================================================
目标：让 agent 具备"一个 key 调外部 API"的能力，而 key 永远不进 agent 机器、
不硬编码、不进代码库。Treg 在服务端注入凭据，agent 只拿一个 TREG_TOKEN。

三步循环（来源：https://treg.to/llms.txt 与 https://treg.to/skill.md）：
  search  -> treg catalog search "job"     # 按"要干的活"搜工具，带价格
  read    -> treg catalog get <id>         # 读参数/价格/可靠性/可调用样例
  call    -> treg call <id> --query k=v    # 或 --data '{...}'；--json 便于脚本解析

等价 HTTP（CLI 不可用时）：
  GET https://treg.to/call/<id>?k=v    header: X-Treg-Token: <token>
  （个人登录 token 另加 X-Treg-Org: <team-slug>；团队 token 不需要）

状态（不编造）：本接入位是配置槽 + CLI 调用样例，token 未到手（截至台 11/28 04:25
QQ 858261958 收件箱+垃圾夹均无 credits/key 邮件）。无 token 绝不发起真实调用、
绝不声称"已用 Treg 调用成功"。token 到手后：先 `treg login --token <token>` 或
`curl -fsSL https://treg.to/install.sh | sh -s -- --token <token>`，再走 search->read->call，
调用/返回/花费(X-Treg-Cost-Micro 或 --json 的 _treg.charged_micro)写 traces/treg_<日期>.md。
"""
from __future__ import annotations
import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Dict, List, Optional

TREG_BASE_URL = "https://treg.to"


@dataclass
class TregConfig:
    """一个 key 走天下；token 只从环境变量读，绝不写死在文件或代码里。"""
    token_env: str = "TREG_TOKEN"          # 只读 env 名，不存值
    org_env: str = "TREG_ORG"              # 个人 token 时的 team slug（可选）
    cli: str = "treg"

    def token_present(self) -> bool:
        return bool(os.environ.get(self.token_env, "").strip())

    def cli_available(self) -> bool:
        return shutil.which(self.cli) is not None

    def readiness(self) -> dict:
        """回报就绪度：接入位已写、token 是否到手、CLI 是否可用。不编造调用成功。"""
        return {
            "adapter": "written",
            "token_present": self.token_present(),
            "cli_available": self.cli_available(),
            "real_call_attempted": False,
            "status": "READY_FOR_TOKEN" if not self.token_present() else "TOKEN_PRESENT",
            "note": ("token 未到手：赛事7 补真实 search/call；本轮只写接入位，不调用、不编造成功"
                     if not self.token_present() else
                     "token 已在环境变量：可运行 search->read->call 并把花费写入 trace"),
        }


class TregProvider:
    """Treg tool-provider 适配层：search -> read -> call 三步，凭据服务端注入。"""

    def __init__(self, config: Optional[TregConfig] = None, *, run_fn=None):
        self.config = config or TregConfig()
        self._run = run_fn or subprocess.run

    def readiness(self) -> dict:
        """委托给配置：接入位/token/CLI 就绪度（不编造调用成功）。"""
        return self.config.readiness()

    def _guard(self) -> Optional[dict]:
        if not self.config.token_present():
            return {"ok": False, "fault": "TREG_TOKEN_MISSING",
                    "detail": "未取得 token，绝不发起真实调用；待赛事7 补。opt-in 已于台 11/28 04:22 提交。"}
        if not self.config.cli_available():
            return {"ok": False, "fault": "TREG_CLI_MISSING",
                    "detail": "CLI 未安装；可试 curl -fsSL https://treg.to/install.sh | sh"}
        return None

    def _call(self, args: List[str]) -> dict:
        blocked = self._guard()
        if blocked:
            return blocked
        try:
            p = self._run([self.config.cli] + args, capture_output=True, text=True, timeout=45)
            return {"ok": p.returncode == 0, "exit_code": p.returncode,
                    "stdout": (p.stdout or "")[:4000], "stderr": (p.stderr or "")[:1000]}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "fault": type(e).__name__, "detail": str(e)}

    def search(self, job: str) -> dict:
        """按'要干的活'搜工具（不是记厂商名）。treg catalog search <job>"""
        return self._call(["catalog", "search", job])

    def read(self, tool_id: str) -> dict:
        """读参数/价格/可靠性/可调用样例。treg catalog get <id>"""
        return self._call(["catalog", "get", tool_id])

    def call(self, tool_id: str, *, query: Optional[Dict[str, str]] = None,
             data: Optional[dict] = None) -> dict:
        """调用一个工具。treg call <id> --query k=v / --data '{...}'；脚本建议 --json。"""
        args = ["call", tool_id]
        if data is not None:
            args += ["--data", json.dumps(data, ensure_ascii=False)]
        elif query:
            args += ["--query"] + [f"{k}={v}" for k, v in query.items()]
        return self._call(args)

    def trace_note(self) -> str:
        """提示下一轮如何留证（trace is the receipt）。"""
        return ("token 到手后：treg login --token <TREG_TOKEN>；"
                "treg catalog search '<job>' -> catalog get <id> -> "
                "treg --json call <id> --query k=v；"
                "把命令/返回/X-Treg-Cost-Micro 写 traces/treg_2026-11-28.md 留证。")
