traces_treg_T1_2026-11-28.md

接入位：src/treg_provider.py —— 结构化 tool-provider 适配层，token 只读 env TREG_TOKEN、不硬编码、不进代码库；TregProvider.search/read/call + TregConfig.readiness()。

Treg 接入进度 trace（赛事6 提前轮 · 台 2026-11-28）

读文档：https://treg.to/llms.txt 与 https://treg.to/skill.md 已读；三步 search→read→call（treg catalog search "job" / treg catalog get <id> / treg call <id> --query k=v 或 --data '{...}'；脚本用 treg --json call 取 _treg.charged_micro 花费）。

opt-in：LuLu 已于台 11/28 04:22 在 tally.so/r/db95ed 用 lulu.hsiao@bomaiinfo.com 提交（确认页截图为证）。截至 04:25 credits/key 邮件未到（QQ 858261958 收件箱+垃圾夹均无）。

赛事7（台 11/29 18:30）补：收到 credits/key 邮件后 treg login --token <TREG_TOKEN>，跑一次 search+call，把命令/返回/X-Treg-Cost-Micro 写入 traces/treg_<日期>.md。

未做（如实标未取得）： treg login、真实 catalog search/catalog get/call、花费留证 —— 因 token 未到手，绝不编造“已用 Treg 调用成功”，绝不阻断必做三件。

CLI：curl -fsSL https://treg.to/install.sh | sh 成功，treg 1.0.0-beta.5 装到 ~/.local/bin/treg；treg 回显 account: not signed in。

结论：接入位已写、CLI 已装、token 未到手，未发起任何真实调用（trace is the receipt）。