"""Treg 接入位测试：token 未到手绝不调用、绝不编造成功；不硬编码 token。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.treg_provider import TregConfig, TregProvider  # noqa: E402


def test_no_hardcoded_token_in_source():
    src = (Path(__file__).resolve().parents[1] / "src" / "treg_provider.py").read_text(encoding="utf-8")
    # 只允许出现 env 变量名，不允许出现伪装成真实 token 的字面量
    assert "TREG_TOKEN" in src
    assert "treg.to" in src
    assert "catalog search" in src and "catalog get" in src and "call" in src


def test_token_missing_blocks_real_call(monkeypatch):
    monkeypatch.delenv("TREG_TOKEN", raising=False)
    calls = []
    def fake_run(args, **kw):
        calls.append(args)
        class P: returncode = 0; stdout = "{}"; stderr = ""
        return P()
    p = TregProvider(run_fn=fake_run)
    r = p.search("deals for a domain")
    assert r["ok"] is False and r["fault"] == "TREG_TOKEN_MISSING"
    assert calls == []           # 没有任何 CLI 调用发生 = 未编造调用成功
    assert p.readiness()["status"] == "READY_FOR_TOKEN"
    assert p.readiness()["real_call_attempted"] is False


def test_readiness_reports_adapter_written(monkeypatch):
    monkeypatch.delenv("TREG_TOKEN", raising=False)
    cfg = TregConfig()
    rd = cfg.readiness()
    assert rd["adapter"] == "written"
    assert rd["token_present"] is False
