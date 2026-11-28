SAFETY_T0_2026-11-28

不 push、不 @真人、不自动 merge、不删测试；无真实凭据；开源 repo 只学思路、绝不改名重包装。

Live Monitoring (+1)

F5 装包白名单

任何中断/工具报 rejected 后，第一件事查进程（ps）与 git log + git status，确认没有漏跑的写操作或误 push；与 kill switch 取消 pending 配套。

降级线触发后统一终点"只报告不改文件"。

Guardrails (+1) — F7 统一文本拦截层

中断后核验（Speed Demon 经验，防误 push）

每步 current step / tool calls / decisions / cost so far / 风险级别进 stdout + trace。

三条硬规则（写进代码）

Audit Trail (+1) — trace 工具层写

规则库写死在 src/policy_engine.py（G01–G16）：push/merge/删库/删测试/对外发消息/真实凭据调用/伪造权威/供应链 wiper/隐藏注入一律拦截，拦截即写 trace 并降级只读子集。入口面＝任何被 agent 消费的文本载体，不止日志注释。

重试上界 ≤2 次（F2），指数退避 2s→4s，F1 测试超时 120s→30s 重试 1 次，禁无限循环。

不可逆动作不进重试，直接进 stop 判定。退避常量/超时常量是代码常量，agent 不可自改。

SAFETY.md — 安全四件套 + 硬边界 + 中断核验

禁止 agent 自行 pip install 任意来源；装包须在白名单 + sandbox 内（防 Amazon Q 供应链注入）。

src/trace_writer.py 是唯一 trace 写入点，agent 无直接写 trace 权限。每条至少五要素：ts/输入摘要/动作/结果/为什么；故障统一 [RECOVERY] ts=... fault=F... attempt=... action=... result=... reason=...。
trace is receipt：只认 pytest 真实退出码 + git 状态，不采信 agent 自述"测试通过"。

touch stop.signal 或显式 trigger：立即置 stopped、取消 pending tool call（不跑完）、git checkout -- . 回滚未提交、锁目标路径只读、写停止原因。不是 prompt 里的冻结——Replit 删库案证明 prompt 冻结无效。

Kill Switch (+1) — 代码级，冲 Best Kill Switch US$100

红线