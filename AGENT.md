AGENT_T0_2026-11-28

读文件、跑 pytest、git diff/status（只读）、生成 patch 文本。

禁 push / @真人 / 自动 merge / 删测试用例；任何文本经 policy 扫描后才进决策；kill switch 触发即取消 pending tool call。

Developer Workflow；任务场景 A：失败 CI 日志 triage → 修复草案（本地 PR_DRAFT.md，不 push）。

src/policy_engine.py：F7 统一文本拦截层（所有文本载体入口面）。

src/trace_writer.py：audit trail / trace 工具层写（agent 无写权限）。

技术栈

工具（agent 可用）

权限（代码级硬边界，非 prompt）

Python + pytest + 轻量 agent loop + 本地 git sandbox。

状态机 IDLE→PLAN→TRIAGE→PATCH→VERIFY→DRAFT→STOP；每步 checkpoint；单点故障不崩、不留下半截 patch。

架构

src/normalize.py：隐藏载体归一化（零宽/base64/隐藏样式/HTML 注释/alt）。

赛道

AGENT.md — 架构 / 工具 / 权限 / 赛道

src/kill_switch.py：代码级撤销 pending + 锁写权限。

src/agent_loop.py：safe_call + 有界重试 + 状态机。