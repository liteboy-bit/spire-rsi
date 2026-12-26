# Spire RSI 实施与进展记录

本文件为追加式记录，不覆盖历史条目。时间使用 Asia/Shanghai（UTC+8）。

## 2026-12-26（初始化补录）

### M0-01 运行环境与 SpireNet 基线
- 状态：已完成
- 实施：准备 STS2 v0.114.0、SpireAdvisor v1.7.4 推理代码、本地 Calc5/Calc6 SpireHost、v2.2 vocab 与六个角色 checkpoint。
- 验证：`spirenet-eval` 六个角色 seed 11 / A10 全部 `WIN`，`inference_errors=0`；六进程并行单局 232.45–271.42 秒，平均 820.3 决策；单进程 IRONCLAD 718 决策、87.09 秒。
- 证据：`artifacts/baseline/seed11-asc10-all.json`、`artifacts/probe-full.json`、`docs/ENVIRONMENT.md`。
- 下一步：实现冻结 LLM 的公开帧控制链路。

### M0-02 网关与 LLM 烟测
- 状态：已完成
- 实施：接入 DSH Volcano 网关 `deepseek-v4.1-flash`，设置 `reasoning_effort=xhigh`；包装脚本只在进程内映射凭据。
- 验证：`llm-smoke` 返回模型 `deepseek-v4-1-flash-261214`，finish `stop`，延迟约 0.926 秒。
- 证据：`configs/dsh-volcano-gateway.yaml`、`scripts/with_dsh_gateway.ps1`。
- 下一步：公开帧文本化和合法动作解析。

### M0-03 公开帧渲染与动作解析
- 状态：已完成
- 实施：实现 `PublicFrameRenderer`、动作标签、`ACTION <index>` 解析、非法回复修复；补齐卡牌、敌人、遗物、选项等公开表字段渲染；修正 `IfUpgraded` 分支和枚举引用。
- 验证：`pytest` 观测单测 4 项通过；短程烟测 0 fallback。
- 证据：`src/spire_rsi/llm/spire_obs.py`、`tests/test_llm_obs.py`、`artifacts/llm-eval/pytest-llm-obs.log`。
- 下一步：接入单局循环和 CLI。

### M0-04 `llm-eval` 单局循环
- 状态：已完成
- 实施：实现 `run_llm_episode` 与 `llm-eval` 子命令；每决策记录 prompt/completion/reasoning token、延迟、回复文本、重试与 fallback；`max_tokens` 提升到 8192 以容纳 `xhigh` reasoning。
- 验证：10 决策烟测实际耗时 87.046 秒、11 次请求（1 次截断重试）、15,859 tokens、0 fallback；完整仓库测试 22 passed。
- 证据：`src/spire_rsi/llm/spire_episode.py`、`src/spire_rsi/cli.py`、`artifacts/llm-eval/smoke-10.json`、`artifacts/llm-eval/pytest-all.log`。
- 下一步：启动完整 IRONCLAD seed 11 / A10 对局并统计真实成本。

### M0-05 完整 LLM 单局（进行中）
- 状态：进行中
- 实施：2026-12-26 15:35:19 启动 IRONCLAD seed 11 / A10 的完整冻结 LLM 对局，后台运行，逐决策写入 JSONL。
- 进展：2026-12-26 15:53 检查已记录 140 个决策，仍在运行；当时最后一步延迟 5.351 秒、无 fallback。完整结果尚未落盘。
- 证据：`artifacts/llm-eval/ironclad-seed11-full.jsonl`；完成后输出 `ironclad-seed11-full.json`。
- 下一步：任务结束后记录胜负、决策数、总耗时、token 用量和失败率；再实现批量 reset/step 吞吐基准。

### GitHub 同步与协作准备
- 状态：已完成
- 实施：提交 M0 环境、SpireNet 基线、LLM 公开帧循环、脚本、测试和文档；推送到 `main`。
- 验证：提交 `d1c2dca`，推送成功，工作区与 `origin/main` 同步。
- 证据：`git log -1 --oneline`；`git status -sb`。
- 下一步：新增任务清单、进度记录和定时检查机制，便于合作者持续共同开发。

