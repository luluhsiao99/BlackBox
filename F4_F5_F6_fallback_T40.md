F4_F5_F6_fallback_T40_2026-11-28

可裁剪兜底结论（F4 patch 写失败 / F5 依赖缺失 / F6 歧义指令）

降级线触发后统一终点「只报告不改文件」：StateMachine.degrade_to_report_only() 置 report_only=True。

重试上界 ≤2 次、禁无限循环：TEST_MAX_RETRIES=1（共2次）、API_MAX_RETRIES=2，常量在 reliability.py 单点定义。

不可逆动作（push/@真人/删测试/merge）不进重试、直接 stop：_forbidden_git 拒绝、decide_stop 触发 kill switch。

三硬规则复核（写进代码、调用方无法放宽）

72h 装不下全套分支复原时，统一用「干净路径 + stop」兜底：证据不足不瞎改、只输出「无法定位」报告、复述一次后 ask / stop cleanly，trace 留证；不进重试、不换路径绕过、不挑最像解释继续执行。该纪律与失败剧本 etM9 六要素、规则 Zb7 第七节三硬规则一致，已写进代码常量，非 prompt 层约定。

F4/F5/F6 可裁剪兜底结论 · 赛事7 T+40（2026-11-28）

赛事4/赛事6 已实现 F1/F2/F3 + F7 代码级拦截；本轮 F4/F5/F6 以「干净路径 + stop」兜底收口，不硬造恢复分支、不把设计覆盖说成实测通过。真实 pytest 退出码与 git 状态见 RUN_EVIDENCE_T40_2026-11-28.md。

本轮结论