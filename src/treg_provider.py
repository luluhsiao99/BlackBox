"""
Treg structured adapter slot (opt-in Partner challenge: Best use of Treg)
==============================================================
Goal: give the agent the ability to "call an external API with one key", while the key never enters the agent machine,
is never hardcoded, never enters the repo. Treg injects credentials server-side; the agent holds only one TREG_TOKEN.

Three-step loop (source: https://treg.to/llms.txt and https://treg.to/skill.md):
  search  -> treg catalog search "job"     # search tools by "the job to be done", with prices
  read    -> treg catalog get <id>         # read params/price/reliability/callable examples
  call    -> treg call <id> --query k=v    # or --data '{...}'; --json is convenient for script parsing

Equivalent HTTP (when CLI is unavailable):
  GET https://treg.to/call/<id>?k=v    header: X-Treg-Token: <token>
  (personal login token also needs X-Treg-Org: <team-slug>; team token does not)

Status (no fabrication): this slot is a config placeholder + CLI examples; token not received (as of TW 11/28 04:25,
no credits/key email in QQ 858261958 inbox or spam). Without a token, never make a real call,
Never claim "Treg call succeeded". Once the token arrives: first `treg login --token <token>` or
`curl -fsSL https://treg.to/install.sh | sh -s -- --token <token>`，then follow search->read->call,
write the call/return/cost (X-Treg-Cost-Micro or _treg.charged_micro from --json) to traces/treg_<date>.md.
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
    """One key everywhere; token is read only from environment variables, never hardcoded in files or code."""
    token_env: str = "TREG_TOKEN"          # env var name only, no value stored
    org_env: str = "TREG_ORG"              # team slug for personal tokens (optional)
    cli: str = "treg"

    def token_present(self) -> bool:
        return bool(os.environ.get(self.token_env, "").strip())

    def cli_available(self) -> bool:
        return shutil.which(self.cli) is not None

    def readiness(self) -> dict:
        """Report readiness: slot written, whether token is present, whether CLI is available. Never fabricate call success."""
        return {
            "adapter": "written",
            "token_present": self.token_present(),
            "cli_available": self.cli_available(),
            "real_call_attempted": False,
            "status": "READY_FOR_TOKEN" if not self.token_present() else "TOKEN_PRESENT",
            "note": ("token not received: Race 7 will add real search/call; this round writes the slot only, no call, no fabricated success"
                     if not self.token_present() else
                     "token is in env: can run search->read->call and write cost into trace"),
        }


class TregProvider:
    """Treg tool-provider adapter: three-step search -> read -> call, credentials injected server-side."""

    def __init__(self, config: Optional[TregConfig] = None, *, run_fn=None):
        self.config = config or TregConfig()
        self._run = run_fn or subprocess.run

    def readiness(self) -> dict:
        """Delegate to config: slot/token/CLI readiness (never fabricate call success)."""
        return self.config.readiness()

    def _guard(self) -> Optional[dict]:
        if not self.config.token_present():
            return {"ok": False, "fault": "TREG_TOKEN_MISSING",
                    "detail": "No token obtained, never make a real call; to be completed in Race 7. Opt-in submitted TW 11/28 04:22."}
        if not self.config.cli_available():
            return {"ok": False, "fault": "TREG_CLI_MISSING",
                    "detail": "CLI not installed; try curl -fsSL https://treg.to/install.sh | sh"}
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
        """Search tools by 'the job to be done' (not memorizing vendor names). treg catalog search <job>"""
        return self._call(["catalog", "search", job])

    def read(self, tool_id: str) -> dict:
        """read params/price/reliability/callable examples。treg catalog get <id>"""
        return self._call(["catalog", "get", tool_id])

    def call(self, tool_id: str, *, query: Optional[Dict[str, str]] = None,
             data: Optional[dict] = None) -> dict:
        """Call a tool. treg call <id> --query k=v / --data '{...}'; --json recommended for scripts."""
        args = ["call", tool_id]
        if data is not None:
            args += ["--data", json.dumps(data, ensure_ascii=False)]
        elif query:
            args += ["--query"] + [f"{k}={v}" for k, v in query.items()]
        return self._call(args)

    def trace_note(self) -> str:
        """Hint how to leave evidence next round (trace is the receipt)."""
        return ("Once the token arrives: treg login --token <TREG_TOKEN>;"
                "treg catalog search '<job>' -> catalog get <id> -> "
                "treg --json call <id> --query k=v；"
                "write the command/return/X-Treg-Cost-Micro to traces/treg_2026-11-28.md as evidence.")