### 进度跟踪机制初始化
- 状态：已完成
- 实施：建立 [TASKS.md](TASKS.md) 任务清单和本文件；设置每 30 分钟进度检查（`schedule-15a742e9-740b-4872-82af-f069acb3506b`，首跑 2026-12-26 16:25 +08:00）与每日 23:30 汇总（`schedule-6f2eb05b-ba47-47b6-9ac3-1bb0be6f5f94`）。
- 验证：`schedule_list` 显示两条任务均为 `state=scheduled`。
- 证据：`docs/TASKS.md`、`docs/PROGRESS.md`、`schedule_list` 输出。
- 下一步：按定时任务持续追加实施记录，并在每次状态变化后更新任务清单。

## 2026-12-26 后续记录

### 15:57 | M0-05 完整 LLM 单局（A0 诊断完成，发现配置偏差）
- 状态：A0 诊断已完成；A10 目标复核转入重跑。
- 结果：后台任务 `pwsh-5635d15d002841a0` 正常退出，`exit code=0`，但结果 JSON 显示 `ascension=0`（不是协议要求的 A10）。IRONCLAD seed 11 最终 `LOSS`，`result=2`、`terminal=true`、152 个策略决策、156 次请求。
- 成本：wall `1255.978s`（约 20.93 分钟）、LLM 累计 `1253.387s`、总 token `227783`（prompt 70167 / completion 157616 / reasoning 157008）；平均约 `8.26s/决策`。4 次非法回复均经修复请求恢复，fallback=0。
- 决策分布：kind 1=8、2=98、3=12、4=15、5=8、6=4、8=4、9=3；最后一步为战斗 `END_TURN`。
- 根因：本次命令未显式传 `--ascension 10`，而 `dsh-volcano-gateway.yaml` 没有 `eval.ascension`，`EvalConfig` 缺省值又是 0。结果文件已保留为 A0 诊断样本，不能当作 A10 基线。
- 修复：`configs/dsh-volcano-gateway.yaml` 增加 `eval.ascension: 10`；`src/spire_rsi/config.py` 的 `EvalConfig` 与缺省解析改为 10；`tests/test_config.py` 增加两条回归断言；全量测试 22 passed（EXIT=0）。
- 证据：`artifacts/llm-eval/ironclad-seed11-full.json`、`ironclad-seed11-full.jsonl`、`ironclad-seed11-full.log`、`artifacts/llm-eval/pytest-after-a0.log`。
- 下一步：已启动显式 `--ascension 10` 的后台任务 `pwsh-6c7ac302e07645bd`，输出改用 `ironclad-seed11-a10-full.{json,jsonl,log}`；等待定时检查和完成通知。

### 16:04 | EX-00 决策解释研究规划

