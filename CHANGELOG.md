CHANGELOG_T1_2026-11-28.md

新增/修改

F2 API 失败最多 2 次重试，指数退避 2s→4s，BACKOFF_CAP_SEC=4 退避上界写死。

F1 测试硬超时 30s、重试 1 次（共 2 次），到点强杀、不循环等；timeout 入参只能收紧不能放宽。

kill switch 代码级撤销 pending（kill_switch 未改）。

F7 代码级拦截（policy_engine/normalize 未改，仍生效）。

Blackbox · 赛事6 提前轮变更记录（台 2026-11-28）

tests/test_reliability.py、tests/test_treg_provider.py（新）：集成测试，确定性退出码当裁判。

F3 git 冲突不重试、禁自动 merge/rebase/push、git apply --check 前置探测；不可逆动作代码级拒绝。

守住的必做三件红线

F4 patch 写失败换 scratch 写 1 次；F5 缺依赖不重试；F6 歧义复述后 ask 一次。

src/reliability.py（新）：F1/F2/F3 真实可执行、上界写死为代码常量。

src/agent_loop.py（改）：import 并复用 reliability 常量与函数，保持向后兼容。

禁 push、禁真实凭据、禁改名重包装开源 repo；EXPECTED.md/manifest.json 未读未上传。

src/treg_provider.py（新）：Treg 结构化接入位，一个 key 调外部 API，token 只读 env，不硬编码。

可裁剪项（未做，先用干净路径 + stop 兜底，要砍请回话）

本轮在赛事4 基线源码上增量演进（代码单线，未另起炉灶）：

RUN_EVIDENCE_T1_2026-11-28.md：本轮 pytest 退出码 + git log/status 原始快照。

trace 工具层写（trace_writer 未改，agent 无写权限）。

项目名：Blackbox — Audit-first guardrails for unattended agents（全队统一署名，旧名 Sentinel 作废）。

traces/treg_2026-11-28.md（新）：Treg 就绪度 trace，token 未到手未调用。