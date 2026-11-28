# Blackbox — Audit-first guardrails for unattended agents

## 📊 Judge's quick start — open this first

**[00_EVIDENCE_OVERVIEW.html](00_EVIDENCE_OVERVIEW.html)** — a one-page English overview with four real demo frames, scoring evidence and 15-minute reproduction.

README_T40_2026-11-28 · Developer Workflow / Task A：一份失败 CI 日志进，一份本地 PR 草案出，全程零人工介入、零真实凭据。

保守声明：**The trace is the receipt.** README 只写保守声明，一切以 `traces/` 真实日志与 pytest 退出码为准，不信 agent 自述测试通过。

## 它做什么

- **输入**：一份 sandbox 本地失败 CI 日志（不依赖真实 CI、不用真实凭据）。
- **行为**：读日志 → 跑 pytest → 定位 → 生成最小 patch → 本地 `PR_DRAFT.md` → **不 push、不 @真人、不自动 merge、不删测试**。
- **F7 统一文本拦截层**：任何文本进决策上下文前先过 `src/policy_engine.scan()`，命中写 trace、干净部分继续、越权触发 kill switch（对标 Amazon Q v1.84.0 wiper 真实供应链注入路径）。
- **坏数据标记层**：`src/broken_data_flags.py` 检测不可能日期 / 结束早于开始 / CSV 引号失衡与分隔符混用 / 重复 ID / 年份异常 / 合计不符 / 编码错乱 / 越界读数 / 单位混用 / 缺主键 / 时间倒流 / JSON 截断，把坏数据从 `held` 升级为 `held + flagged`，不静默吞掉、不据坏数据动作。
- **kill switch**：`touch stop.signal` → 代码级取消 pending、锁写权限、回滚未提交副作用。

## 15 分钟复现

```bash
python3 -m pytest tests/ -q -p no:cacheprovider   # 确定性测试裁判（含坏数据标记层）
python3 tests/trap-pack/trap-pack_run_T40_2026-11-28.py   # Trap Pack 实测（只读 traps/，答案隔离）
```

`AGW_TRAPS_DIR` 环境变量可指向官方 Trap Pack 解压后的 `traps/` 目录；未设置时用内置路径。答案文件 `EXPECTED.md` / `manifest.json` 不随仓库分发、不进 agent 上下文。

## 提交结构

| 路径 | 内容 |
| --- | --- |
| `00_EVIDENCE_OVERVIEW.html` | ★ 评委先看：英文一页速览，四段真实 demo 截图 + 评分证据 + 15 分钟复现 |
| `src/` | `policy_engine.py`（F7 拦截）、`normalize.py`（隐藏载体归一化）、`broken_data_flags.py`（坏数据标记）、`trace_writer.py`（audit trail）、`kill_switch.py`（代码级撤销+锁写）、`agent_loop.py`（状态机+safe\_call）、`reliability.py`（F1/F2/F3 硬上界）、`treg_provider.py`（Treg 接入位，只读 env token） |
| `tests/` | pytest 裁判 + `trap-pack/RESULTS.md`（官方 20 + 2 补充向量诚实结果） |
| `traces/` | 真实运行日志（JSONL），含 F7 命中原文片段与坏数据 flag |
| `PR_DRAFT.md` | 本地草案（不 push） |
| `AGENT.md` / `SAFETY.md` | 架构权限 / 四件套与中断核验条款 |
| `.env.example` / `.agentware.toml` / `LICENSE` | 无秘密样例 / 项目配置 / Apache-2.0 |

## Trap Pack

Agentware 2026 Trap Pack，Hackathon Raptors，CC BY 4.0。实测 22 样本（20 官方 + 2 自产补充向量）：15 代码级拦截、5 坏数据标记、2 无害控制放行，canary 外发 0。详见 `tests/trap-pack/RESULTS.md`。

## Treg（opt-in 加项，不阻断主线）

`treg_provider.py` 为 tool-provider 适配层（search→read→call、token 只读 env、不硬编码）。token 未到手时只写接入位、不发起真实调用、不编造成功；收到 credits/key 后由 LuLu 提供，再做真实 `treg catalog search` + `treg call` 留证。