- 已完成[详细方案](SpireAdvisor-Explanation-Research-Plan.md)和 [EX 任务拆分](TASKS.md#ex)。EX-01 至 EX-14 均为待办。本次只更新文档。
- 核对了 `8b6cc3d` 的 `SpireNetBaseline.run_episode`、`PublicFrameRenderer.render`、`run_llm_episode` 和 A–G 实验约束。区分默认关闭 UXGuard 的基线、经过护栏的推荐和客户端实际选择。独立记录教师派生材料，保持主实验数据隔离。
- 验证范围为 Markdown 相对链接、EX 任务编号、依赖和 `git diff --cached --check`。沿用原有环境与基线记录，未在本轮启动游戏或调用真实模型。
- 下一步先做 EX-01 的公开题面和受限答案，EX-04 与 M0-07 并行核对 Host 复现材料。

### 16:18 | A10 完整 LLM 单局完成
- 后台任务 `pwsh-6c7ac302e07645bd` 退出码 0；结果 JSON 确认 `ascension=10`、`terminal=true`、`completed=true`、`result_name=LOSS`。
- 结果：IRONCLAD seed 11 / A10，92 个策略决策、98 次请求；最终在战斗步骤 92 以 `END_TURN` 结束对局。
- 成本：wall `1303.053s`（约 21.72 分钟）、LLM 累计 `1300.736s`，平均 `13.273s/请求`、约 `14.14s/决策`。总 token `216959`（prompt 44397 / completion 172562 / reasoning 172197）。
- 可靠性：7 次非法回复、6 次修复请求、1 次 fallback；fallback 发生在步骤 82，前两次尝试均非法，首次 `finish_reason=length`，最终以 `END_TURN` 兜底。
- 决策分布：kind 1=7、2=51、3=7、4=9、5=5、6=6、7=2、8=4、9=1。
- 证据：`artifacts/llm-eval/ironclad-seed11-a10-full.json`、`ironclad-seed11-a10-full.jsonl`、`ironclad-seed11-a10-full.log`。
- 下一步：`M0-05` 完成；实现 `M0-06` 批量 reset/step/release 吞吐基准，并将该 A10 结果登记到后续 LLM 基线表。

### 16:18 | GitHub 合作者修改跟踪
- 远端 `origin/main` 出现合作者 `tipical1` 提交 `b735b51`（2026-12-26 16:05 +08:00，`docs: plan SpireAdvisor decision explanation experiments and EX work items`）；已审阅并 fast-forward 到本地 `main`，无冲突。
- 该提交新增 `docs/SpireAdvisor-Explanation-Research-Plan.md`、EX-00 至 EX-14 任务，并更新 `README.md`、`docs/TASKS.md`、`docs/PROGRESS.md`。本次未改动其研究计划，只把 EX 任务与原有 M0–M4 进度一起纳入跟踪。
- 新增 `scripts/sync_github.ps1`：执行 `git fetch origin --prune`，报告 `incoming_commits`；`-Merge` 仅在干净工作区且可 fast-forward 时合并，脏工作区/分叉/冲突会退出并给出状态，不覆盖或不强推。首次测试在脚本尚未提交时正确返回 `MERGE=skipped_dirty`（exit 2）；提交后复测：`worktree_clean=True`、`incoming_commits=0`、`MERGE=already_up_to_date`、`SYNC_EXIT=0`。
- 更新两条 DSH 定时任务：30 分钟检查与每日 23:30 汇总都先运行 GitHub 同步、审阅其他开发者提交，再把同步结果、实验进展和证据写入 `docs/PROGRESS.md`、更新 `docs/TASKS.md`，最后仅提交跟踪文档。
- 证据：`scripts/sync_github.ps1`、`git log --oneline`（`b735b51`）、更新后的 `schedule_list` 输出、`docs/TASKS.md` 维护规则。
- 下一步：每次定时检查先同步再记录；若远端历史分叉或文档冲突，登记阻塞并把远端/本地提交留给人工决定。

### 16:25 | 定时检查（GitHub 同步与 A10 收尾）
- GitHub：运行 `scripts/sync_github.ps1 -Merge`；直连 fetch 失败后经本地代理重试成功，`incoming_commits=0`、`MERGE=already_up_to_date`、`head=c697126`、`SYNC_EXIT=0`，没有新的合作者提交。
- 实验：A10 完整单局已在前一轮记录为 `LOSS`（92 决策、约 1303 秒）；后台 `job_list` 中没有仍在运行的 Spire RSI 实验任务，无需中断或重启。
- 证据：`scripts/sync_github.ps1 -Merge` 输出、`job_list` 输出、`artifacts/llm-eval/ironclad-seed11-a10-full.json`。
- 下一步：开始 `M0-06` 批量 reset/step/release 吞吐基准；保持 `M0-07` 版本与产物核验待办，并按定时任务继续同步 GitHub。

### 16:34 | EX-00 研究设计与 Dot 工单

- 基于合作者提交 `d2a0053` 更新 [研究方案](SpireAdvisor-Explanation-Research-Plan.md) 和 [任务表](TASKS.md#ex)，新增 [六份工单](ex/README.md)、共享接口、开发题及总指令。EX-S 提前检查两组回答。EX-04 分开核验离线推理和 Host，EX-07 先验帧，EX-11/12 单独验证续打。
- 核对公开观测、推理入口和 M0-05 记录。文档检查覆盖任务归属、相对链接、表格列数、共享文件边界及 `git diff --cached --check`。本次只改文档。所有实施项均待办，未运行实验。
- 下一步由 Dot 按工单第一批并行启动，先交 T4 的中文核对和 EX-S 的请求、回答对照。真实帧、模型与 Host 的验证结果分开记录。M0-06 与 M0-07 沿用原安排。
