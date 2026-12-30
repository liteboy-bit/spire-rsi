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

### 16:35 | M0-06 批量吞吐基线完成
- 状态：已完成。新增 `src/spire_rsi/envs/spire_host_batch.py`、`scripts/bench_batch_host.py` 和 `tests/test_spire_host_batch.py`，封装并行 SpireHost 子进程的 reset/step/release，支持批量动作、终局槽位跳过与显式释放。
- 验证：`$env:PYTHONPATH='src'; python -m pytest -q tests/test_spire_host_batch.py tests/test_native_env.py`，4 passed。正式基准 `artifacts/throughput/a10-firstlegal-b4-s16.json`：seeds 11–26、batch 4、A10、`reset_flags=134216475`，16/16 局终局，140 决策，wall 24.085 秒，5.813 decisions/秒，2391.56 games/小时；峰值总 RSS 1110.582 MB（子进程 1056.973 MB、8 个子进程、4 个 slot）。
- 口径：`first_legal` 策略、无 LLM 调用，平均 8.75 决策/局，数值主要反映短局 transport/启动开销，不能当成完整对局吞吐。A10 完整 LLM 单局为 98 次请求 / 92 决策（M0-05）。
- 证据：`artifacts/throughput/a10-firstlegal-b4-s16.json`、`tests/test_spire_host_batch.py`。
- 下一步：完成 M0-07 版本与产物核验固化。

### 16:35 | M0-07 版本与产物核验固化
- 状态：已完成。新增 `scripts/verify_versions.py`，固定检查 SpireHost dist（9 个核心文件及两个 vocab 文件）、STS2 游戏文件、SpireAdvisor `infer.py`、runtime vocab/catalog 与六个 v2.2 checkpoint，共 23 项；新增 `docs/VERSION-MANIFEST.md` 记录版本元数据、全部 SHA-256、复现命令与边界。
- 验证：`$env:PYTHONPATH='src'; python scripts\verify_versions.py` 输出 23 项全部 `ok`、`all_ok=True`、退出码 0；脚本的 JSON 模式同时输出 Python/.NET 版本、游戏 commit、Host label/stamp/driver API 和固定 flags。
- 证据：`scripts/verify_versions.py`、`docs/VERSION-MANIFEST.md`。
- 下一步：M0 已完成，自动进入 M1-01 数据划分；同时把 GitHub issue 自动刷新和自动推进规则写入两条定时任务。

### 16:37 | M1-01 数据划分与 test 封存
- 状态：已完成。新增 `configs/data-splits.yaml`（版本 `M1-01-v1`）和 `src/spire_rsi/splits.py`；固定 IRONCLAD、Standard、A10 的首批范围：`meta-train` 1000–1099（100 个）、`meta-val` 2000–2029（30 个）、`test` 3000–3029（30 个，sealed）。
- 保护：M0 使用的诊断种子 11–26 单独登记且不落入任何划分；加载器校验区间不重叠、三个划分齐全、test 必须 `rsi_access=forbidden`；默认 `access="rsi"` 读取 test 抛 `SealedSplitError`，只有显式 `access="final"` 可用于最终报告。
- 验证：`$env:PYTHONPATH='src'; python -m pytest -q tests/test_data_splits.py`，4 passed，覆盖范围/数量、封存拒绝与最终解锁、重叠拒绝、未知划分拒绝。
- 证据：`configs/data-splits.yaml`、`src/spire_rsi/splits.py`、`tests/test_data_splits.py`、`docs/DATA-SPLITS.md`。
- 下一步：M1-02 JSON 动作与日志 schema 固化。

### 16:39 | M1-02 JSON 动作与日志 schema
- 状态：已完成。新增 `src/spire_rsi/protocol.py`：`spire-action-v1` 严格 JSON 动作（仅 `schema_version`、`action_index` 两字段）、decision JSONL schema、episode 摘要 schema；`llm-eval` 默认输出 JSON 动作，新增 `--action-format legacy-text` 保留 M0 复现路径。
- 校验：拒绝额外字段、错误版本、markdown 围栏、非整数/布尔索引、负数与越界；无效回复仍按一次修复 + 回退 `END_TURN` 计入 `invalid_replies`/`repair_requests`/`fallbacks`。写入日志前校验字段；摘要新增 `schema_version`、`action_protocol`、`policy.action_schema_version`。
- 验证：`$env:PYTHONPATH='src'; python -m pytest -q`，43 passed。
- 证据：`src/spire_rsi/protocol.py`、`src/spire_rsi/llm/spire_episode.py`、`src/spire_rsi/cli.py`、`tests/test_protocol.py`、`docs/LLM-PROTOCOL.md`。
- 下一步：M1-03 零样本基线 B（meta-val 批量、胜率/invalid/token/延迟/置信区间）。

### 16:41 | M1-03 零样本基线 B 启动
- 状态：进行中。新增 `src/spire_rsi/eval_stats.py` 和 `scripts/eval_llm_val.py`：固定 `meta-val` 2000–2029 的 30 种子，按非封存划分访问；每局原子写入摘要、可跳过已成功局并重跑错误/缺失局，结束时生成含 Wilson 95% CI、invalid/fallback rate、token 与延迟的 `aggregate.json`。
- 校验：`$env:PYTHONPATH='src'; python -m pytest -q`，当前 45 passed（新增 `tests/test_eval_stats.py` 2 项）；`--split test` 被 `SealedSplitError` 拒绝。
- 5 决策 smoke：seed 2000、5 requests/decisions、8,274 tokens（reasoning 6,182）、平均 LLM 10.35s、invalid 0、fallback 0、exit 0；合并 53.63s，结果 `INCOMPLETE` 为截断预期。证据：`artifacts/llm-eval/m1-03-smoke/`、`m1-03-smoke.log`。
- 正式批次：2026-12-26 16:41 +08:00 启动完整 30 种子、4 worker；job `pwsh-d167d823ab55442d`，日志 `artifacts/llm-eval/m1-03-meta-val-json.log`，产物 `artifacts/llm-eval/m1-03-meta-val-json/`。
- 下一步：批次完成后提取 `aggregate.json` 指标并记录；随后自动开始 M1-04 bounded notes 基线 C。

### 16:34 | EX-00 研究设计与 Dot 工单

- 基于合作者提交 `d2a0053` 更新 [研究方案](SpireAdvisor-Explanation-Research-Plan.md) 和 [任务表](TASKS.md#ex)，新增 [六份工单](ex/README.md)、共享接口、开发题及总指令。EX-S 提前检查两组回答。EX-04 分开核验离线推理和 Host，EX-07 先验帧，EX-11/12 单独验证续打。
- 核对公开观测、推理入口和 M0-05 记录。文档检查覆盖任务归属、相对链接、表格列数、共享文件边界及 `git diff --cached --check`。本次只改文档。所有实施项均待办，未运行实验。
- 下一步由 Dot 按工单第一批并行启动，先交 T4 的中文核对和 EX-S 的请求、回答对照。真实帧、模型与 Host 的验证结果分开记录。M0-06 与 M0-07 沿用原安排。

### 16:44 | 修复 JSON 修复提示并重启 M1-03
- 现象：首轮 `meta-val` 批次（job `pwsh-d167d823ab55442d`）在模型首次输出非法 JSON 后报 `KeyError: '"schema_version"'`，导致 seed 2000/2001/2004 直接以 `INCOMPLETE` 结束；合法 JSON 对局仍在继续，因此立即停止该批次。
- 根因：`JSON_REPAIR_PROMPT` 在 f-string 中只写了一层花括号，随后 `repair_prompt.format(last=...)` 把 JSON 示例中的 `"schema_version"` 当成格式字段。修复为 `.format` 后保留字面 JSON，并新增 `test_repair_prompts_format_without_breaking_json_example` 回归测试。
- 验证：`$env:PYTHONPATH='src'; python -m pytest -q`，46 passed；`JSON_REPAIR_PROMPT.format(last=7)` 输出合法示例和 `0 through 7`。
- 重启：16:44 启动 job `pwsh-93198f08f13b4576`（4 worker，复用 `artifacts/llm-eval/m1-03-meta-val-json/`；成功的种子会跳过，错误/缺失种子重跑）；运行器会重建 `aggregate.json`。
- 下一步：等待 30 局完成并记录汇总指标；随后自动开始 M1-04。

### 2026-12-26 16:52 +08:00 | EX 批次 A：公开题、全候选审计与盲测隔离

- 仓库开工基线 d7696f9；fetch 后远端新增 6feb946、8d7100d、7441a0b、d11de87（zouwei，M0/M1 与 JSON 修复等）。只保存主代理 CLI 改动，安全 fast-forward 到 d11de87，再恢复 EX 注册。合作者主实验协议、提示词、新 split/统计文件与进度原样保留；未读取封存测试种子。
- W1（EX-01）19 项；W2（EX-02/06/14 流程）43 项；W5（EX-03）18 项；主代理跨模块 3 项，共 83 项离线通过、0 失败。初次 Ruff 有 W2 三行长度问题，已修复，全目标 Ruff 0.17.8 clean；远端快进后 A + 最新主线 129 passed / 0 failed（主线 46）。Python 3.12.7，pytest 7.4.4；本机未装 uv，按现有 Python + Git 忽略的 Ruff 工具执行。无真实模型或 Host 启动、0 付费。
- T4 是人工开发题：首选跳过，A 比 B 高 1.5，但两张均输给跳过；人工预测 A 的 regret 1.2，margin 1.2。换序、C 仍首选、目标/禁选/强制/近并列、81 个动作、遮蔽真实语义键与锁前拒绝一并验收。未把结果当胜率或真实教师实测。
- 复现：`$env:PYTHONPATH='src;artifacts/explain/_devtools'; python -m spire_rsi.explain audit`、`python -m spire_rsi.cli explain audit`；`python -m pytest -q -o addopts= -p no:cacheprovider tests/explain/w1/test_public.py tests/explain/w2/test_blind_eval.py tests/explain/w5/test_audit.py tests/explain/integration`。入口仅在 explain 时加载；主线 CLI JSON 默认与 legacy-text 保持，完整回归通过。
- 完整人工 T4 中文、公开题、独立受限标签映射、封存预测、评分 JSON、全部实际命令与测试输出：`artifacts/explain/20261226-batch-a/`（Git 忽略）。A 离线流程 pass；实际独立预测、教师/实局、EX-S 生成质量未验。继续批次 B 与 C/D/E，不等待缺失真实材料。

### 16:55 | 定时检查：M1-03 批次运行中
- GitHub：`scripts/sync_github.ps1 -Merge` 输出 `worktree_clean=True`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=d11de87`；直连 fetch 失败后本地代理重试成功。
- 批次：job `pwsh-93198f08f13b4576` 仍在运行，4 个 worker 分别推进 seed 2000–2003；日志显示它们已到 60–70 决策，修复后未再出现 `KeyError` 或 `done ... error`。尚未产生新的完整局摘要，`aggregate.json` 仍待批次结束生成。
- 说明：目录中的 seed 2000/2001/2004 摘要仍是 16:42 首轮失败留存，当前正在重跑；重跑成功后会覆盖。没有重复启动批次。
- 证据：`artifacts/llm-eval/m1-03-meta-val-json.log`（16:55 末尾）、`job_list` 中 `pwsh-93198f08f13b4576` 为 running。
- 下一步：继续等待并按时检查；批次完成后读取 `aggregate.json`，更新 M1-03 状态后自动进入 M1-04。

### 2026-12-26 16:56 +08:00 | EX 批次 B：早期两问对照与条件知识

- W6 EX-S 的实际离线替身为三个开发题 × EX0/EX2-manual × 两问 = 12/12；统一入口 `python -m spire_rsi.cli explain smoke --output-dir artifacts/explain/20261226-batch-b-registered` 已执行。全部六组确定性门 pass，语义核实 unknown；12 模拟请求、模拟 1560 token、真实请求 0、费用 0 元，价格未测。T1 部分截图字段及原排序由 CASES 描述，T2 历史合成帧真实权重首选，T3 人工锚点；非三个独立真实局面。
- 第一轮 `artifacts/explain/w6-exs-fixture-20261226/` 保存完整输入、答复和失败；发现 T1 EX2 两答误提不可选跳过，新 L1 拒绝。修订独立目录 `artifacts/explain/w6-exs-fixture-r2-20261226/` 复跑 12/12，逐题分析见 `reports/audit.md`。T1 条件 3 费连打漏 22 基础伤害/剩 0 费与痛击反例，T2/T3 具体同屏费用和干预分差缺失，追问主正文高度模板化。两组差异不证明真实模型更好。
- W5 条件知识通过 24 项（上限、整条剔除、同源排除、版本与反例），EX0 不加载知识；EX2 每次最多四条、800 输入 token（实际以 UTF-8 代理上界核对，非 provider token）。W6 14 项、主代理入口 1 项，总 B 39 passed / 0 failed，Ruff clean；独立暂存树导出全量回归 168 passed / 0 failed。模型请求不自动联网；固定替身被明确标记。
- 原文：`artifacts/explain/20261226-batch-b-registered/reports/transcript.md`，`reports/answers.jsonl`，`restricted/requests.jsonl`；另有 `metrics/l1.json`、`metrics/summary.json` 和本批实际测试日志。首次错例与修订原文均不入 Git。真实 EX-S 需经授权冻结模型服务/预算及带真实首选的公开题；继续其余可离线工作。

### 2026-12-26 16:58 +08:00 | EX 批次 E：内存 Host 状态机与第一幕窗口

- W1 EX-11/12 的 20 项独占测试、主代理命令联调 1 项，共 21 passed、Ruff clean。前缀 reference 一次推理/fast 零次，校验动作行重排、语义键/目标、摘要、历史还原、最后动作、分支资源释放；缺历史不得宣称护栏等价。
- 实际运行 1 个独立人工内存起点、2 条分支。左 [A,B] 到 act1_complete，右 [B] 提前死亡；第一幕配对分母 1，差值 −1 仅是人工状态机结果，非真实游戏效果或胜率。另测固定同一首步改路线及止损、无精英、缺采样、跨幕回血、重复起点、截断非失败和升级屏。真实 Host 启动/起点=0。
- 复现：`python -m pytest -q -o addopts= -p no:cacheprovider tests/explain/w1/test_replay_branches.py tests/explain/integration/test_rollout_entry.py`；`python -m spire_rsi.cli explain rollout --pairs artifacts/explain/20261226-batch-e/restricted/pairs.json` 仅汇总已有记录、不启动 Host。实际记录、汇总及验证日志在 `artifacts/explain/20261226-batch-e/`（Git 忽略）。
- EX-11/12 离线流程 pass，真实准入 blocked：缺同版 v0.114.0 Host/前缀/独立起点及采集授权；不得用 v0.115 客户端替代。0 真实请求、费用0，不对原策略改选或发布。

### 2026-12-26 17:04 +08:00 | EX 批次 C/D 联合验收：证据与权重链路

- C/D 相互依赖跨模块测试（W3 的规范化回包同时进入 W2 与 W5），故一次提交，避免中间提交存在不可运行的测试。W2 65/65、W3 45/45、W4 54/54、W5 累计 85/85（含后批 export）、W6 累计 33/33；主代理新增 3 个入口联调。整工作树全量 375 passed / 0 failed，EX 全量 Ruff clean；C/D 独立暂存树回归 358 passed / 0 failed。第一次跨 C/D 230 pass / 1 fail：client-only 误设可比较正例，按 W3 同帧原始回复契约改为 advisor 正例并新增 client-only 负例，未降低门槛。
- EX-04 I 本机真实 v0.115.0 / Advisor 1.9.0 铁甲 EMA 97070、CPU float32 载入 3.063s；未生成真实帧。H 缺同版 v0.114.0 Host、程序集和补丁/实际难度。EX-05 读取历史公开转录 4 份，2 question_only 接纳、2 预览/未确认拒收，匹配可重推帧 0。报告 `artifacts/explain/w3-source-audit/reports/source-preflight.json`；复现入口 `python tests/explain/w3/run_preflight.py --install <游戏根> --models <模型目录> --python <专用Python> --hud-dir ../tests/fixtures/baseline --out <新报告目录>`。
- EX-07 独立人工组 1，3 合格操作、10 故障排除、35 fake forward；T4 验原样/逆操作最大误差 0，A 分数 −1.2→−0.2 对跳过 Δg +1、m 1.2→0.2、不翻转。W4 完整报告 `artifacts/explain/w4-fixture-20261226/`。同机另复跑既有公开合成输入：真实锁定铁甲权重 16 合成帧（非玩家实局），6.075s 进程墙钟、诊断 298.22ms，移除添柴黑暗之拥→跳过，Δg −10.5767；原版展示首选不变，外部关键文件 SHA/mtime 6/6 无变，0 外部模型请求。原文 `historical-native/stdout.json`，命令 `..\.venv\Scripts\python.exe -B ..\tools\replay_v6_explanations.py --native-only`。新同版真实帧/清洗对拍/独立重复误差带及 T3 组合未获得，不签真实干预。
- W2/W3/W5：评分统一接受 score_type/score_kind 的明确同尺度原始 logits；类型冲突、显示/概率、异尺度、护栏改写、缺分均不算 margin 或 Regret，保留能核对的排序。校准按独立组、指纹、组重叠拒收；主臂封存种子未打开。研究端真实同屏评分样本 0。
- EX-09：12 个合成请求封装（3 来源模板、0 真实独立组）× 三臂 × 两问 = 72/72 替身，模拟 9360 tokens；另外 T1 三连问/寻龙尺第一抓/换屏/A–D 地图共 9/9 替身（不计 72）。初版扩展 5 个结构不一致，保留失败，r2 修正；A/B/C 固定快评仍错误说缺图，不能当地图理解通过。12 金标题合成裁判 × 交换两次 = 24 请求；合成判据正确 12/12，严重漏判0；偏左负例 0/12、漏24；48 条人工时间只验门控，真实显示/非劣与质量 blocked。完整原文和账本 `artifacts/explain/w6-ex09-72-fixture-r2-20261226/`、`w6-followups-fixture-r2-20261226/`；逐题负例与初版保留在各自原目录。
- EX-10：最多两个合成单项候选，冻结 `ex-candidate-2b56736eba46750e3175`；人工夹具不是人工终审。合成独立评分/单项门控/复测计划全部保留，真实样本 0；第 2/5 轮仅计划，禁止消费端使用或发布。合成裁判、时序与候选原始 JSON / 审计 `artifacts/explain/w6-cf-fixture-20261226/reports/audit.md`。本轮 EX 实际模型请求 0、费用 0。
- 主代理 `python -m spire_rsi.cli explain --help`：支持 preflight/capture/frame-check（本地/不启动 Host）、predict/seal/score（公开题与映射分离、锁定先于揭示）、evidence、probe-report。实际使用 W4 夹具 JSON：无独立校准时 exit 2；显式人工校准时 exit 0，Δg=1.0，真实效果仍 blocked。完整输入/JSON/真实测试命令输出 `artifacts/explain/20261226-batch-cd/`。继续包准入/最终回归，不修改原版默认动作。

### 2026-12-26 17:08 +08:00 | EX 批次 F：候选研究包、独立门控与最终离线验收

- W6 的实际合成冻结候选 `ex-candidate-2b56736eba46750e3175` 送入 W2 登记门控（空独立题集占位，真实独立组 0，不是真实预登记），判 `insufficient_evidence`、release_authorized=false。W5 对同一单项人工候选包装，研究完整性 pass、消费端 blocked、approved=false，动作 `disable_knowledge_keep_original`，SpireAdvisor 仍唯一决策来源；没有真实终审、时延、影子对拍或回退实测。
- W5 导出 17 项加主代理 1 项，18/18、Ruff clean。统一入口 `python -m spire_rsi.cli explain export --package artifacts/explain/20261226-batch-f/restricted/research-package.json` 按预期 exit 2（禁止使用）。独立门控、候选包、完整理由和命令结果见 `artifacts/explain/20261226-batch-f/`。注册入口另复跑 72/72、9/9 替身；是 C/D 同源重复、非新增独立样本，模拟 9360/1170 token，真实请求 0，实际费用 0。
- 全工作树最终基准 `python -m pytest -q -o addopts= -p no:cacheprovider` 376 passed / 0 failed（主线 46；EX 330）；`python -m ruff check --no-cache src/spire_rsi/explain tests/explain` all checks passed。旧 CLI 与 JSON 动作协议保留、EX 只惰性独立加载，未改变原 SpireAdvisor、B/C/D/E 主臂、外部 LLMAdvisor、计划任务、连接凭据或客户端。未推送。完整交接见 [执行报告](ex/EXECUTION-REPORT-2026-12-26.md)。
- 下一步：研究流程已就绪；真正 EX-S 需要三至五个带可核对首选的公开局面及获准固定模型请求预算，随后可重推合规帧包/同版 CPU 校准、H 真实对拍、独立留出集、人评和消费端影子。当前不可宣称解释改进、真实胜率、低延迟或发布。

### 2026-12-26 17:15 +08:00 | 全仓 CI 兼容修复

- GitHub Actions #15（d7696f9）及 #19（8644d80）在 `uv run ruff check .` 分别报 27、37 项，pytest 尚未执行。
- 经授权修复全仓样式/导入问题，保留供应商运行时原导入顺序，明确标注直接脚本 sys.path 初始化后导入；提示词字符串 AST 与原版完全一致。11 个 Python 文件除导入调整与一个未使用变量改名外，非导入 AST 全部相同。未改决策策略或运行配置。
- 本机 Python 3.12.7，Ruff 0.17.8（同 uv.lock）：`python -m ruff check --no-cache .` 全仓通过；`python -m pytest -q -o addopts= -p no:cacheprovider` 376 passed / 0 failed。远端 CI 结果待推送后核实。

### 2026-12-26 17:20 +08:00 | 增加现成 Agent harness 产品对照（P 组）
- 根据讨论，研究计划新增 P 组外部效度对照：DSH、Codex、MiniMax 的现成 Agent harness 作为独立产品臂，不与 A–G 主表混算。
- 方法约束：固定产品版本、模型、系统提示、工具 schema 和超时配置；只通过受限适配器暴露 SpireHost 的公开状态、合法动作和 `step`，不提供 shell、文件读取、网络、评测种子编号、分片标签、SpireNet 概率或 value；产品默认模型与同模型子臂分开标记。
- 任务：[TASKS.md](TASKS.md) 新增 M1-06（适配器与可行性）和 M1-07（`meta-val` 配对种子的 P 组对照），状态均为待办；外部依赖包括产品安装、API 可用性和可配置模型，不可用产品记录阻塞原因。
- 计划：[研究计划](LLM-RSI-Research-Plan.md) 增加 P 组分组和 6.3 节协议；P 组结果与 A（SpireNet）、B–E（自写 harness）分表报告，不作为 RSI 候选的训练/验证材料。
- 合并：远端新增 7 个合作者提交（EX A–F 与 Ruff 修复），手工作 `git merge origin/main` 合并，保留双方 PROGRESS/TASKS 条目，未 rebase/强推。
- 影响：当前 M1-03 批次继续运行，未启动新的长任务；P 组排在现有 M1 主线之后，保持一次一个长任务。

### 2026-12-26 17:25 +08:00 | 定时检查：M1-03 批次继续运行
- GitHub 同步：`scripts/sync_github.ps1 -Merge` 返回 `FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=2645b10`；工作树干净。
- 批次：job `pwsh-93198f08f13b4576` 仍为 running。已读取 `artifacts/llm-eval/m1-03-meta-val-json.log` 末尾与 `seed-*.json` 摘要。
- 有效完整局：seed 2000 LOSS（104 决策、110 请求、221,853 tokens、invalid 6、fallback 0）；seed 2002 LOSS（123 决策、128 请求、243,358 tokens、invalid 5、fallback 0）；seed 2003 LOSS（178 决策、186 请求、358,186 tokens、invalid 8、fallback 0）；seed 2005 LOSS（65 决策、66 请求、128,413 tokens、invalid 1、fallback 0）。合计 4 局、470 决策、490 请求、951,810 tokens、invalid 20、fallback 0，当前有效局胜率 0/4。
- 进行中与旧摘要：seed 2001、2004 正在重跑；目录中它们的摘要仍是 16:42 首轮失败的 `KeyError` 旧结果，不能计入有效局，重跑成功后会覆盖。seed 2006、2007 已开始。`aggregate.json` 尚未生成。
- 动作：未启动新的长任务，避免与当前批次并行；M1-03 保持进行中。
- 下一步：等待 30 个种子完成（或至少等待当前批次结束），再读取 `aggregate.json` 写入正式胜率、Wilson CI、invalid rate、token、延迟和失败种子；完成后进入 M1-04。

### 2026-12-26 17:42 +08:00 | EX 第二轮：历史局面、真实请求预检与 T2 反事实对照

- 用户要求在 main 继续 EX，先完成所有无付费依赖事项。复核基线 79e9676，开工快进 a7c73e6（合作者新增 3e6c74b/2645b10/a7c73e6，仅主实验研究计划与进度）；保留其工作。真实日志与本机定位留在 Git 忽略区，不外传。
- W1/W3：24 个日志404条，外层均 decision/v2，其中 state/v2 114 条、v3 290 条。实际六题选入 1 v2+5 v3（同版不可确认，不降标）；真实公开局面与原版首选6/6，题面/受限标签分离，C/D 附魔数量保留。第二轮正常 CLI 重导与正式输入4个分区内容逐字义一致；已核验 21/21 规范实体/费用/语义键不依赖中文。可重推新帧0、同尺度原始 logits0、地图边/护栏历史未知。
- W2：6 屏、15 对检查→4个开发候选组；A与关联保守合组、B与备选同局。真实独立评测组0。对16条预发送消息独立核验176/176，最终绑定端点前后请求体相同；主代理另审20条（16+关联4）。W5 EX0 每题0条、EX2每题1条，四组条件知识均有命中（含条件图鉴、不声称历史同版）。原始逐题清单/知识及核验：`artifacts/explain/r2-round2-final/reports/real-history-and-wire-review.md`。
- W4：锁定真实 CPU 铁甲权重，旧历史合成底图 1 个、历史16帧批 + 14个单帧=30帧评估（两个进程复现不算独立局）。黑暗之拥基线相对跳过 +5.6423。原删添柴 Δg −10.5767；等张换非消耗连环拳 −10.3495；删无关双重打击 −0.1752；等张换燃烧契约 −4.9821。对固定最强非跳过竞争项铁斩波分别 −9.1408/−9.4369/−0.2239/−3.7916，后两项仍首选黑暗之拥。重复与逆操作误差0，原版推荐不变。160标量由 W2 独立复算一致；局面合成/卡牌效应混杂/无独立方向校准，不能据此推出一般因果或胜率。完整 `artifacts/explain/r2-w4-t2-final-20261226/`。
- W6：`deepseek-v4.1-flash` / xhigh / 8192 最大输出 / 0 temperature / 180s，正常每轮1次上限另1重试，真实网关端点/计划摘要/调用批准三方绑定。主组16逻辑轮、最大32次（裁判0）；关联4轮、最大8次单独记。静态序列化消息主组156822 UTF-8字节；含次问动态真实答复的保守规划包络最大输入1370412、输出262144，总1632556，非实际token或认证硬上界；无重试16轮输入685206、最大输出131072。价格/币种未知，不估货币额度，实际费0。唯一动态槽未编造；完整请求 `artifacts/explain/r2-preflight-final-v2/reports/wire-requests.md`，关联 `r2-preflight-A-follow-v2/`。未发任何真实模型请求，未增加合成研究回答；仅本地 MockTransport 单元测试验证传输、计量、额度、错版本/截断/缺usage拒绝。
- 最终测试：W1 53、W2 85、W3 78、W4 67、W5 95、W6 65、集成10、主线46合计499 passed/0 failed（原376保留 +123）；全仓 Ruff 0.17.8 clean；独立暂存树全量回归499 passed/0 failed。真实答复0，真实Host0，原版与主臂、外部项目、配置和定时任务未改。仍需实际授权网关价格/输入计量/预算，随后真实 EX-S 分别采集原文；用户另行授权前不付费、不发布。

### 2026-12-26 17:47 +08:00 | 所有对局记录爬到第几层
- 实现：新增 `src/spire_rsi/floor_progress.py`，跟踪公开 `G.TOTAL_FLOOR` 的最大值与最终值；`run_llm_episode` 和 `SpireNetBaseline.run_episode` 的摘要写入 `furthest_floor`/`final_floor`，逐决策日志写入执行前 `act`/`act_floor`/`total_floor`。`G.TOTAL_FLOOR` 是整局累计进入的地图点数（重置时 1），因此“爬到第几层”取 `furthest_floor`。
- 统计：`eval_stats.aggregate_summaries` 增加 `mean_furthest_floor`、`max_furthest_floor`、`furthest_floor_by_seed`；协议校验必填、类型及 `furthest_floor >= final_floor`。旧批次缺字段时可由 `scripts/annotate_floors.py` 确定性重放回填，不增加 LLM 调用。
- 验证：`python -m pytest --disable-warnings` → `377 passed`，退出码 0；假 LLM 客户端 3 决策 smoke 得到 `furthest_floor=2` 且首条决策 `act=1/act_floor=1/total_floor=1`，日志校验通过；SpireNetBaseline 2 决策 smoke 得到 `furthest_floor=2`。`scripts/smoke_spirehost.py` 与 `scripts/smoke_policy_spirehost.py` 的输出摘要也补充 `furthest_floor`/`final_floor`。证据：`src/spire_rsi/floor_progress.py`、`scripts/annotate_floors.py`、`tests/test_floor_progress.py`、`tests/test_protocol.py`、`tests/test_eval_stats.py`、`docs/LLM-PROTOCOL.md`。
- 进行中：M1-03 批次 `pwsh-93198f08f13b4576` 仍用旧代码运行；待其结束后回填各已完成局的楼层并重建 `aggregate.json`，再记录正式胜率/CI 与楼层统计。
- 下一步：等待当前批次结束后运行 `annotate_floors.py` 和 `eval_llm_val.py` 重建汇总，随后自动进入 M1-04。

### 2026-12-26 18:20 +08:00 | M1-05 成本估算实现
- 实现：`src/spire_rsi/cost_estimate.py` 计算每轮与总 token、金额和墙钟；`scripts/estimate_rsi_cost.py` 从实测 `aggregate.json` 读取单局均值，并可选读取 `notes.json` 历史反思 usage。
- 口径：候选数包含被拒绝/失败候选；`completion_tokens` 已含 reasoning，不重复加；错误局用 `--episode-overhead-factor` 或实际失败成本补充；未测 proposal/reflection 会显式标记，金额在缺单价时为 `null`。
- 文档：`docs/COST-ESTIMATION.md` 记录公式、默认参数、early stopping 双列报告要求与验收命令。
- 验证：`python -m pytest --disable-warnings` → `511 passed`，退出码 0；目标 Ruff 通过。
- 待办：M1-03 完成后用其 `aggregate.json` 运行一次正式估算，把数字写入本文件与 `docs/TASKS.md`。

### 2026-12-26 17:52 +08:00 | M1-04 bounded notes 实现
- 实现：新增 `src/spire_rsi/llm/notes.py`，包含 `NotesState`、笔记 SHA-256、系统提示拼接、摘要构造、反思追加、超 `max_chars` 压缩和确定性回退；`reflect_notes` 只允许追加简短经验并在超预算时压缩，不增加工具、技能或控制流。
- 接入：`run_llm_episode` 新增可选 `notes` 参数，仅将笔记块追加到系统提示；摘要记录 `policy.kind=llm_bounded_notes`（有笔记时）以及 `notes.chars`/`notes.sha256`。原有零样本基线在 `notes=None` 时行为不变。
- 运行器：新增 `scripts/eval_llm_notes.py`，支持 `train`（顺序，默认 `meta-train` 前 10 局）、`eval`（默认 `meta-val` 30 局、4 workers）和 `all`；训练后笔记冻结用于评测；评测按笔记哈希跳过已完成局，汇总写出笔记字符数、更新次数、训练种子和反射成本。
- 验证：目标 Ruff 通过；全量 `python -m pytest --disable-warnings` → `506 passed`，退出码 0；`eval_llm_notes.py --help` 正常。证据：`src/spire_rsi/llm/notes.py`、`scripts/eval_llm_notes.py`、`src/spire_rsi/llm/spire_episode.py`、`tests/test_llm_notes.py`。
- 恢复性：反思调用失败或返回空文时不把种子标记为已反思；训练运行器保留已完成对局摘要，下次只重试反思调用，训练未完成时跳过评测，避免用半成品笔记生成正式结果。
- 进行中：M1-03 批次 `pwsh-93198f08f13b4576` 继续运行（当前已完成 10 局，均为 LOSS，另有 4 局进行中）；待其结束后回填楼层、重建汇总并记录 M1-03 正式结果，随后启动 M1-04 正式训练/评测。

### 2026-12-26 18:18 +08:00 | M1-06 DSH 受限 MCP 适配器实现
- 实现：新增 `src/spire_rsi/p_group/mcp_server.py`（无第三方依赖的 stdio JSON-RPC MCP 服务，只暴露 `observe`/`step`，资源与提示为空）；`src/spire_rsi/p_group/spire_session.py` 使用 SpireHost 公共帧，逐步写 `decisions.jsonl`、`tool_calls.jsonl` 和原子 `summary.json`，记录 `furthest_floor`/`final_floor`、工具调用与非法动作；会话延迟到首次工具调用才启动，避免 DSH MCP probe 重复开局。
- 入口：`scripts/p_group_mcp_server.py` 接收种子/角色/难度/输出目录；`configs/dsh-spire-p.patch.yml` 关闭 shell、文件、网络、子代理、计划与技能等工具，只保留 `mcp-spire`；`scripts/run_p_group_dsh.ps1` 提供可复现启动命令；`scripts/with_dsh_gateway.ps1` 现在同时导出 `SPIRE_LLM_API_KEY` 和 `VOLC_GATEWAY_API_KEY`。
- 验证：`python -m ruff check src\spire_rsi\p_group scripts\p_group_mcp_server.py tests\test_p_group_mcp.py` 通过；`python -m pytest tests\test_p_group_mcp.py --disable-warnings` → 5 passed；全量 `python -m pytest --disable-warnings` → 516 passed，退出码 0；`dsh --profile headless --patch configs/dsh-spire-p.patch.yml --dump-config` 退出码 0；包装脚本测试确认 `VOLC_GATEWAY_API_KEY` 已在子进程环境中设置。
- 可用性：本机仅发现 DSH CLI；`codex`、`minimax`、`codex-cli` 未安装，待烟测后单列为阻塞产品。
- 待办：M1-03 批次结束后运行一局 DSH IRONCLAD/Standard/A10，检查 DSH 事件日志与 MCP 产物，确认没有禁用工具调用或隐藏字段访问；烟测通过后进入 M1-07。
- 证据（进行中）：`src/spire_rsi/p_group/`、`scripts/p_group_mcp_server.py`、`scripts/run_p_group_dsh.ps1`、`configs/dsh-spire-p.patch.yml`、`tests/test_p_group_mcp.py`。

### 2026-12-26 18:16 +08:00 | M1-06 DSH 事件核算与 P 组汇总
- 实现：新增 `src/spire_rsi/p_group/dsh_events.py`，解析 DSH `--json` NDJSON，累计 `step_end.usage` 的输入/输出/总 token、DSH 工具调用与错误、非法 JSON 行和 `final.reason.kind`；`src/spire_rsi/p_group/aggregate.py` 汇总 P 组逐种子胜率/Wilson CI、楼层、非法动作、MCP 与 DSH 工具调用/未授权工具、token、墙钟和产品版本，并可选与基线做配对比较；`estimated_cost` 在缺少单价时保持 `null`。
- 入口：新增 `scripts/summarize_p_group.py`（目录/种子过滤、可选 `--baseline-dir`）和 `scripts/run_p_group_batch.py`（可恢复批量、失败重试、未完成目录归档）；`scripts/run_p_group_dsh.ps1` 将 stdout 事件、stderr 和进程元数据分文件落盘，并固定 UTF-8 输出以便事件解析。
- 配置：DSH 受限 MCP 工具调用超时由 120s 调整为 300s；`dsh --profile headless --patch configs/dsh-spire-p.patch.yml --dump-config` 退出码 0。
- 验证：`python -m ruff check src\spire_rsi\p_group scripts\p_group_mcp_server.py scripts\summarize_p_group.py scripts\run_p_group_batch.py tests\test_p_group_mcp.py tests\test_p_group_aggregate.py tests\test_dsh_events.py` 通过；`python -m pytest --disable-warnings` → 521 passed，退出码 0。
- 进行中：M1-03 批次 `pwsh-93198f08f13b4576` 仍运行（已完成 14 局、均无错误，当前完成结果均为 LOSS）；待其结束后继续，避免并行启动第二局长任务。
- 下一步：M1-03 完成后回填楼层并重建汇总，再启动 DSH 单局烟测；烟测通过后用批量入口运行 M1-07 的 30 个配对种子。
- 文档：新增 `docs/P-GROUP-COMPARISON.md`，固定受限接口、烟测验收、30 种子命令、指标与成本口径。

### 2026-12-26 18:23 +08:00 | 运行器与反思预算加固（M1-04/M1-06）
- P 组批量：`scripts/run_p_group_batch.py` 改用本机存在的 `powershell` 作为默认子进程，并新增 `--runner` 覆盖；用假 runner 跑通 2 个种子，输出 `seed 1: complete`、`seed 2: complete`、`batch complete: 2/2 failed=0`，退出码 0，`batch.json` 记录 `n_complete=2`。
- MCP 证据：`LazySpireSession` 在 SpireHost 延迟启动前缓存 `record_tool_call`，首次 `_ensure()` 时补写；测试确认早期未知工具调用 `("bad", {}, False, "unknown")` 仍进入 `tool_calls.jsonl`。
- 反思预算：`reflect_notes()` 默认 `max_tokens` 由 2048 提高到 8192，为配置中的 `xhigh` 推理留出空间，避免反思返回空文；测试断言追加与压缩调用都使用 8192。
- 恢复守卫：`eval_llm_val.py`、`eval_llm_notes.py` 仅在摘要 `result_name` 为 `WIN`/`LOSS` 且无错误时跳过；未终态摘要不再被当成已完成。
- 验证：`python -m pytest --disable-warnings` → 521 passed，退出码 0；目标 Ruff 通过；提交 `be1e069`、`ca532bc` 已推送 `origin/main`。
- 集成：合并协作者 `3d6f43b`（EX round 3）无冲突；合并后全量 `python -m pytest --disable-warnings` → 552 passed，退出码 0，Ruff 全仓通过；推送 `0c0164e` 到 `origin/main`。
- 进行中：M1-03 批次 `pwsh-93198f08f13b4576` 仍运行；已完成 16/30，16 局均无错误且均为 `LOSS`，2013、2017、2018、2019 四局进行中。该批次加载的是旧代码，结束后仍需回填楼层并重建 `aggregate.json`。
- 下一步：等待 M1-03 结束；之后依次执行楼层回填、汇总重建、M1-03 证据更新、M1-05 正式估算、M1-04 正式训练/评测，再跑 M1-06 DSH 单局烟测。

### 2026-12-26 18:39 +08:00 | EX 第三轮阶段一验收与阶段二前置拒收

- 先安全快进合作者远端至 2528d20（自 dee4ab0 新增15个提交，范围为其原有主实验/P 组/预算工具等）；未改其代码、配置或定时任务。独立系统基线521 passed、Ruff clean（499+22）。
- W1/W3：6屏真历史重导 `artifacts/explain/r3-history-import/`，116份机制或身份条目，旧36处 unresolved → 114/114已解析正文、2营火选项身份、坏模板0，中英复核同；Q04标 post_boss_reward，原记录HP不改，过幕具体回血不造数。21候选/合法集/原始首选不变。新增一页 [合作者帧包需求单](ex/COLLAB-FRAME-REQUEST.md)，首包同屏/清洗/重推后再10–20独立开发局，未联系或采集。
- W5：五组EX0无附加、EX2一条策略知识（最终520–636 UTF8字节），从可观测事实启发而非偷读原版排名；Q03纸蛙/欺凌易伤协同，Q04过幕与下一幕手牌质量，A三类收益曲线、B条件性恢复及升级节奏、A关联易伤防御窗口。版本仍条件参考，未将T2合成后验喂给历史D题。
- W6/根：显式返回快照 `deepseek-v4-1-flash-261214`；外层单JSON围栏兼容、局部截断/格式失败继续独立题，依赖追问缺首答则跳过；致命网络/认证/非计划模型/usage缺失全停。16KiB序列化历史槽；UNPRICED无需捏造价格，按实际计量、单次物化消息代理输入+输出cap发前预留，主/关联共享32/150000，实际未知usage全停；无凭据先拒绝，不发匿名请求。原主臂提示词/代码未动。
- W2独立核2026-12-26正式新版 `artifacts/explain/r3-preflight-primary/`、`r3-preflight-follow/`：20/20请求260/260逐项、10/10同题同问除知识外实际底稿完全一致、0坏模板/泄漏，Q04四轮过幕字段齐；预发送仍不是回答。16+4逻辑轮，最大请求合并限制32（非两个计划各32）；保守全部重试/填满历史/全输出粗包络主830972、关联182128，不是实际token也不作为UNPRICED整批拒收门槛。
- W4真实CPU锁权重×2合成基局，T2-F/G：HP15/40/75黑暗之拥−跳过5.5534/5.9598/6.4779（20HP基线5.6423）；贤者之石复合能量+敌力量 Δ−0.1278非纯能量；重锤/火焰屏障/双换共同分差Δ+0.0546/+0.0357/+0.0965，未翻转。T3等张两因子F（双重打击→涅奥之怒）、V（武装→战栗）；耸肩−巨像四格00/10/01/11=4.4089/4.5513/3.9177/3.9547，V使巨像越过跳过但未过耸肩，F单独未换位。交互−0.1053，不外推实局。每独立进程37次前向、两进程44个变体logits完全一致，逆操作/重复误差0；真实原始表及算术复核 `artifacts/explain/r3-w4-probes/`。
- 阶段一全量测试551 passed/0 failed（基线521 +30：W1 61、W2 85、W3 78、W4 75、W5 99、W6 75、集成10、主线68）；全仓Ruff0.17.8 clean；独立暂存树551项全量通过。用户明确授权阶段二实际指定网关/合计32次/150000token/UNPRICED。实际调用入口在建立客户端前 exit2，`gateway_credential_missing_before_send`：本机指定网关环境与凭据未具备。未调用任何外部模型、未生成新替身研究回答、零派发/零真实答复，未计量真实token/延迟，不报货币成本；比较报告逐题注明缺项、无评分。已保存 `artifacts/explain/r3-coordinator-stage1/real-run-gate.txt` 与 W2 `artifacts/explain/r3-w2-review/reports/real-exs-comparison.md`。仅待凭据后在新目录续跑同一批准范围，不发布。

### 2026-12-26 19:52 +08:00 | M1-03 零样本基线完成与 M1-05 正式估算
- M1-03：后台 job `pwsh-93198f08f13b4576` 退出码 0；30/30 局完成，0 error，30 LOSS；win rate 0.0，Wilson 95% CI [0.0, 0.1135]。
- 决策与协议：3,534 decisions，3,668 requests；invalid replies 149（4.06%），repair requests 134，fallbacks 15（0.42%）；平均 122.27 次 LLM 调用/局。
- token 与延迟：prompt 1,867,469；completion 5,399,469（其中 reasoning 5,343,152）；total 7,266,938；242,231 token/局；平均单次 11.48 秒；平均单局墙钟 1,406.47 秒，批次对局墙钟合计 42,194.06 秒。
- 楼层：`annotate_floors.py` 对 30 局确定性重放回填，`changed=30 skipped=0 total=30`，退出码 0；`furthest_floor` 均值 12.67，最大 28（seed 2013），最小 6（seed 2018）；重建后的 `aggregate.json` 包含逐种子楼层。
- M1-05：以实测 M1-03 成本运行 `estimate_rsi_cost.py`，产物 `artifacts/cost/m1-05-rsi-cost.json`；默认 10 轮 × 4 候选 × 30 局验证 + 30 局最终测试共 1,230 局，约 297,944,458 token，串行约 20.0 天、4 并行理想约 5.0 天；proposal/reflection token 未测，单价未提供，金额 `null`。
- 下一步：启动 M1-04 bounded notes 正式训练/评测；之后执行 M1-06 DSH 单局烟测与 M1-07 配对对照。
- 已启动 M1-04：后台 job `pwsh-73d8fecda0ef4d07`，命令 `with_dsh_gateway.ps1 python eval_llm_notes.py --workers 4`；输出 `artifacts/llm-eval/m1-04-bounded-notes/`，日志 `artifacts/llm-eval/m1-04-bounded-notes.log`。训练 10 个 `meta-train` 种子（顺序），随后用冻结 notes 评测 30 个 `meta-val` 种子（4 并行）。

### 2026-12-26 20:08 +08:00 | M1-04 运行中检查
- `sync_github.ps1 -Merge`：`worktree_clean=True`、`incoming_commits=0`、`MERGE=already_up_to_date`、head `24dc17a`，退出码 0。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行：seed 1000 已以 `LOSS` 完成、`furthest_floor=9`、`notes_chars=564`、`updates=1`；seed 1001 已训练到 step 30，日志显示正常生成动作。
- 尚无最终评测或新失败；不重复启动同一批次。下一步继续等待 M1-04 完成，再运行 M1-06 烟测。

### 2026-12-26 20:25 +08:00 | M1-04 运行中检查（续）
- `sync_github.ps1 -Merge`：`incoming_commits=0`、`MERGE=already_up_to_date`、head `e4a34bd`，退出码 0。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行；seed 1001 已从 step 30 推进到 step 120，日志持续输出合法动作；seed 1000 的 `LOSS`/floor 9 保持不变。
- `notes.json` 仍为 `updates=1`、`train_seeds=[1000]`、`text_chars=564`，符合 seed 1001 尚未结束、尚未触发新反思的预期；无新错误或最终评测结果。

### 2026-12-26 20:55 +08:00 | M1-04 训练推进到 seed 1002
- `sync_github.ps1 -Merge`：`incoming_commits=0`、`MERGE=already_up_to_date`、head `89a3048`，退出码 0。
- 后台 job `pwsh-73d8fecda0ef4d07` 仍在运行；seed 1001 已完成：`LOSS`、`furthest_floor=15`；seed 1002 训练到 step 120。
- `notes.json`：`updates=2`、`train_seeds=[1000,1001]`、`text_chars=1,107`，说明 seed 1001 的反思已成功写入。
- 尚无最终评测结果或新的错误；未启动第二个长任务。

### 2026-12-26 21:25 +08:00 | M1-04 训练完成 4 局
- `sync_github.ps1 -Merge`：`incoming_commits=0`、`MERGE=already_up_to_date`、head `8abf924`，退出码 0。
- 后台 job `pwsh-73d8fecda0ef4d07` 仍在运行；训练 1000–1003 均已完成且均为 `LOSS`，`furthest_floor` 依次为 9、15、15、8。
- seed 1004 已开始；`notes.json` 为 `updates=4`、`train_seeds=[1000,1001,1002,1003]`、`text_chars=1,947`。
- 尚无最终评测结果或新错误；不重复启动同一批次。

### 2026-12-26 21:52 +08:00 | 框架反馈机制与 B2 观测诊断方案
- 用户明确要求：框架必须具备“反馈—修改”机制；多轮无进展时考虑修改适配；所有调整记录在案。已确立为 [ADAPTATION-LOG.md](ADAPTATION-LOG.md) 台账规则，并写入 [LLM-RSI-Research-Plan.md](LLM-RSI-Research-Plan.md) 的外环流程。
- ADAPT-002：新增 `src/spire_rsi/adaptation.py` 的 `StagnationPolicy`/`StagnationTracker`：连续 3 轮没有候选晋级触发评审，5 轮触发强制评审；评审待处理时阻断下一轮；真正修改后清零，`CONTINUE` 保留计数，强制评审禁止原样继续，`STOP` 关闭循环。验证：`$env:PYTHONPATH='src'; python -m pytest --disable-warnings tests/test_adaptation.py` → `6 passed`，退出码 0；全量测试 → `558 passed`，退出码 0；目标 Ruff 通过。这是控制流程实现，尚待接入 M2 外环。
- ADAPT-001：批准 B2 完整公开观测诊断臂，补全当前牌组、抽牌/弃牌/消耗牌堆内容，不显示抽牌顺序，不加 notes、技能、派生摘要或 SpireNet 输出；与 B 使用同模型、采样参数和 30 个 `meta-val` 配对种子。状态为已批准、待 M1-04 结束后实施；当前默认渲染和 M1-04 产物未改。任务记录为 M1-08，优先于 M1-06/M1-07。
- M1-04 仍由后台 job `pwsh-73d8fecda0ef4d07` 正常运行：训练 1000–1004 已完成且均为 `LOSS`，floor 9、15、15、8、9；seed 1005 已到 step 20；`notes.json` 为 5 次更新、2,312 字符。尚无最终 30 局评测结果。
- 下一步：等待 M1-04 完成并做配对评测；随后实施 B2 观测臂；M2 外环编码时接入停滞 tracker 并持久化审计快照。既有 B/C 结果不得被新改动覆盖。

### 2026-12-26 21:56 +08:00 | M1-04 运行中检查（seed 1005）
- `sync_github.ps1 -Merge`：`incoming_commits=0`、`MERGE=already_up_to_date`、head `9e46829`，退出码 0。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行；训练摘要仍为 1000–1004 共 5 份，全部 `LOSS`，`furthest_floor` 为 9、15、15、8、9；seed 1005 日志推进到 step 30（`SELECT_CARD Havoc`）。`notes.json` 仍为 5 次更新、2,312 字符，符合 seed 1005 尚未结束的预期。
- `eval/` 尚无逐种子目录，没有 30 局评测汇总或新增错误；未启动第二个长时间任务。下一步仍由 M1-04 完成后触发 B2（M1-08），当前不改渲染器。

### 2026-12-26 22:26 +08:00 | M1-04 训练完成 7 局
- `sync_github.ps1 -Merge`：`incoming_commits=0`、`MERGE=already_up_to_date`、head `1dbafa6`，退出码 0。
- 后台 job `pwsh-73d8fecda0ef4d07` 仍在运行；训练 1000–1006 已完成且均为 `LOSS`，`furthest_floor` 依次为 9、15、15、8、9、7、15；seed 1005 完成于 floor 7（54 decisions、220,263 tokens），seed 1006 完成于 floor 15（125 decisions、302,593 tokens）。
- `notes.json` 已更新 7 次、文本 3,249 字符，符合 seed 1006 反思已写入；seed 1007 已开始并到 step 10。`eval/` 仍无逐种子目录，30 局冻结 notes 评测尚未开始，无新增错误。

### 2026-12-26 22:32 +08:00 | EX 40 轮真实模型对照终审与 v0.114.0 源端帧包导出器就绪

- **同步基线**：先安全 fast-forward 合并远端至 `f831169`（完整保留合作者 M1-03 30 局基线、M1-05 成本估算、M1-04 7 局训练进度与 ADAPT-001/002 台账）。
- **EX-S / R3-06 真实模型试点（40 轮，DeepSeek 官方 API `deepseek-flash`）**：
  - 批次 A（严格 JSON + 默认 `high`，20/20 通过，21 次请求含 1 次截断重试，共 177,493 tokens）：`EX0` 10 轮 87,966 tokens（推理 45,097）、P50 34.6s；`EX2-manual` 10 轮 79,185 tokens（推理 36,224，−19.7%；3 道抓牌题推理 −31%～−50%）、P50 28.6s（8/10 对更快）。零篡改原版首选、零编造缺失地图；人工检出 `Q04:EX2:compare` 1 处轻微机制幻觉（误称主宰消耗易伤），且普遍缺 Boss/怪物池宏观应对。
  - 批次 B（方向一低延迟探索：`effort=low` + 流式 Markdown + ≤800 字节 Boss 宏观简报，20/20 通过，共 32,651 tokens，墙钟 1m24s）：`Low-EX0` 首字 P50 2.48s / 全文 4.05s，但人工检出 4 处硬错/一代幻觉（沙虫套时光吞噬者、添柴误作 0 费、虚构两张涅奥之怒、营火升级排错）；`Low-EX2-Macro` 首字 P50 2.38s（快评 1.67s）/ 全文 3.59s，压制一代幻觉并补齐 Boss 视角，但人工终审检出低思考深度不足（Q03 误称“留敏捷药水扛 9×2”、拿一次性“预知之滴找欺凌”作战前抓牌依据、`A_follow` 规划串味巨像、Q01 生造“防御横置”）。
  - **确立定论**：禁止纯 `effort=low` 直接上线，追求延迟应采用中/高思考 + 流式紧凑正文并在消费端开放手动调思考强度；将“整场 Buff 药早交”和“一次性功能药不作抓牌前提”写入后续 EX-08 规则。详见 [ROUND3-REAL-PILOT-2026-12-26.md](ex/ROUND3-REAL-PILOT-2026-12-26.md)；原文留本地 `artifacts/explain/r3-deepseek-*`，不入 Git。
- **R4-01 合作者 `v0.114.0` 只读 pre-step 导出器**：新增 `src/spire_rsi/explain/host_exporter.py`、`scripts/export_ex_frames.py` 与 `tests/explain/w3/test_host_exporter.py`，在 `engine.infer(..., peek=False)` 之后、`host.step(action)` 之前只读截取，不修改原版动作或主臂，自动拒收封存 `test` 及主臂种子，输出经 `capture.read_bundle()` 校验通过；同步更新 [COLLAB-FRAME-REQUEST.md](ex/COLLAB-FRAME-REQUEST.md) 为一键导出命令。
- **验证**：全仓 `pytest` **561 passed / 0 failed**，全仓 `ruff check --no-cache .` 通过，`git diff --cached --check` 通过。
- **下一步**：合作者可在 `v0.114.0` 机器运行 `scripts/export_ex_frames.py --seeds 4000 --first-card-reward-only --include-frames` 交付首包单帧，对拍通过后批量导出 20 局铁甲开发帧包（`seeds 4000..4019`），推进 EX-05/07 自然局反事实与 EX-10 真实 RSI。

### 2026-12-26 22:56 +08:00 | 合并 EX 帧包提交，M1-04 完成 8 局训练
- `sync_github.ps1 -Merge`：`incoming_commits=1`、`MERGE=fast_forward`，从 `f831169` 快进到 `383b3dd`，退出码 0。新提交由 `tipical1` 于 22:30 提交：EX 40 轮真实模型对照终审、`v0.114.0` 只读 pre-step 帧导出器（`host_exporter.py`、`export_ex_frames.py`、对应测试）及 EX 任务状态更新；不修改主臂、M1-04 产物或 B/C 渲染器。
- 合并后验证新增导出器：`$env:PYTHONPATH='src'; python -m pytest --disable-warnings tests/explain/w3/test_host_exporter.py` → `3 passed`，退出码 0；目标文件 `ruff check --no-cache` 通过。合作者记录全仓 561 passed；本次未重复跑全量。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行；训练 1000–1007 已完成且均为 `LOSS`，最高楼层依次为 9、15、15、8、9、7、15、17；seed 1007 完成于 floor 17（129 decisions、391,523 tokens）。`notes.json` 已 8 次更新、文本 3,754 字符；seed 1008 已训练到 step 30；`eval/` 仍无逐种子目录，30 局冻结 notes 评测尚未开始，无新增错误。

### 2026-12-26 22:58 +08:00 | 本机 v0.115.0 实盘帧采集、导入与最新权重 CPU 对拍闭环就绪
- **上游版本核验**：经代理核对 GitHub 最新 Release，本机已安装的 STS2 `v0.115.0`、`SpireAdvisor v1.9.0` 与 `SpireNet v2.2` 六职业 EMA 权重均为当前最新版，11 项文件 SHA-256 指纹全部校验通过。
- **实盘采集端（`LLMAdvisor`）**：在 `LLMAdvisor` 新增非阻塞异步落盘模块 `src/relay/frame_recorder.py` 并接入实盘中继（默认开启，不改游戏原 Mod，不阻塞 TCP 管道）。玩家正常执行 `Start-Play.ps1` 打 Standard 模式实盘时，自动将所有非战斗宏观决策屏（`CARD_REWARD` / `EVENT` / `REST` / `SHOP` / `MAP`，全六职业）经 `_sanitize_verified` 清洗后的 32 表公开 `.frame` 与配对原版 `SpireAdvisor v1.9.0` 回复（含未四舍五入 raw logits、`pwin`、护栏状态）落盘至 `LLMAdvisor/data/live_frames/run_<id>/`。
- **研究导入与验证端（`spire-rsi`）**：新增纯标准库导入/对拍/反事实模块 `src/spire_rsi/explain/live_v0115_import.py`、`scripts/import_live_v0115.py` 及单测 `tests/explain/w3/test_live_v0115_import.py`（并修正 `host_exporter.py` 地图边配对格式）。使用已安装的 `.spireadvisor\venv` 直接加载 `SpireAdvisor v1.9.0` 与最新六职业 v2.2 EMA 权重在 CPU float32 重推，支持：
  1. 导出通过 `capture.read_bundle(..., verify_frame=...)` 零漂移校验的 `live_capture_v0115` 帧包（`capabilities == "replayable"`）；
  2. 输出实盘原版回复 vs 独立 CPU float32 策略对拍审计（`parity-report.json`，定位房间历史/GPU 精度/护栏导致的首选差异）；
  3. 可选 `--run-probes` 一键对采集到的实盘帧跑单因素反事实归因并验证重复前向误差为 `0.0`。
- **验证**：`spire-rsi` 全仓 `pytest` **564 passed / 0 failed**；`LLMAdvisor` 单测及中继集成测试 **375 passed / 0 failed**；以真实 `SpireAdvisor v1.9.0` + `IRONCLAD-s49r4-h18-v97070-ema.pt` 跑通两屏（`CARD_REWARD` + `SHOP`）端到端闭环，2/2 `replayable`、`max_abs_logit_diff=0.0`、`repeat_max_abs_error=0.0`。
- **下一步**：玩家用 `LLMAdvisor` 的 `Start-Play.ps1` 正常实盘开局后，在 `spire-rsi` 一键运行 `scripts/import_live_v0115.py --run-probes` 即可获得首批真机 `v0.115.0` 可重放帧包与实盘权重归因报告。

### 2026-12-26 23:27 +08:00 | 合并 v0.115.0 实盘导入器，M1-04 进入最后一个训练种子
- `sync_github.ps1 -Merge`：`incoming_commits=2`、`MERGE=fast_forward`，从 `4b295c0` 快进到 `766cf4d`，退出码 0。两笔由 `tipical1` 提交：`cbc6f0c` 新增 `v0.115.0` 实盘帧导入、CPU 对拍与探针脚本，并修正导出器地图边配对；`766cf4d` 修复 CPU/CI 下可选 torch 导入。仅涉及独立 EX 解释实验与 `host_exporter`，不改主臂、M1-04 产物或 B/C 渲染器。
- 合并后验证：`$env:PYTHONPATH='src'; python -m pytest --disable-warnings tests/explain/w3/test_live_v0115_import.py tests/explain/w3/test_host_exporter.py` → `6 passed`，退出码 0；目标文件 `ruff check --no-cache` 通过。合作者记录其全仓 564 passed；本次未重复跑全量。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行：训练 1000–1008 共 9 局完成且均为 `LOSS`，最高楼层 9、15、15、8、9、7、15、17、11；seed 1008 完成于 floor 11（71 decisions、185,535 tokens）。最后一个训练 seed 1009 已到 step 90。
- `notes.json` 已 9 次更新；seed 1008 的 history 标记 `compressed=True`，文本从 3,754 压到 2,898 字符（上限 4,000）。`eval/` 尚无逐种子目录，30 局冻结 notes 评测尚未开始，无新增错误。

### 2026-12-26 23:32 +08:00 | 每日汇总
- **GitHub 同步**：本周期 `incoming_commits=0`、`MERGE=already_up_to_date`，head `4eb2a13`，退出码 0。本日 Git 历史中共有 14 笔 `tipical1` 提交纳入主线，集中于独立 EX 解释实验：EX 批次 A–F、40 轮真实模型对照与人工终审、`v0.114.0` 只读帧导出器、`v0.115.0` 实盘导入/CPU 对拍/探针及可选 torch 修复；不改主臂、封存 `test` 或 M1-04 产物。合并后抽查导出器/导入器测试 `3 passed`、`6 passed`，目标 Ruff 通过；合作者记录其全仓由 561 增至 564 passed，`LLMAdvisor` 375 passed。
- **今日主线完成与证据**：M0 环境、网关、公开观测、单局闭环、A10 单局、吞吐基准和版本清单完成（A10 单局 `LOSS`，92 decisions、98 requests、216,959 tokens、1,303.053 秒；吞吐基准 16/16 局、24.085 秒）。M1-01 数据划分、M1-02 动作/日志 schema 完成；M1-03 零样本 meta-val 30/30 完成且 0 error；M1-05 成本模型与正式估算完成；M1-04 bounded notes 已实现并运行；M1-06 受限 DSH MCP 适配器、事件核算与批量汇总已实现，单局烟测待跑。新增 ADAPT-001（B2 完整公开观测诊断）与 ADAPT-002（3/5 轮停滞评审反馈机制，策略模块已测、外环接入待做）。
- **成本与耗时**：M1-03 全量 30 局 `LOSS`，3,534 decisions、3,668 requests、7,266,938 tokens（242,231/局）；`furthest_floor` 均值 12.67、最高 28；invalid 149（4.06%）、repairs 134、fallbacks 15（0.42%）；平均单局墙钟 1,406.47 秒。M1-04 训练已完成 9/10 局，2,430,826 tokens、998 requests、960 decisions、invalid 39/repairs 38/fallbacks 1、累计 LLM 时间 11,394.9 秒；均 `LOSS`、训练种子最高楼层均值 11.78，属不同种子划分的探索性进度，不能直接当作与 M1-03 meta-val 配对结果。正式成本模型估计 1,230 局约 297,944,458 tokens、串行约 20 天、4 并行约 5 天；proposal/reflection 成本未测、单价缺失故金额为 `null`。
- **未决与风险**：当前已跑正式基线仍为 0 胜，核心假设（更好观测/有界经验能否改善决策）尚无胜率证据；M1-04 最后一个训练 seed 1009 正在跑且 30 局冻结 notes 评测未开始；B2 仅批准设计、尚未改渲染器；`codex`/`minimax` 本机不可用，DSH 单局烟测未做；停滞 tracker 未接入 M2 外环。后台 job `pwsh-73d8fecda0ef4d07` 状态为 running，未另起长任务。
- **次日下一步**：等待并核验 M1-04 的 10 个训练摘要、30 个冻结 notes 评测与 notes 哈希，汇总 B/C 对照；随后优先实施并配对验证 M1-08（B2）；再做 M1-06 DSH 单局烟测与 M1-07 正式批次，M2 开工时接入 ADAPT-002 tracker 与审计记录。

### 2026-12-26 23:57 +08:00 | M1-04 训练 10 局结束，冻结 notes 评测启动
- `sync_github.ps1 -Merge`：`incoming_commits=0`、`MERGE=already_up_to_date`，head `179616c`，退出码 0；工作区无未提交改动。
- 后台 job `pwsh-73d8fecda0ef4d07` 仍在运行，已从训练阶段进入冻结 notes 评测阶段。训练 1000–1009 共 10/10 局完成且均为 `LOSS`，最高楼层依次为 9、15、15、8、9、7、15、17、11、17；最后 seed 1009 为 167 decisions、514,558 tokens。
- 训练汇总：1,127 decisions、1,175 requests、2,945,384 tokens、invalid 50（4.44%）、repairs 48、fallbacks 2、累计 LLM 时间 13,713.9 秒、训练种子 `furthest_floor` 均值 12.30。`notes.json` 已 10 次更新，压缩 1 次，文本 3,300 字符（上限 4,000）。
- 评测进度：`eval/` 下已有 30 局中的首份终态摘要 seed 2000：`LOSS`、floor 7、76 decisions、163,139 tokens；seed 2001–2004 日志显示正在并行推进。当前没有 30 局 `aggregate.json`，不能宣布 M1-04 完成；不启动 B2 或第二个长任务。

### 2026-12-27 00:05 +08:00 | EX Track A：v0.115.0 完整三幕实盘帧对拍、1,176 变体自然局反事实图谱与导出器加固
- **同步基线**：先安全 fast-forward 合并远端至 `11d13c1`（保留合作者 M1-04 10 局训练收官与冻结 notes 评测启动记录，零改动主臂与封存 split）。
- **W3 导出与校验加固**：
  - `src/spire_rsi/explain/live_v0115_import.py`：升级 32 表帧校验器，支持严格核验后的公开 `Zone.PREVIEW` 升级预览行（必须指向公开 `DECK`/`CHOICE`/`OFFER` 同牌且 `UPGRADE_LEVEL == subject + 1`）并拒收未访问节点泄露 `RESOLVED_ROOM != 0`；新增可读动作标签、分差桶（`near_tie < 0.3` / `medium < 1.0` / `strong >= 1.0`）以及自然局反事实图谱生成器 `build_counterfactual_atlas()`（严格隔离 `live_top_agrees == True` 实证翻转与 `False` 分歧屏）。
  - `src/spire_rsi/explain/host_exporter.py` 与 `scripts/export_ex_frames.py`：落实审查意见，在 `export_episode_loop` 强校验 `teacher["top_key"]` 与实际执行 `chosen_row` 一致（不一致则隔离计入 `teacher_execution_mismatch`），并在 `export_from_host` 增加 `allow_unverified_raw_frames` 显式门控（默认禁止无 `verify_frame` 时把裸帧标成 `pass`）。
  - `LLMAdvisor` 侧同步完成 `Zone.PREVIEW` 公开预览与已访问节点 `RESOLVED_ROOM` 保留（不影响原 `sanitize_obs` 默认行为及旧单测），并修正 `_deck_removals` 删除孤儿预览行；`LLMAdvisor` 目标测试 `12 passed`。
- **首个完整三幕自然局实证（`live_v0115_run2_full`，铁甲 A10 标准模式 Floor 49 通关局）**：
  - 全部 **118 / 118** 宏观帧通过 `capture.read_bundle(..., verify_frame=...)`（`replayable`，确定性重复误差 `0.0`），实盘 vs CPU float32 Top-1 一致 **113 / 118（95.8%）**（`MAP` 41/41、`EVENT` 23/23、`SHOP` 11/11 全 100% 一致；仅 5 屏 `CARD_REWARD`/`REST` 因旧采集器未留 `Zone.PREVIEW` 存在分歧并已隔离）。
  - 在 118 屏上完成 **1,176 个**单因素真实权重反事实变体（CPU 2 线程耗时 `113.7s`），获得 **43 条实盘一致屏 Top-1 翻转**（36 条纯偏好翻转 + 7 条商店金币预算回退翻转）与 **17 屏自然低分差竞争屏（`m < 1.0`）**，首次在自然对局中验证了易伤联动（`战栗` ↔ `巨像`/`欺凌` 与单张饱和）、消耗联动（`黑暗之拥` ↔ `破灭`/`烙印`、`重振精神` ↔ `黑暗之拥`、`灰烬打击` ↔ `添柴`）、慢热防线联动（`岩石铠甲` ↔ `恶魔形态`）、遗物改变营火/药水阈值（`石炉加湿器`、`燃烧之血`）及血线/卡组驱动选路翻转（精英 vs 小怪/营火）。详见 [LIVE-V0115-FIRST-ATLAS-2026-12-26.md](ex/LIVE-V0115-FIRST-ATLAS-2026-12-26.md)（仅限单局内验证，需多局复现后才可晋级发布）。
- **验证**：独立无 Torch CI 匹配环境 `ruff check --no-cache .` 全通过，`pytest -q` 全仓通过（新增 4 项 W3 校验与门控单测）。
- **下一步**：Track B 交由 6.3 Astra 并行推进盲预测（`EX-06`）、去题号化通用条件知识库（`EX-08`）与去混淆 2×2 流式对照；Track A 待玩家重启 `Start-Play.ps1` 采集新局（Run 3+）验证 `Zone.PREVIEW` 修复能否消除最后 5 屏分歧，并扩展多局独立样本。

### 2026-12-27 00:28 +08:00 | 合并 EX Track A/B，M1-04 冻结评测完成 5/30
- `sync_github.ps1 -Merge`：`incoming_commits=2`、`MERGE=fast_forward`，从 `11d13c1` 快进到 `1cce239`，退出码 0。两笔均由 `tipical1` 提交：`3799bc8` 与 `1cce239`。
  - Track A：加固 `v0.115.0` 实盘帧校验/导出器，记录一张铁甲 A10 标准通关局的 118/118 可重放帧、实盘/CPU Top-1 一致 113/118、1,176 个真实权重变体和 43 条 Top-1 翻转；5 屏旧采集器缺 `Zone.PREVIEW` 的分歧已隔离。独立 EX 证据，不改主臂。
  - Track B：提交盲测、条件知识、去混淆流式评测代码与报告；64 个预检请求体（24+16+24）冻结，阶段一实际调用 0，待后续实跑与评分。合作者报告全仓 598 项测试通过。
- 合并后验证：`$env:PYTHONPATH='src'; python -m pytest --disable-warnings tests/explain/w2/test_blind_benchmark.py tests/explain/w3/test_host_exporter.py tests/explain/w3/test_live_v0115_import.py tests/explain/w5/test_general_knowledge.py tests/explain/w6/test_streaming_eval.py` → `40 passed`，退出码 0；目标文件 `ruff check --no-cache` 通过。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行：训练 10/10 完成（全 `LOSS`，floor 均值 12.30，10 次 notes 更新、压缩 1 次至 3,300 字符）。冻结 notes 评测已完成 5/30：seed 2000/2002/2003/2004/2005 均 `LOSS`、0 error，最高楼层依次为 7、17、17、7、7；累计 1,430,904 tokens。seed 2001 等仍在运行，`aggregate.json` 未生成，M1-04 尚未完成；未启动 B2 或第二个长任务。

- 2026-12-27 · [EX Round 4 Track B](ex/ROUND4-TRACKB-REPORT-2026-12-27.md) 完成两局 64 个请求体预检和 48 次 DeepSeek 实跑，共 119,442 token。盲测 21/24 截断，快评 17/24 交付完整 Markdown，R4-D 仅 3/6 完成且三秒首段 0/6。暂缓侧栏接入及自动 EX-10，先修复动作单选表达与推理预算。

### 2026-12-27 00:58 +08:00 | EX Track B 48 次实跑报告，M1-04 评测 12/30
- `sync_github.ps1 -Merge`：`incoming_commits=1`、`MERGE=fast_forward`，从 `e364646` 快进到 `e007c92`，退出码 0。新提交为 `tipical1` 的 `e007c92`，补全 Track B 报告并修正流式计时口径（JSON 与可见侧栏分开）；独立 EX，不影响主臂。
- Track B 实际结果：48 次 DeepSeek 调用、119,442 tokens；盲测 21/24 因长度限制截断，快评 17/24 完整交付，R4-D 仅 3/6 完成且三秒首段 0/6。合作者结论：暂缓侧栏接入及自动 EX-10，先修动作单选表达与推理预算；这推翻上一周期“阶段一 0 调用”的暂态。
- 合并后验证：`$env:PYTHONPATH='src'; python -m pytest --disable-warnings tests/explain/w6/test_streaming_eval.py` → `4 passed`，退出码 0；目标 Ruff 通过。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行：冻结 notes 评测已完成 12/30，全部 `LOSS`、0 error；seed 2000–2011 最高楼层依次为 7、27、17、17、7、7、11、7、9、12、9、9，均值 11.58，累计 3,671,451 tokens。`aggregate.json` 仍未生成，M1-04 未完成；继续等待，不启动 B2 或第二个长任务。

### 2026-12-27 01:27 +08:00 | M1-04 冻结 notes 评测 14/30
- `sync_github.ps1 -Merge`：直连抓取失败后自动改用本地代理，`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`，head `5d6591f`，退出码 0；无新代码变更。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行。评测已完成 14/30：seed 2000/2001/2002/2003/2004/2005/2006/2007/2008/2009/2010/2011/2012/2016，全部 `LOSS`、0 error；最高楼层依次为 7、27、17、17、7、7、11、7、9、12、9、9、17、8，均值 11.71，累计 4,338,485 tokens；seed 2013/2014/2015/2017 等仍在运行。
- `aggregate.json` 仍未生成，M1-04 尚未完成；继续保持单长任务，不启动 B2 或 DSH 批次。

### 2026-12-27 01:57 +08:00 | M1-04 冻结 notes 评测 18/30
- `sync_github.ps1 -Merge`：`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`，head `854731f`，退出码 0；无新代码变更。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行。评测已完成 18/30：seed 2000–2017 全部终态 `LOSS`、0 error，最高楼层依次为 7、27、17、17、7、7、11、7、9、12、9、9、17、29、17、17、8、8，均值 13.06，累计 6,654,225 tokens；seed 2018/2019/2021 等仍在运行。
- `aggregate.json` 仍未生成，M1-04 尚未完成；继续保持单长任务，不启动 B2 或 DSH 批次。

### 2026-12-27 02:27 +08:00 | M1-04 冻结 notes 评测 23/30
- `sync_github.ps1 -Merge`：`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`，head `9af9930`，退出码 0；无新代码变更。
- M1-04 job `pwsh-73d8fecda0ef4d07` 仍在运行。评测已完成 23/30：seed 2000–2021 及 2023 均为终态 `LOSS`、0 error，最高楼层依次为 7、27、17、17、7、7、11、7、9、12、9、9、17、29、17、17、8、8、13、17、9、8、7，均值 12.57，累计 8,286,759 tokens；seed 2022/2024/2025/2026 仍在运行。
- `aggregate.json` 仍未生成，M1-04 尚未完成；继续保持单长任务，不启动 B2 或 DSH 批次。

### 2026-12-27 02:55 +08:00 | M1-04 完成：bounded notes 30/30 终态，负结果；开始 M1-08
- 同步：`sync_github.ps1 -Merge` 直连失败后改用本地代理，`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`，head `7533a23`，退出码 0。
- 后台 job `pwsh-73d8fecda0ef4d07` 完成，退出码 0。实际产物核验：30 份评测摘要、30 `LOSS`、0 error；`artifacts/llm-eval/m1-04-bounded-notes/aggregate.json` 存在且 `n_completed=30`；`notes.json` 10 次更新、3,300 字符、压缩 1 次；所有评测摘要 notes SHA-256 一致（`f2c24c...d8dce`）。
- 结果：win rate 0.0，Wilson 95% CI [0, 0.1135]；`furthest_floor` 均值 12.40、最大 29；3,697 decisions、3,846 requests；invalid 167（4.34%）、repairs 149、fallbacks 18（0.49%）；prompt 4,747,320 / completion 5,896,404 / reasoning 5,837,540 / total 10,643,724；平均 LLM 11.49 秒/次、平均单局 1,474.73 秒、批次 11,440.942 秒。
- 与 M1-03 B 比较：楼层均值 12.67 → 12.40，配对均值差 -0.27（9 升、12 降、9 平）；胜率同为 0；token 增加 46.5%；按当前诊断门槛未晋级。训练 10/10 `LOSS`、floor 均值 12.30，反思 11 requests / 27,822 tokens。
- 结论与下一步：M1-04 作为实验完成但假设未得到支持；已开始 M1-08（B2 opt-in 完整公开牌组/牌堆内容渲染与单变量评测入口），默认 B/C 渲染保持不变。尚未启动 B2 正式 30 局或 DSH 批次。

### 2026-12-27 02:58 +08:00 | M1-08 B2 公开牌组/牌堆渲染实现与真实帧验证
- 实现 opt-in `observation_mode="full_public_cards"`，保持 B/C 的 `default` 渲染不变。B2 输出 `DECK`、`DRAW PILE`、`DISCARD PILE`、`EXHAUST PILE` 多重集合；每张卡含卡名、升级和费用，按 `(card_id, upgrade_level)` 稳定排序，不显示 `POS`、抽牌顺序、RNG 或任何 SpireNet 输出。战斗中主机将实体牌分散在公开区域时，`DECK` 是手牌/抽牌/弃牌/消耗/出牌区当前内容的多重集合；非战斗使用 `Zone.DECK`。
- 接入：`run_llm_episode` 记录 `policy.observation_mode`；`eval_llm_val.py --observation-mode full_public_cards` 使用独立目录 `artifacts/llm-eval/m1-08-b2-meta-val-json`，聚合写入 `observation_mode`，并拒绝覆盖其他模式摘要；B2 禁止与 notes 同用。
- 验证：`ruff check` 退出码 0；目标测试 `7 passed`；全量 `pytest --disable-warnings` → `602 passed`，退出码 0；CLI help 退出码 0。真实 SpireHost reset 并推进到战斗帧（seed=11、step=3）：B2 输出 `DECK (10 cards)`（抽牌 5 + 手牌 5）、`DRAW PILE (5 cards)` 与 seat 的 draw 计数一致；B 默认无 `DRAW PILE`；B2 输出不含位次字段。
- 状态：实现和验证完成；未启动 30 局。下一操作是在独立目录运行 `meta-val` 30 个配对种子，然后与 B 做逐种子楼层差和失败切片。

### 2026-12-27 02:58 +08:00 | M1-08 B2 30 局启动
- 启动命令：`with_dsh_gateway.ps1 python scripts/eval_llm_val.py --config configs/dsh-volcano-gateway.yaml --split meta-val --character IRONCLAD --observation-mode full_public_cards --workers 4 --output-dir artifacts/llm-eval/m1-08-b2-meta-val-json`，后台 job `pwsh-dd158afa08714ff8`，日志 `artifacts/llm-eval/m1-08-b2-meta-val-json.log`。
- 启动确认：job output 显示 seed 2000、2001、2002、2003 已 `start`，状态 running；尚无终态。独立输出目录运行前不存在，未覆盖 B/C。
- 下一步：等待该单一长任务完成，核验 30 份摘要、聚合、错误与 token，并将 B2 与 B 做逐种子配对差及失败切片；完成前不标记 M1-08 通过，也不启动第二个模型批次。

### 2026-12-27 02:59 +08:00 | 定时同步：B2 30 局运行中，无新终态
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、head `5b187c1`，退出码 0；无合作者新增提交需要审阅。
- 后台证据：`job_list` 显示 `pwsh-dd158afa08714ff8` 为 running；`job_output` 无新终态；日志显示 seed 2000–2003 已 `start`；当前时间 02:59 时 B2 摘要文件数为 0，尚无 `aggregate.json`。继续保持单长任务，不启动其他模型批次。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 4、Closed 1；M1 `5/8`、M2 `0/6`、M3 `0/3`、M4 `0/2`，本次无完成项需要改状态。
- 记录修正：B2 实现与启动记录原先写成了计划时间 03:05/03:08，按实际提交时间改为 02:58（实现提交 `1f21555`、启动记录提交 `5b187c1`）；未改动任何实验结论或指标。

### 2026-12-27 03:25 +08:00 | 定时同步：B2 仍运行，尚未产生终态摘要
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、head `927c1da`，退出码 0。
- 后台证据：`job_list` 显示 `pwsh-dd158afa08714ff8` running；B2 输出目录 `seed-*.json` 计数 0，`aggregate.json` 不存在。日志显示 seed 2000/2001/2002 约推进到 step 150–160，seed 2003 约 step 80；目前只有运行中日志，没有可核验的终局、错误率或聚合指标。
- 决策：不重复启动评测，不启动第二个模型批次，不标记 M1-08 完成。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 4、Closed 1；M1 `5/8`、M2 `0/6`、M3 `0/3`、M4 `0/2`，本次无状态变化。
- 下一步：继续等待同一 job；下次检查先核验实际逐局摘要。

### 2026-12-27 03:55 +08:00 | 定时同步：B2 已完成 6/30，全部 LOSS
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、head `f3dcd89`，退出码 0。
- 产物核验（读取 `artifacts/llm-eval/m1-08-b2-meta-val-json/seed-*.json`）：终态摘要 6 份，seed 2000/2001/2002/2004/2005/2007；6 `LOSS`、6 completed、0 error；`furthest_floor` 17/25/17/7/7/7，均值 13.33、最大 25；753 decisions、32 invalid replies、2 fallbacks；`usage.total_tokens` 合计 1,802,824。全部摘要 `policy.observation_mode=full_public_cards`。
- 运行状态：`job_list` 显示 `pwsh-dd158afa08714ff8` running；日志确认 seed 2003/2006/2008/2009 已启动但未终态；`aggregate.json` 仍不存在。当前只是部分结果，不能与完整 B 对照或判定是否晋级。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 4、Closed 1；M1 `5/8`、M2 `0/6`、M3 `0/3`、M4 `0/2`，M1-08 未完成。
- 决策与下一步：保持单一 B2 job，不启动第二个模型批次；等 30/30 终态后核验聚合、配对楼层差与失败切片。

### 2026-12-27 04:25 +08:00 | 定时同步：B2 已完成 12/30，全部 LOSS
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、head `17b268e`，退出码 0。
- 产物核验（读取 `artifacts/llm-eval/m1-08-b2-meta-val-json/seed-*.json`）：终态摘要 12 份（seed 2000–2007、2009–2012）；12 局均 `LOSS`、12 completed、0 error；`furthest_floor` 17/25/17/17/7/7/11/7/14/8/14/9，均值 12.75、最大 25；1,392 decisions、79 invalid replies、7 fallbacks；`usage.total_tokens` 合计 3,528,864；12 份摘要的 `policy.observation_mode` 均为 `full_public_cards`。
- 运行状态：`job_output` 状态 running；日志确认 seed 2008/2013/2014/2015 已启动但未终态；`aggregate.json` 仍不存在。当前只是部分结果，不能与完整 B 对照或判定是否晋级。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 4、Closed 1；M1 `5/8`、M2 `0/6`、M3 `0/3`、M4 `0/2`，M1-08 未完成。
- 决策与下一步：保持单一 B2 job，不启动第二个模型批次；等 30/30 终态后核验聚合、配对楼层差与失败切片。

### 2026-12-27 04:55 +08:00 | 定时同步：B2 已完成 15/30，全部 LOSS
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、head `79dbf88`，退出码 0。
- 产物核验（读取 `artifacts/llm-eval/m1-08-b2-meta-val-json/seed-*.json`）：终态摘要 15 份（新增 2008/2013/2016）；15 局均 `LOSS`、15 completed、0 error；`furthest_floor` 合计 198，均值 13.20、最大 25；1,775 decisions、97 invalid replies、8 fallbacks；`usage.total_tokens` 合计 4,501,342；15 份摘要的 `policy.observation_mode` 均为 `full_public_cards`。
- 运行状态：`job_output` 状态 running；日志确认 seed 2014/2015/2017/2018 仍未终态；`aggregate.json` 仍不存在。当前只是部分结果，不能与完整 B 对照或判定是否晋级。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 4、Closed 1；M1 `5/8`、M2 `0/6`、M3 `0/3`、M4 `0/2`，M1-08 未完成。
- 决策与下一步：保持单一 B2 job，不启动第二个模型批次；等 30/30 终态后核验聚合、配对楼层差与失败切片。

### 2026-12-27 05:25 +08:00 | 定时检查：B2 已完成 20/30；GitHub fetch 失败
- 同步：首次 `scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`direct_fetch=failed; retrying_with_local_proxy`、`FETCH=failed`、退出码 1；重试同样 `FETCH=failed`（后台 job `pwsh-66459112e8364212` 最终返回 `SYNC_RETRY_EXIT=1`）。本地 `git status -sb` 显示 `main...origin/main`，head `6585ded`；无法确认远端是否有新提交，故未做新增提交审阅，也未覆盖或强推。
- 产物核验（读取 `artifacts/llm-eval/m1-08-b2-meta-val-json/seed-*.json`）：终态摘要 20 份（新增 2014/2015/2017/2018/2020）；20 局均 `LOSS`、20 completed、0 error；`furthest_floor` 合计 256，均值 12.80、最大 25；2,381 decisions、143 invalid replies、13 fallbacks；`usage.total_tokens` 合计 6,264,347；20 份摘要的 `policy.observation_mode` 均为 `full_public_cards`。
- 运行状态：`job_output` 状态 running；日志确认 seed 2019/2021/2022/2023 已启动但未终态，2024–2029 尚未启动；`aggregate.json` 仍不存在。当前只是部分结果，不能与完整 B 对照或判定是否晋级。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 4、Closed 1；M1 `5/8`、M2 `0/6`、M3 `0/3`、M4 `0/2`，M1-08 未完成。
- 阻塞/下一步：GitHub fetch 连续失败（本地代理重试后仍失败），待网络恢复再同步；继续保持单一 B2 job，等 30/30 终态后核验聚合、配对楼层差与失败切片。
- 本地提交：`3d54076 Record B2 20-of-30 progress and fetch outage`；推送重试后 `PUSH_RETRY_EXIT=128`（`TLS connect error: error:00000000:lib(0)::reason(0)`），本地 `main` 领先 `origin/main` 1 个提交。

### 2026-12-27 05:55 +08:00 | 定时检查：B2 已完成 25/30；GitHub fetch 仍失败
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`direct_fetch=failed; retrying_with_local_proxy`、`FETCH=failed`、退出码 1。本地 `main` 仍 `ahead 2`（head `f9156ff`），无法确认远端新增提交；未覆盖或强推。
- 产物核验（读取 `artifacts/llm-eval/m1-08-b2-meta-val-json/seed-*.json`）：终态摘要 25 份（新增 2019/2022/2023/2024/2025）；25 局均 `LOSS`、25 completed、0 error；`furthest_floor` 合计 309，均值 12.36、最大 25；2,844 decisions、162 invalid replies、14 fallbacks；`usage.total_tokens` 合计 7,324,688；25 份摘要的 `policy.observation_mode` 均为 `full_public_cards`。
- 运行状态：`job_output` 状态 running；日志确认 seed 2021/2026/2027/2028 已启动但未终态，2029 尚未启动；`aggregate.json` 仍不存在。当前只是部分结果，不能与完整 B 对照或判定是否晋级。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 4、Closed 1；M1 `5/8`、M2 `0/6`、M3 `0/3`、M4 `0/2`，M1-08 未完成。
- 阻塞/下一步：GitHub fetch 连续失败，待网络恢复再同步与推送；继续保持单一 B2 job，等 30/30 终态后核验聚合、配对楼层差与失败切片。

### 2026-12-27 06:25 +08:00 | 定时同步：B2 已完成 29/30；已推送积压提交
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`、退出码 3。`git log HEAD...origin/main` 仅显示本地领先的 3 个提交（`3d54076`/`f9156ff`/`6f3c149`），无远端独有提交或文件差异；随后普通非强制推送成功（`6585ded..6f3c149`，`PUSH_EXIT=0`），本地与远端现均为 `6f3c149`。
- 产物核验（读取 `artifacts/llm-eval/m1-08-b2-meta-val-json/seed-*.json`）：终态摘要 29 份（新增 2026/2027/2028/2029）；29 局均 `LOSS`、29 completed、0 error；`furthest_floor` 合计 349，均值 12.03、最大 25；3,207 decisions、184 invalid replies、14 fallbacks；`usage.total_tokens` 合计 8,240,437；29 份摘要的 `policy.observation_mode` 均为 `full_public_cards`。
- 运行状态：日志显示 seed 2021 仍在推进（约 step 310，已用 >870k tokens），其余 29 局已终态；`aggregate.json` 仍不存在。当前只是部分结果，不能与完整 B 对照或判定是否晋级。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 4、Closed 1；M1 `5/8`、M2 `0/6`、M3 `0/3`、M4 `0/2`，M1-08 未完成。
- 决策与下一步：不启动第二个模型批次；等 seed 2021 终态且聚合生成后，统一核验 30/30 与 B 的配对楼层差、失败切片及晋级条件。

### 2026-12-27 06:30 +08:00 | M1-08 B2 完成（负结果）；启动 M1-06 DSH 单局烟测
- M1-08 终态：`job_output` 显示后台 job `pwsh-dd158afa08714ff8` completed、退出码 0；批次墙钟 12,636.202 秒。`artifacts/llm-eval/m1-08-b2-meta-val-json/` 生成 30 份逐局摘要与 `aggregate.json`；30/30 completed、0 error、30 `LOSS`、0 `WIN`，win rate 0.0、Wilson 95% CI [0.0, 0.1135]。30 份摘要 `policy.observation_mode` 均为 `full_public_cards`。
- B2 指标：楼层合计 382，均值 12.73、最大 33（seed 2021）；3,523 decisions、3,708 requests、invalid 200（5.39%）、repairs 185、fallbacks 15；prompt 2,691,745 / completion 6,467,066 / reasoning 6,410,922 / total 9,158,811；平均单次 12.86 秒，平均单局墙钟 1,591.29 秒。
- 对照 B（`artifacts/llm-eval/m1-03-meta-val-json/aggregate.json`）：楼层均值 12.67 → 12.73，配对均值差 +0.07（合计 +2，中位数 0，标准差 5.79，最小 -11、最大 +16；10 升/11 降/9 平）；事后配对 bootstrap 95% 区间 [-1.97, +2.13]，跨 0。总 token +26.03%（7,266,938 → 9,158,811），invalid 149 → 200，repairs 134 → 185，fallbacks 15 → 15，胜率均 0。
- 失败切片（按 B 基线楼层带，探索性）：≤10 层 13 局，B 均值 7.85 → B2 9.38，配对 +1.54（5 升/3 降/5 平）；11–17 层 13 局，13.62 → 14.15，+0.54（4/5/4）；≥18 层 4 局，25.25 → 19.00，-6.25（1/3/0）。B2 仍无胜局；最大楼层 33 来自单局 seed 2021，同时 seed 2013/2019/2024 分别回归 -11/-10/-10。
- 结论：B2 不晋级，保留为负结果隔离臂，不并入 B/C、不改默认渲染器。详见 `docs/M1-08-B2-REPORT.md`；`docs/TASKS.md` 与 `docs/ADAPTATION-LOG.md` 已同步。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；M1 状态更新为 `进行中 6/8`、`close=False`；当前 Open 4、Closed 1。
- 下一步已启动：M1-06 DSH 单局烟测，命令 `scripts/run_p_group_dsh.ps1 -Seed 2000 -Character IRONCLAD -Ascension 10 -OutputDir artifacts\p-group\m1-06\seed-2000`；DSH `0.2.2-alpha.2`；后台 job `pwsh-82adec6912514c90`。启动后检查输出目录已有 interim `summary.json`（`IN_PROGRESS`、1 次 `observe`、0 decisions、无 error）及空事件日志，job 仍 running；后续需等终态再按验收项核验，不能把 interim 摘要当作完成。

### 2026-12-27 06:55 +08:00 | 定时检查：DSH 烟测推进到 464 decisions；无新协作者提交
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、退出码 0；head `8452c76`，远端与本地一致。
- 运行核验：`job_list` 显示 `pwsh-82adec6912514c90` running；interim `summary.json` 为 `IN_PROGRESS`，464 decisions、465 tool calls（`observe` 1、`step` 464）、`tool_errors_total=0`、`invalid_actions=0`、`furthest_floor=43`、`final_floor=43`、error null；最后工具调用时间 2026-12-27 06:55:06 +08:00。`dsh-events.jsonl` 仍 0 字节，DSH stderr 仅插件未激活警告；`process.json` 尚未生成。
- 判断：烟测仍在有效推进，不能把 interim 摘要或 43 层结果当作最终验收；DSH 事件流/token 与终态 `completed` 必须等 job 结束后再核对。未重复启动其他模型批次。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 4、Closed 1；无状态变化（M1 仍为进行中 6/8）。
- 下一步：继续等待同一 DSH job 结束并完成 M1-06 验收；此时不启动 M1-07。

### 2026-12-27 06:56 +08:00 | M1-06 DSH 单局烟测通过；启动 M1-07 DSH 30 种子批次
- 终态：后台 job `pwsh-82adec6912514c90` completed、退出码 0；`summary.json` 为 `LOSS`、`completed=true`、`terminal=true`、`error=null`。耗时：MCP 会话 1,525.129 秒，DSH 进程 1,528.527 秒；DSH `0.2.2-alpha.2`。
- 证据：470 decisions、471 tool calls（1 `observe` + 470 `step`）、0 tool errors、0 invalid actions；`furthest_floor=43`、`final_floor=43`；与 `decisions.jsonl` 中 `after_total_floor` 最大值及末条 `total_floor` 一致。
- 受限接口与终态：MCP 日志只出现 `observe`/`step`，DSH 事件只出现 `mcp__spire__observe`/`mcp__spire__step`，tool input 仅 `action_index`；`unauthorized_tool_calls` 为空；DSH 事件终态 `final.reason.kind=completed`，无 error 事件，`process.json` 的 `dsh_exit=0`。
- DSH 用量：472 个 usage step；input 664,661、output 149,298、reported total 17,532,039（`totalTokens` 含缓存读取口径）。`python scripts/summarize_p_group.py --input-dir artifacts\p-group\m1-06 --seed-range 2000-2000 --output artifacts\p-group\m1-06-summary.json` 退出码 0：1 attempted/completed/valid、0 errors、0 unauthorized、0 invalid。
- 文档与 Issue：M1-06 标为完成，`docs/P-GROUP-COMPARISON.md` 区分烟测目录与 30 种子目录并记录验收结果；`sync_github_issues.ps1 -UpdateIssues` 退出码 0，M1 更新为进行中 7/8、close=False，Open 4、Closed 1。
- 下一步已启动：M1-07 DSH 30 种子批次，命令 `python scripts\run_p_group_batch.py --seed-start 2000 --seed-end 2029 --workers 4 --output-root artifacts\p-group\m1-07`；后台 job `pwsh-4125ec614ebc4216`；启动后 4 个 worker 目录已有 interim 摘要，尚未完成，不重复启动。Codex、MiniMax、codex-cli 未安装，P-CODEX/P-MINIMAX 仍单列阻塞。

### 2026-12-27 07:25 +08:00 | 定时检查：M1-07 DSH 批次 9/30 完成，均为 LOSS
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、退出码 0；head `c70e08c`。
- 运行状态：`job_output` 显示 job `pwsh-4125ec614ebc4216` 仍 running；进度输出 9 个种子 complete（2000、2004、2002、2001、2003、2007、2009、2005、2008）；目录内 seed 2006/2010/2011/2012 进行中，共 13 个目录、9 个完成、4 个进行中，无失败归档。
- 完成局：9 局全 `LOSS`、0 error、0 invalid；楼层依次 seed 2000=11、2001=24、2002=30、2003=17、2004=8、2005=40、2007=7、2008=17、2009=7；合计 161、均值 17.89。此为 interim，不能替代 30 局终态聚合。
- 关键局限：同 seed 2000 在 M1-06 烟测为 43 层/470 decisions，在 M1-07 批次为 11 层/125 decisions（同产品版本与推理档位），说明 P-DSH 轨迹非确定性；已写入 `docs/P-GROUP-COMPARISON.md` 和 `docs/TASKS.md`，后续不把单种子当作确定性配对估计。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；状态无变化，Open 4、Closed 1，M1 7/8 进行中。
- 下一步：继续等待同一批次 job 终态后核对 30/30 验收；期间不启动新的长时间模型任务。Codex/MiniMax 仍为不可用阻塞产品。

### 2026-12-27 07:56 +08:00 | 定时检查：M1-07 DSH 批次 21/30 完成，仍全部 LOSS
- 同步：`scripts/sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、退出码 0；head `c2aca8e`。
- 运行状态：`job_output` 显示 job `pwsh-4125ec614ebc4216` 仍 running；目录 25 个，21 个完成（seed 2000–2019 与 2022）、4 个进行中（seed 2020、2021、2023、2024）；无失败归档。
- 完成局：21/21 `LOSS`、0 tool error、0 invalid actions；interim 楼层合计 391、均值 18.62、最高 40（seed 2005；seed 2013/2016 为 33）；此结果仍不能替代 30 局终态聚合。
- Issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；状态无变化，Open 4、Closed 1，M1 7/8 进行中。
- 下一步：继续等待同一批次 job 终态后核对 30/30 验收；P-DSH 随机性限制保持记录，未重复启动其他长时间任务。

### 2026-12-27 08:25 +08:00 | M1-07 终态：DSH 30/30，全部 LOSS，完成验收
- 终态：job `pwsh-4125ec614ebc4216` 完成（exit 0），输出 `batch complete: 30/30 failed=0`；同步 `scripts\sync_github.ps1 -Merge` 为 `FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`，head `4e8d5df`。
- 聚合：`python scripts\summarize_p_group.py ... --output artifacts\p-group\m1-07-summary.json` 退出码 0；`n_attempted=30`、`n_completed=30`、`n_valid=30`、`n_errors=0`、`missing_seeds=[]`。DSH `0.2.2-alpha.2` / `deepseek-v4.1-flash` / `medium`；30 LOSS，胜率 0.0，Wilson 95% CI [0.0, 0.1135]；最高楼层均值 18.70、最大 40（seed 2005/2021）；6,063 decisions。
- 资源：DSH 事件 input 8,483,996 / output 2,223,589 / reported total 208,068,737（含缓存读取，口径不同于 B/C）；平均进程墙钟 632.99 秒、MCP 墙钟 628.92 秒；MCP 非法动作 0、未授权工具调用 0、MCP 工具错误 0。
- 逐局校验：30 份摘要的 completed/terminal、终局类型、decisions、`furthest_floor`（decisions 的 `after_total_floor` 最大值）、末条 `total_floor`、工具/参数白名单与 DSH 终态全部通过，`PER_SEED_BAD_CHECKS []`；汇总中全部 `dsh_exit=0`。
- 对照：P-DSH − B 楼层均值差 +6.03（bootstrap 95% CI [+2.40,+9.77]，18 升/5 降/7 平，精确符号检验 p=0.0106）；P-DSH − C +6.30（CI [+2.43,+10.43]，18/6/6，p=0.0227）。胜率全部为 0；因 P-DSH 非确定性且未独立复测，只作探索性说明，不并入 A–G，不作为 RSI 晋级依据。
- 异常：seed 2000 的 MCP 连接关闭（3 个 DSH `tool_result` 错误），DSH 重连并从头重开，最终 125 decisions / floor 11；host 日志首个连接 22 decisions。最终摘要只计最终局，DSH 工具/token 计入重连前消耗（MCP 与 DSH 工具数差 3 observe/21 step）；无未授权调用。
- 文档：新增 `docs/M1-07-P-GROUP-REPORT.md`；`docs/TASKS.md` 将 M1-07 标为完成并记录 Codex/MiniMax 阻塞；P-DSH 随机性限制（seed 2000 烟测 43 层 vs 批次 11 层）保留。
- Issue：`sync_github_issues.ps1 -UpdateIssues` 将 M1 标为已完成 8/8 并关闭 #2；首次刷新写出的计数是更新前的旧快照，第二次刷新后确认 Open 3、Closed 2，#2 为 closed。
- 下一步：M1 完成，进入 M2-00 外环停滞反馈接入（已有策略状态机与单测，待接入运行产物）；Codex/MiniMax 仍阻塞并单列。

### 2026-12-27 08:30 +08:00 | M2-00 持久化层：运行 JSON、JSONL 台账与重启恢复
- 同步：`scripts\sync_github.ps1 -Merge` → `worktree_clean=False`、`FETCH=ok`、`incoming_commits=0`、`MERGE=skipped_dirty`、退出码 2；这是工作树已有本轮 M2-00 改动导致的预期跳过，不是远端分叉。
- 实施：新增 `src/spire_rsi/adaptation_journal.py`。`AdaptationJournal.record_round()` 将晋级结果、触发器和 round ID 写入 tracker；`record_review()` 写入评审选择、理由、证据、`ADAPT-NNN` 改动记录与剩余无进展轮数。每次事件先追加 JSONL 台账，再原子替换运行 JSON；启动时重放事件恢复状态，若两视图是完整前缀关系则自动修复，若历史分叉、策略或 run_id 不一致则拒绝静默选择。
- 测试：新增 `tests/test_adaptation_journal.py`，覆盖双视图落盘与续跑、评审/改动记录、STOP 持久化、强制评审拒绝 CONTINUE 不产生额外历史、台账领先时从完整前缀恢复、分叉与策略不一致拒绝。`$env:PYTHONPATH='src'; python -m pytest --disable-warnings tests/test_adaptation.py tests/test_adaptation_journal.py` → `12 passed`，退出码 0。
- 全量与 lint：`python -m pytest --disable-warnings` → `608 passed`，退出码 0；`python -m ruff check src\spire_rsi\adaptation_journal.py tests\test_adaptation_journal.py` → `All checks passed!`，退出码 0。
- 文档：`docs/TASKS.md`、`docs/ADAPTATION-LOG.md` 已同步；`ADAPT-002` 更新为“策略模块与持久化已实施，待实际外环调用”。这不改变模型、观测、动作协议或当前基线得分，不新增行为适配编号。
- Issue：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 3、Closed 2（#2 已关闭，#3 M2 仍为 0/6 待办）。
- 交付：提交 `e44f6bf`（`Persist adaptation feedback state and audit ledger`），代理 HTTPS/1.1 推送 `8a080ab..e44f6bf` 成功、`PUSH_EXIT=0`；推送后 `scripts\sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、退出码 0，head `e44f6bf` 与 `origin/main` 一致。
- 结论/阻塞：M2-00 的持久化层可复用，但项目尚无真实 RSI 外环 runner，无法验证“每个真实 round 自动进入 tracker”；因此 M2-00 保持进行中、不勾完成，也不虚构运行产物。
- 下一步：推进 M2-01 失败轨迹挖掘，先读取 `meta-train` 既有的 10 个 bounded-notes 轨迹与逐局摘要；真实 RSI 外环形成后补接 `AdaptationJournal` 的 round/review 调用点并回填 M2-00 验收。Codex/MiniMax 产品对照臂仍因本机缺少 `codex`/`minimax` 而单列阻塞。

### 2026-12-27 08:34 +08:00 | M2-01 首个只读失败信号挖掘：meta-train 10 局全部止于第 1 幕
- 同步与运行核验：本轮开始 `scripts\sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、退出码 0，head `e64de7e`；`job_list` 无仍运行的模型批次，未启动新批量。
- 实施：新增 `src/spire_rsi/failure_mining.py`（`profile_episode()`、`mine_directory()`）、`scripts/mine_failures.py` 与 `tests/test_failure_mining.py`。挖掘器只接受 `meta-train`，通过分隔清单拒绝其他种子；校验摘要 seed 与文件名一致、决策日志存在、JSON 行合法，并输出逐局 profile、聚合统计和状态证据可用性。
- 统计口径：`PLAY_CARD`/`END_TURN` 计为战斗决策；同层连续决策只作排查候选；`observation`/`prompt`/`state`/`public_state`/`legal_actions` 任一字段存在才算有状态证据。挖掘器不读取 SpireNet 输出、隐藏信息或封存划分。
- 实际结果：读取 M1-04 bounded-notes 训练目录 seed 1000–1009，共 10 局、1,127 decisions、1,175 requests。10/10 `LOSS`、0 error、0 truncated、最高仅第 1 幕；最高楼层均值 12.30、中位数 13、最小 7、最大 17。非法回复 50 次（4.26%，9/10 局出现）、48 个决策经修复、2 次 fallback；战斗决策 769（68.2%）。
- 证据限制：10/10 局决策日志都没有公开状态、提示文本或合法动作集合；因此伤害/目标/资源/路线/奖励选牌/长期构筑/规则理解/随机性错误不能从当前日志证实。最长同层段前五为 seed 1009（17 层 30 决策）、1002（12 层 28）、1001（12 层 25）、1007（17 层 25）、1004（9 层 19），多数以 `PLAY_CARD` 为主，但不把同层决策当作死循环或根因。
- 验证：`python scripts\mine_failures.py ...` → `episodes=10 losses=10 mean_floor=12.30 invalid_replies=50 state_evidence=0`，退出码 0；`python -m pytest --disable-warnings tests\test_failure_mining.py` → 6 passed（首轮一条测试对 `END_TURN` 战斗分类的期望写错，已按定义修正）；全量 `python -m pytest --disable-warnings` → 614 passed，退出码 0；目标 `ruff check` 通过。
- 文档：新增 `docs/M2-01-FAILURE-MINING.md`，记录输入/信号定义、逐局表、聚合、可证实与不可证实结论、复现命令；`docs/TASKS.md` 将 M2-01 置为“进行中”，保留语义失败诊断未闭合的说明。
- 产物：`artifacts/m2-01/meta-train-c-bounded-notes.json`（本地，不提交）。
- 下一步：为未来 `meta-train` 逐决策日志补充公开状态快照/摘要与合法动作集合后重跑 M2-01；该扩展实施前登记 `ADAPT`，以免在无状态证据时把假设升级为行为结论。M2-00 仍待真实外环调用，Codex/MiniMax P 组臂仍阻塞。
- Issue 与交付：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0，Open 3、Closed 2（#2 已关闭；#3 M2 仍显示待办 0/6，M2-01 已在进行中但未勾选完成）。提交 `8bb79f5`（`Add M2-01 train failure signal mining`），直接 `git push origin main` 成功（`e64de7e..8bb79f5`，`PUSH_EXIT=0`）；推送后 `scripts\sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、退出码 0，head `8bb79f5`。

### 2026-12-27 08:55 +08:00 | ADAPT-003：决策日志保存公开观测与合法动作
- 同步与运行核验：本轮开始 `scripts\sync_github.ps1 -Merge` → `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、退出码 0，head `899578b`；`job_list` 中无仍在运行的模型批次。
- 适配登记：新增 `ADAPT-003`（诊断日志，非模型输入）。触发证据是 M2-01 的 10 局 / 1,127 decisions 中状态证据为 0；本次不改 prompt、动作 JSON schema、观测模式、模型或采样参数。
- 实施：`spire-decision-log-v2` 增加必填 `public_observation`（该步实际渲染给模型的公开 user 消息）与 `legal_actions`（合法动作标签列表），写入前校验；`failure_mining` 将 `public_observation` 计为状态证据。旧 `spire-decision-log-v1` 产物保留原样。
- 验证：`python -m pytest -q tests\test_protocol.py tests\test_failure_mining.py` → `21 passed`，退出码 0；`python -m ruff check` 目标文件 → `All checks passed!`，退出码 0；全量 `python -m pytest -q` → 退出码 0（614 项，无失败）。
- 文档与 Issue：更新 `docs/ADAPTATION-LOG.md`、`docs/LLM-PROTOCOL.md`、`docs/TASKS.md`、`docs/M2-01-FAILURE-MINING.md`；`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0，Open 3、Closed 2（#3 仍为 M2 0/6；M2-01 进行中）。
- 诊断实跑：已启动 job `pwsh-0e8e126f93ff45a1`，用 `scripts\eval_llm_val.py --split meta-train --limit 1` 在独立目录 `artifacts/m2-01/state-diagnostic/` 运行 seed 1000；日志 `artifacts/m2-01/state-diagnostic.log`。这是一次诊断轨迹，未作为新的策略对照或晋级证据。
- 交付：提交 `95ef322`（`Capture public state in decision logs`），直接推送 `899578b..95ef322` 成功、`PUSH_EXIT=0`。
- 下一步：等该单局结束后读取摘要与决策 JSONL，确认 `public_observation`/`legal_actions` 存在，重跑 M2-01 挖掘并把结果回填；随后按 ADAPT-003 结论决定是否继续扩充 `meta-train` 诊断样本。M2-00 仍待真实外环调用；Codex/MiniMax 本机不可用，P 组对照臂继续单列阻塞。

### 2026-12-27 09:13 +08:00 | ADAPT-003 实跑闭环，M2-01 最小失败挖掘完成
- 同步与运行：复核开始仍为 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、退出码 0，head `7ac6bbb`；背景 job `pwsh-0e8e126f93ff45a1` 已完成，退出码 0，无其他模型批次运行。
- 产物：`artifacts/m2-01/state-diagnostic/` 含 `seed-1000.json`、`seed-1000.jsonl`、`aggregate.json`；摘要为 `LOSS`、floor 9、74 decisions、76 requests、2 invalid / 2 repaired / 0 fallback、终态无 error、808.279 秒、144,562 tokens。
- 证据校验：74 行均为 `spire-decision-log-v2`；空 `public_observation` 0、空 `legal_actions` 0、动作标签不在合法集合 0，累计保存公开观测 79,774 字符。重跑失败挖掘：`episodes=1 losses=1 mean_floor=9.00 invalid_replies=2 state_evidence=1`，退出码 0。
- 可观测信号：第 9 层第 2 回合 HP 27、敌人意图 `Attack dmg 5 x4` 时，模型选 `Bludgeon` 未格挡，下一回合 HP 7；随后在 4 个 Stunned Wriggler 的回合用 `Headbutt` 后，于 `SELECT_CARD` 选到明确带自伤文本的 `Infection`；下回合 HP 7 面对两个各 7 点攻击的敌人后败北。这些是公开盘面可证实的决策事实，因果强弱需要同 seed 反事实重放，当前不写成单因素根因。
- 文档：`docs/ADAPTATION-LOG.md` 将 ADAPT-003 记为“已实现并实跑验证”；`docs/M2-01-FAILURE-MINING.md` 增加 v2 诊断段、限制与复现；`docs/TASKS.md` 勾选 M2-01 完成（仅指最小可观测挖掘闭环，不把单局当失败率样本）；下一步 M2-02 原子化 harness 编辑。
- 验证口径：本增量只改文档，沿用已通过的 21 项目标测试、全量测试退出码 0 与目标 Ruff 通过；未改模型输入、动作协议或策略参数。
- 未完成/阻塞：M2-00 仍待真实 RSI 外环调用；M2-02 至 M2-05、M3、M4 待做；Codex/MiniMax P 组臂因本机缺少 `codex`/`minimax` 单列阻塞。

### 2026-12-27 09:15 +08:00 | M2-02 原子化 harness 编辑核心
- 进度基线：M2-01 文档与诊断结果已提交 `a486081` 并推送，工作树干净。
- 实施：新增 `src/spire_rsi/harness/edits.py`（`EditKind`、`EditOperation`、`HarnessEdit`、`apply_edit`、`harness_version`），并导出到 `spire_rsi.harness`。编辑只含一个映射键路径和一次 `set`/`delete`；基础 artifact 深拷贝，父版本保留，候选版本为规范 JSON 的 SHA-256 前 16 位；路径/kind 错配、父路径缺失、删除目标缺失、根基删除、无变化修改、非 JSON 值、禁用键都会报错。
- 覆盖：prompt、skills、memory、tool_policy、control_flow、serializer、retrieval 七类公开区段；skills 使用映射键索引。新增 `tests/test_harness_edits.py`，覆盖不可变父快照、父子链、删除、确定性版本、无操作/缺失目标/禁用键拒绝与全部区段编辑。
- 验证：目标测试 `17 passed`，退出码 0；目标 Ruff `All checks passed!`；全量 `python -m pytest --disable-warnings` → `629 passed`，退出码 0；全量 `python -m ruff check src tests` → `All checks passed!`，退出码 0。
- 文档与限制：新增 `docs/M2-02-HARNESS-EDITS.md`，说明契约、示例、不变量和限制。当前 runner 尚未消费 `HarnessArtifact`，本轮不改变模型输入、动作或得分，不登记行为 ADAPT；单独数组下标插入和持久化归档分别留给后续编辑/归档。
- 交付：提交 `ea00cf1`（`Add atomic harness edit primitives`）。
- Issue：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0，Open 3、Closed 2；#3 为 M2 1/6（M2-01 已完成；M2-02 进行中）。
- 下一步：把单个公开配置改动接到外环提案/候选预算与 M2-03 配对门控，再由 M2-04 落盘“假设—编辑—父版本—结果—复测”；在此之前 M2-02 保持进行中。Codex/MiniMax P 组臂仍阻塞。

### 2026-12-27 09:30 +08:00 | M2-02 核心验收与 M2-03 统计门控落地
- 同步：本轮先遇到 `direct_fetch=failed`、`FETCH=failed`；实现后重试同步为 `FETCH=ok`、`incoming_commits=0`、`MERGE=skipped_dirty`（工作树含本轮改动），退出码 2。未发生远端分叉。
- 进度判断：按已提交证据接受 M2-02 编辑核心完成（上一增量目标 17 项、全量 629 项、Ruff 通过，父快照不可变/单键修改/内容寻址版本均有测试）；runner 接入仍明确留给后续，不把它写成已完成。
- 适配登记：实现前已写入 ADAPT-004，规定 30 个 `meta-val` 全量配对、诊断主指标 `furthest_floor`、bootstrap 95% CI、双侧 sign-flip、Holm 校正与五类护栏；临时诊断主指标不得事后切换。
- 实施：新增 `src/spire_rsi/gate.py` 与 `scripts/evaluate_gate.py`。门控强制官方 `meta-val` 30 种、零错误/完整 floor、拒绝缺/多/重复种子；输出逐候选均值差、95% CI、原始/校正 p、护栏明细与选择结果，多个完整候选同属一个 Holm 家族。
- 测试：新增 11 项门控测试。目标 `python -m pytest --disable-warnings tests\test_gate.py` → `11 passed in 0.42s`；全量 `python -m pytest --disable-warnings` → `640 passed in 3.98s`；`python -m ruff check src tests scripts\evaluate_gate.py` → `All checks passed!`；均退出码 0。
- 历史规则反检：用 B 与 B2 的 `meta-val` aggregate 运行 CLI，`selected=None complete=1/1`、退出码 0；配对均值差 `+0.0667`，95% CI `[-1.9667, 2.1667]`，Holm p `0.975`，tokens/game 相对 `+26.03%` 超过 25% 护栏，`not_eligible`。这是对历史结果的规则复核，不是新 M2 候选或新模型运行。
- 文档与决定：新增 `docs/M2-03-GATE.md`；更新 `docs/TASKS.md`、`docs/ADAPTATION-LOG.md`、`docs/M2-02-HARNESS-EDITS.md`。保留门控为 M2-03 默认规则；没有候选晋级，也不宣称 RSI 获得策略收益。
- 未完成：M2-00 仍待真实 RSI 外环调用；M2-04 谱系归档/持久性复测与 M2-05 D/E 对照待做；M3/M4 待做；Codex/MiniMax P 组臂继续因本机缺少对应 provider 单列阻塞。
- 下一步：按用户要求自动进入 M2-04，先设计可持久化的“候选—假设—父版本—门控结果—复测”事件记录，不启动新的模型批次。

### 2026-12-27 09:59 +08:00 | ADAPT-005 与 M2-04 谱系归档/复测记录
- 同步：本轮开始时上一增量 `c5bee15` 已通过本地代理正常推送；实现后运行 `scripts\sync_github.ps1 -Merge` → `worktree_clean=False`、`FETCH=ok`、`incoming_commits=0`、`MERGE=skipped_dirty`，退出码 2。工作树含本轮改动，未发生远端分叉；本轮没有启动模型批次。
- 适配登记：实现前写入 ADAPT-005。候选按追加式台账保存快照与理由；只有门控选中的候选、当前 baseline 和父版本一致才能晋级；持久性复测需至少一次后续晋级，且 baseline 必须等于晋级时 baseline；`retained` 复用 ADAPT-004 的 `eligible` 三态，不新增统计门限。
- 实施：新增 `src/spire_rsi/harness/lineage.py`。JSONL 事件写入前先在状态副本验证，成功后 `flush` + `fsync`；重放重建候选、版本、incumbent、评测、晋级和复测。事件含连续序号、UTC 时间、schema 版本和 id；根/候选分别校验父版本/禁用键，评测校验已注册引用与选择一致性，晋级与复测校验来源和顺序，重复登记/id/版本拒绝。
- 验证：新增 `tests/test_lineage.py` 13 项（含接入真实 `evaluate_gate` 报告、重启恢复、篡改选择、错误 baseline/父版本、复测时序、原 baseline 锁定、三态与坏 JSON/坏序号）。目标 `13 passed in 0.22s`；全量 `653 passed in 4.02s`；`python -m ruff check src tests scripts\evaluate_gate.py` → `All checks passed!`；均退出码 0。
- 文档与结论：新增 `docs/M2-04-LINEAGE.md`；更新 `docs/TASKS.md`、`docs/ADAPTATION-LOG.md`。M2-04 的归档/复测记录核心完成；单写者无文件锁、无外部签名/哈希链，且实际候选生成、runner 接入、真实晋级与复测仍待 M2-05/外环，不把夹具当实跑。
- Issue：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0；`ISSUE_UPDATED #3 local=进行中 4/6 close=False`，Open 3、Closed 2（#1/#2 已关闭，#3 M2 进行中，#4/#5 待办）。
- 下一步：进入 M2-05，把候选 artifact 接入实际 runner，运行 D/E 主实验臂并产生真实门控与复测记录；M2-00 仍待真实 RSI 外环调用，Codex/MiniMax P 组臂仍因本机缺少对应 provider 单列阻塞。

### 2026-12-27 10:33 +08:00 | M2-05 artifact 接入实际 LLM runner（D/E 两臂）
- 同步：本轮开始执行 `scripts\sync_github.ps1 -Merge` 退出码 0，`worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`，基线提交 `bc496de`；未发生远端分叉。
- 适配登记：新增 ADAPT-006，明确 D 只允许语言侧 `prompt/skills/memory/retrieval`，E 另允许 `tool_policy/control_flow/serializer`；新增公开运行时、runner 接线与独立输出目录；模型、采样、动作协议、种子、统计门限和学习规则不变。预算、互斥、泄漏边界与种子路径写入台账和 M2-05 报告。
- 实施：新增 `src/spire_rsi/harness/runtime.py`，实现 artifact 严格校验、按臂编译、kind/all 指引召回、system/user 公开输入组装、确定性公开工具解析与观测模式一致性检查；`run_llm_episode` 接受 artifact/arm，记录 harness 版本、策略 kind、元数据及每步 tool_output；`eval_llm_val.py` 支持 artifact 参数、独立 `m2-05-*` 输出和版本/模式恢复守卫。新增 `configs/harness/d-seed.json` 与 `e-seed.json`（版本分别 `h-7bb56b27490b7ffb`、`h-65181666de6f282b`）。
- 验证：目标 `tests/test_harness_runtime.py` → `8 passed in 0.05s`，退出码 0；全量 `python -m pytest --disable-warnings` → `661 passed in 4.70s`，退出码 0；`python -m ruff check src tests scripts\evaluate_gate.py scripts\eval_llm_val.py` → `All checks passed!`，退出码 0；D/E 种子可加载编译，元数据分别显示 D 无工具、E 有 `combat_budget` 与 `action_inventory`。
- 短烟测：通过 DSH 网关包装运行 E 臂 seed 2000，`--max-decisions 3`，输出 aggregate `n_errors=0`、3 决策、4 请求、1 次截断后修复、`INCOMPLETE`、`mean_furthest_floor=2.0`；决策 JSONL 含 `harness_version` 与公开工具输出。该短程只验证接线，不作为胜负、晋级或性能证据；未运行完整 D/E 批次。
- 文档：新增 `docs/M2-05-HARNESS-RUNTIME.md`，在 `docs/ADAPTATION-LOG.md` 完成 ADAPT-006，在 `docs/TASKS.md` 将 M2-05 标为进行中并拆分已完成/待完成，未将 runner 接入冒充完整实验。
- Issue：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0；Open 3、Closed 2；#3 仍为 `进行中 4/6`（M2-05 尚未完成，不改变计数/关闭状态），#1/#2 已关闭，#4/#5 待办。
- 未完成/阻塞：真实 RSI 外环生成 D/E 候选、完整 30 个 `meta-val` 种子配对、门控选择与持久性复测记录仍待完成；M2-00 仍待真实 `AdaptationJournal.record_round()` 调用；Codex/MiniMax P 组臂因本机缺少 provider 单列阻塞；M3/M4 待做。
- 下一步：补真实外环候选生成入口，并把 `record_round()` 接到每个候选 round；先以 D/E 种子及公开运行时跑完整配对或登记首轮无进展，再按 ADAPT-004 门控和 ADAPT-005 账本处理。

### 2026-12-27 10:55 +08:00 | EX Round 4.5：校准盲测与原版锚定侧栏 2×2 实测完成（50 次真实调用）
- **同步与隔离**：先 fast-forward 合并远端至 `901b8ec`（完整保留合作者 M1-04/07/08 及 M2-00～05 全部改动）；新增独立模块 `src/spire_rsi/explain/round45_eval.py`、`scripts/run_ex_round45.py`、`tests/explain/w6/test_round45_eval.py`，扩展 `general_knowledge.py` 的自伤/多段/首领开场回血/营火遗物标签，不改动合作者主线及旧 Round 4 逻辑。
- **样本与修复**：在排除 5 个 Round 3 开发局及 Round 4 已曝光 18 屏后的 97 个全新自然屏中抽取 12 屏 `B1` 盲测 + 6 屏 `B3` 原版锚定侧栏（另隔离 2 屏 `REG` 做 Round 4 典型错误定点回归）。彻底修复 `SKIP SKIP`、加入互斥单选声明、补全全部已持有遗物与药水的一行图鉴及营火升级参考，将 `max_tokens` 校准为 `low=4096` / `high=6144`。
- **真实实跑（DeepSeek 官方 `deepseek-flash`，50/50 HTTP 200，0 重试，共 126,865 tokens）**：
  - **B3 原版锚定侧栏（24/24 完整交付，0 截断，0 多选误读，0 遗物漏看）**：`R45-A`（`low/EX0`）TTFT P50 `2.01s`（`<=3s` 5/6）、`R45-B`（`low/EX2`）`2.47s`（4/6），但 `low` 档仍有 7 处轻度数值/机制口误（多为数错牌组总张数或漏看血量）；`R45-C`（`high/EX0`）`4.98s`、5/6 零错；**`R45-D`（`high/EX2`）TTFT P50 `4.41s`、全文 `5.34s`、6/6（100%）零机制/零战术/零遗漏错误**。两屏隔离回归 `REG-01`（`1.30s`）与 `REG-02` 均完全根除 Round 4 缺陷。
  - **B1 全新陌生盲测（20/24 有效交付，9 屏共同有效配对）**：诚实结果显示无附加手写规则的完整底稿 `EX0`（共同有效 Top-1 `55.6%`、Pairwise `68.2%`、Regret `1.245`）优于手写 L2 `EX2`（Top-1 `44.4%`、Pairwise `56.8%`、Regret `1.956`）；`L1` 幕次压力在 `B1-03` 带来正向纠偏，但手写谨慎型 L2 在 `B1-09` 把模型吓离 `欺凌`、在 `B1-12` 古神遗物事件误触发卡牌规则。
- **决策与验证**：确立 **侧栏 GO（将原版锚定紧凑协议 + 全遗物图鉴 + L0/L1 宏观知识 + 快/稳思考切换回流 `LLMAdvisor`）** 与 **手写 L2 进盲测 NO-GO（待多局自然反事实复现替代）**；详见 [ROUND45-EVAL-REPORT-2026-12-27.md](ex/ROUND45-EVAL-REPORT-2026-12-27.md)。无 Torch CI 匹配环境 `ruff check --no-cache .` 通过，全仓 `pytest -q` 669 项通过。

### 2026-12-27 11:05 +08:00 | EX Round 4.5 后续收口：修复古神遗物事件误触发与消费端回流
- **`spire-rsi` 精准修复**：基于 Round 4.5 逐例误差解剖，在 `src/spire_rsi/explain/general_knowledge.py` 禁止纯遗物 `EVENT` 屏（如古神开局）误触发卡牌抓牌 L2 规则，并新增 `mode="safe_macro"`（仅输出客观 L0/L1 与经核实资源/遗物条件，排除未校准手写卡牌 L2）；在 `src/spire_rsi/explain/round45_eval.py` 底稿显式补出整数 `牌组总张数`、`当前缺血量` 与 `是否满血`，并补齐对应回归单测（无 Torch CI 环境 Ruff 0 错，全仓 `pytest` 670 passed）。
- **`LLMAdvisor` 侧栏实盘回流**（本机应用仓，不改主臂或 Mod）：将 Round 4.5 验证通过的原版锚定紧凑快评提示词、显式牌组总张数/缺血量/药水栏边界/互斥单选/客观 L0-L1 宏观参考、`deepseek-flash` 原生 `reasoning_effort`（`low=4096` / `high=6144`）以及顶部栏与设置页「稳（高思考）/ 快（低思考）」手动切换接入 `LLMAdvisor`。

### 2026-12-27 11:10 +08:00 | ADAPT-007 逐决策延迟优化与 Codex/MiniMax CLI 配置

- 触发：ADAPT-006 的 E 臂 3 决策短烟测为 4 请求、17,950 tokens、124.892 秒 LLM / 126.601 秒墙钟，首答在 7,103 completion tokens 截断后重试；用户明确要求把每决策开销降下来，并把自优化从 prompt 扩到工具/控制流（规则树式选择器）。
- 适配登记：新增 ADAPT-007（影响层：推理预算与控制流）；记录 `inference` 默认/按 kind 预算、`bypass_forced_actions` 语义、控制变量与候选 v1–v5。未改模型、temperature、动作 schema、观测、种子或门限。
- 实施：`HarnessRuntime` 支持 `inference` 区段（effort none/low/medium/high/xhigh，max_tokens 64–8192，timeout 5–180）和仅当合法动作标签唯一/全相同时的零 LLM 旁路；`run_llm_episode` 按 kind 传参、记录逐决策请求预算与 `decision_source`，摘要累计 `deterministic_decisions`；不启用 artifact 时 B/C 行为不变。新增 `e-reflex-v1.json`–`e-reflex-v5.json`。
- 验证：`tests/test_harness_runtime.py` 11 项、客户端新增 none 推理测试；全量 `665 passed in 4.07s`，Ruff `All checks passed!`，退出码 0。网关探针确认 `reasoning_effort=none` 立即返回且 0 reasoning tokens；`minimal` 在 64-token 探针中截断。
- 烟测：v3（COMBAT medium/2048）30 决策 34,296 tokens / 129.35 秒 / 4 次非法已修复；v4（COMBAT medium/4096）30 决策 43,252 tokens / 206.36 秒 / 3 次非法；v5（COMBAT low/2048）30 决策 24,503 tokens / 76.96 秒 / 0 非法 / 0 fallback / floor 4。均为单 seed 短路径，不能据此宣称策略优于 incumbent。
- CLI：已安装 `@openai/codex@0.180.0` 与 `@minimax-ai/code@0.9.2`。Codex 通过 `CODEX_HOME=configs/p-group/codex-home`、直接 exe 顶层 `--no-daemon`、`wire_api="responses"` 连接同一 `deepseek-v4.1-flash`，非交互 exec 烟测退出码 0，输出 usage input 8,646 / cached 6,144 / output 45 / reasoning 33；尚无 Spire MCP 适配器。MiniMax custom provider `volcano-gateway` 的 `provider test` 返回 `available`，但 `mcode exec`/Agent 模式要求 MiniMax 账号登录，未完成 gameplay；不把 provider 连通测试当作 Agent 成功。
- 仓库卫生：Codex 运行态（SQLite、daemon、内置 skills 等）已移到 `artifacts/p-group/codex-home-runtime`，`configs/p-group/codex-home` 只保留 `config.toml`，避免把本机态提交进仓库。
- 文档与 Issue：更新 `docs/ADAPTATION-LOG.md`、`docs/TASKS.md`、`docs/M2-05-HARNESS-RUNTIME.md`；`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0，Open 3 / Closed 2，#3 仍为进行中 4/6。
- 未完成/阻塞：v5 仍需完整 30 个 `meta-val` 种子配对、M2-03 门控与 M2-04 谱系记录；真实 RSI 外环生成仍未接入；M2-00 仍待真实 `record_round()`；Codex/MiniMax 的 P 组对局适配器与 runner 未做；MiniMax Agent 登录未完成；M3/M4 待做。
- 下一步：为 v5 与下一版规则树/工具选择器候选准备同一门控协议，并先补 M2-00 的真实调用点；不把短烟测直接晋级。
- 同步与合并：推送前拉到远端 EX Round 4.5 两个提交（`f15fdd8`、`b17fbcf`），与本地 ADAPT-007 变更合并；解决 `docs/PROGRESS.md` 冲突并保留双方记录。合并后全量 `674 passed in 4.15s`，Ruff 通过，退出码 0。

### 2026-12-27 11:14 +08:00 | ADAPT-008 真实外环入口：门控→谱系→`record_round()` 接线

- 同步：本轮开始 `scripts/sync_github.ps1 -Merge` 退出码 0，工作区干净，`incoming_commits=0`，`MERGE=already_up_to_date`，HEAD `1c2d698`；无远端分叉。
- 适配登记：新增 ADAPT-008（影响层：外环编排/归档/反馈），明确外环不改变模型输入、动作选择、评分口径、门限与候选策略；所有门控轮次必须真实调用 `LineageArchive` 与 `AdaptationJournal`。
- 实施：新增 `src/spire_rsi/outer_loop.py`——`OuterLoop.record_gate()` 校验 pending review 与 stale baseline，先写谱系门控事件，仅谱系接受时晋级，再调用 `AdaptationJournal.record_round()`；`record_review()` 转发真实评审写入；`status()` 汇总 incumbent、无进展轮数、pending trigger 与 stopped。新增 `scripts/run_harness_rsi.py` 子命令 `init / register-candidate / record-gate / review / status`，从 artifact 与完整 aggregate 生成门控报告，拒绝把短烟测当门控。
- 验证：`tests/test_outer_loop.py` 3 passed；`python -m ruff check src/spire_rsi/outer_loop.py tests/test_outer_loop.py scripts/run_harness_rsi.py` 通过（All checks passed!，退出码 0）。真实 lineage run `artifacts/rsi-loop/m2-05-v5-gate` 已初始化：root `h-65181666de6f282b`，candidate `h-5d08fb2d4be173f8`，lineage_events=2，status pending=none。另行验证 `init` 后 `register-candidate` 能注册 parent=incumbent 的 v5（退出码 0）。
- 烟测（合成数据，仅接线）：用 30 个合成种子 aggregate 跑 `record-gate`，写入 `evt-000003`，incumbent 更新为 v5，journal rounds=1、trigger=none。明确不作为策略/门控证据。
- 全量回归：`python -m pytest --disable-warnings` → `677 passed in 4.12s`，退出码 0；`python -m ruff check src tests scripts\evaluate_gate.py scripts\eval_llm_val.py scripts\run_ex_round45.py scripts\run_harness_rsi.py` → `All checks passed!`，退出码 0。
- 文档与下一步：更新 `docs/ADAPTATION-LOG.md`（ADAPT-008）、`docs/TASKS.md`（M2-00/M2-05 状态与真实外环入口）；下一轮优先启动真实 E-seed 对 v5 的完整 30 种子配对评测（一个长任务），产出完整 aggregate 后调用 `record-gate`，再决定是否晋级；若仍不足则按停滞评审规则修改候选。

### 2026-12-27 11:17 +08:00 | 启动 E-seed 对 v5 的完整 30 种子配对评测

- 长任务：job `pwsh-4e358b4fff3642fc`，顺序执行 E-seed（`h-65181666de6f282b`）和 v5（`h-5d08fb2d4be173f8`）的 `meta-val` 30 种子评测，各 `--workers 8`，`IRONCLAD` / `ascension 10`；基线已有 seed 2000 的短记录，runner 会因其非终局而重跑。
- 输出：基线 `artifacts/llm-eval/m2-05-e-h-65181666de6f282b-meta-val`，候选 `artifacts/llm-eval/m2-05-v5-h-5d08fb2d4be173f8-meta-val`；日志 `artifacts/llm-eval/m2-05-e-seed-full.log`、`artifacts/llm-eval/m2-05-v5-full.log`。
- 约束：下一轮只检查该 job 与日志，不重复启动；完整 aggregate 产出后再用 `scripts/run_harness_rsi.py record-gate` 写入 ADAPT-008 的真实门控/谱系记录。

### 2026-12-27 11:31 +08:00 | ADAPT-009 公开状态规则树与确定性动作选择器

- 同步与现场：本轮 11:25 同步结果 `incoming_commits=0`、`MERGE=already_up_to_date`，基线 `d8775b5`，工作树干净；长任务 `pwsh-4e358b4fff3642fc` 仍在运行，11:29 日志显示 E-seed 的 seeds 2000–2007 仍在推进（step 约 60–80），只有 seed-2000 的非终局短摘要，v5 日志尚未生成。未重复启动任何长任务。
- 适配登记：本轮实现并补记 ADAPT-009，记录“每决策太慢、需要决策树式自优化工具而非纯 prompt”的触发证据、公开特征边界、E 专属规则、候选 v6 和待门控状态；后续变更先登记再实施。
- 实施：新增 `src/spire_rsi/harness/rules.py`，实现 `all/any/not` 规则树、公开观测/合法动作特征提取、`verb/prefix/contains` 动作选择器、首匹配和未命中回退；规则数量/节点/深度/类型/重复 id 均有编译期拒绝。`HarnessRuntime` 编译并暴露规则元数据；`spire_episode.py` 在强制动作旁路之后、LLM 调用之前应用规则，命中记录 `decision_source=harness_rule`、`rule_id`、`deterministic_decisions` 与 `rule_decisions`，未配置规则的 artifact 走原路径。E 臂专属，D 臂拒绝规则。
- 候选：新增 `configs/harness/e-rule-v6.json`（`h-accb89b91f9fb793`），在 v5 预算/强制旁路基础上加入 `lethal-block` 和 `free-attack` 两条保守规则。因 v5 尚未门控，v6 的 parent 保持种子 `h-65181666de6f282b`；v6 尚未注册或运行评测。
- 验证：`tests/test_harness_rules.py` 新增 15 项，目标 `tests/test_harness_rules.py + tests/test_harness_runtime.py` 为 `26 passed`；全量 `692 passed in 4.10s`，退出码 0；`ruff check .` 为 `All checks passed!`。本步没有新增模型调用，也没有把规则/候选写成已晋级收益。
- 决定与下一步：保留 ADAPT-009 引擎和待门控 v6。继续等待当前 E-seed→v5 的 30 种子顺序评测（基线仍在跑）；聚合后先运行真实 `record-gate`，再根据 v5 是否晋级选择 v6 的合法父版本并安排下一轮评测；M2-00/M2-05 仍保持未完成。

### 2026-12-27 11:55 +08:00 | 定时检查：E-seed 产出 6 个终局，v5 尚未开始

- 同步：运行 `scripts\sync_github.ps1 -Merge`，工作树干净；直连和脚本内代理均报 `FETCH=failed`，退出码 1；随后用 SOCKS5 重试 `git fetch origin`，TLS 握手失败，`HEAD..origin/main` 计数为 0（本地记录，不代表远端无新提交）。未发生覆盖、rebase 或强推。
- 长任务：`pwsh-4e358b4fff3642fc` 状态仍为 running，未重复启动。E-seed（`h-65181666de6f282b`）已有 6 个终局摘要：种子 2002–2007 均为 `LOSS`，种子 2002–2007 的 `furthest_floor` 分别为 24、17、17、17、11、14；决策数 97–196，token 约 19.2 万–38.7 万/局。seed-2000 跑到约 step 210，另外 2008–2012 在跑；v5 输出目录尚无摘要，顺序评测尚未进入 v5。
- 记录：更新 `docs/TASKS.md` 的 M2-05 状态和长任务进度；本轮没有新代码变更或新模型调用，E-seed 结果只作运行中观测，不用于门控或晋级。
- 下一步：继续只检查同一长任务；等 E-seed 30 局和 v5 30 局聚合后运行真实 `record-gate`。GitHub 同步失败留待下一轮重试；GitHub issue 已刷新（OPEN=3 CLOSED=2，#1/#2 closed，#3/#4/#5 open）。
- 推送：本轮本地提交生成后，SOCKS5 `127.0.0.1:10808`、HTTP `127.0.0.1:10808`、SOCKS5 `127.0.0.1:10809` 均推送失败（前两者 TLS connect error，后者 SOCKS5 拒绝）；提交保留在本地，下一轮重试。

### 2026-12-27 12:25 +08:00 | 定时检查：E-seed 16 个终局全 LOSS，v5 尚未开始

- 同步：`scripts\sync_github.ps1 -Merge` 返回 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`，但报告 `MERGE=blocked_diverged`，退出码 1。`git rev-list --left-right --count HEAD...origin/main` 为 `1 0`：本地仅领先 1 个提交（11:55 的检查点 `7391ab6`），远端没有新增提交。随后用 SOCKS5 推送成功，`origin/main` 从 `b8ed935` 更新到 `7391ab6`；未覆盖、rebase 或强推。
- 长任务：`pwsh-4e358b4fff3642fc` 仍为 running，未重复启动。E-seed（`h-65181666de6f282b`）已有 16 个终局摘要：种子 2000–2014、2017，结果全部 `LOSS`；`furthest_floor` 8–27，均值 15.63；token 约 10.0 万–63.7 万/局。日志显示 2015、2016、2018–2023 等种子仍在推进；v5 输出目录尚无摘要，顺序评测尚未进入 v5。
- 记录与判断：更新 `docs/TASKS.md` 的 M2-05 状态和长任务进度；本轮没有新代码变更或新模型调用。E-seed 仍是未完成聚合的运行中观测，不用于门控、晋级或性能收益结论。
- 下一步：继续只检查同一长任务；等 E-seed 30 局和 v5 30 局聚合后运行真实 `record-gate`。GitHub issue 已刷新（`OPEN=3 CLOSED=2`，#1/#2 closed，#3/#4/#5 open）。

### 2026-12-27 12:55 +08:00 | 定时检查：E-seed 26 个终局全 LOSS，v5 尚未开始

- 同步：`scripts\sync_github.ps1 -Merge` 返回 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`，`head=32fd878`，退出码 0。
- 长任务：`pwsh-4e358b4fff3642fc` 仍为 running，未重复启动。E-seed（`h-65181666de6f282b`）已有 26 个终局摘要，结果全部为 `LOSS`；`furthest_floor` 6–27，均值 13.54；每局 token 约 100,290–636,824。剩余 4 个种子仍在跑；v5 输出目录尚无摘要。
- 记录与判断：更新 `docs/TASKS.md` 的 M2-05 状态和长任务进度；本轮没有新代码变更或新模型调用。E-seed 仍未完成 30 局聚合，当前结果不用于门控或晋级。
- 下一步：继续只检查同一长任务；等 E-seed 和 v5 各完成 30 局并生成聚合后运行真实 `record-gate`。GitHub issue 已刷新（`OPEN=3 CLOSED=2`，#1/#2 closed，#3/#4/#5 open）。

### 2026-12-27 13:25 +08:00 | 定时检查：E-seed 29 个终局全 LOSS，仅 seed-2026 未完成

- 同步：`scripts\sync_github.ps1 -Merge` 返回 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`，`head=fc4e08e`，退出码 0。
- 长任务：`pwsh-4e358b4fff3642fc` 仍为 running，未重复启动。E-seed（`h-65181666de6f282b`）已有 29 个终局摘要，结果全部为 `LOSS`；`furthest_floor` 6–27，均值 13.90；每局 token 约 100,290–636,824。仅 seed-2026 仍在跑（约 step 310）；v5 输出目录尚无摘要，顺序评测尚未进入 v5。
- 记录与判断：更新 `docs/TASKS.md` 的 M2-05 状态和长任务进度；本轮没有新代码变更或新模型调用。E-seed 尚未完成 30 局聚合，当前结果不用于门控或晋级。
- 下一步：继续只检查同一长任务；等 E-seed 第 30 局和 v5 30 局聚合后运行真实 `record-gate`。GitHub issue 已刷新（`OPEN=3 CLOSED=2`，#1/#2 closed，#3/#4/#5 open）。

### 2026-12-27 13:55 +08:00 | E-seed 30 局完成，v5 已到 29/30

- 同步：`scripts\sync_github.ps1 -Merge` 返回 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`，`head=4cf65e3`，退出码 0。
- E-seed 完成：job `pwsh-4e358b4fff3642fc` 的 stdout 输出 `BASELINE_EXIT=0`，E-seed 目录已有 30 份终局摘要和 `aggregate.json`。聚合结果：30/30 完成、0 胜、30 负，`mean_furthest_floor=14.40`，每局 token 均值 297,846.23，平均 LLM 调用 11.32 秒，平均每局墙钟 1630.15 秒，批处理墙钟 7816.486 秒；invalid reply rate 3.896%，fallback rate 0.361%。
- v5 运行中：同一 job 顺序进入 v5；13:55 时 v5 已有 29 个终局摘要，全部 `LOSS`，`furthest_floor` 3–17，均值 9.28；每局 token 均值 94,321，决策数均值 79.5。仅 seed-2026 仍在跑，v5 的 `aggregate.json` 尚未生成。
- 记录与判断：本轮没有新代码变更；不重复启动批量任务，也不在 v5 未完成时提前写门控。E-seed 已完成但单臂结果不等于配对门控，v5 仍需完成剩余 seed 并聚合。
- 下一步：等待同一次 job 完成 v5 并生成 aggregate，随后用 E-seed 与 v5 两份完整 aggregate 运行真实 `record-gate`；GitHub issue 刷新结果见本轮提交。

### 2026-12-27 13:58 +08:00 | v5 完成并被真实门控拒绝；修复护栏方向；启动 v6 评测

- 同步：`scripts/sync_github.ps1 -Merge` 返回 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=4cf65e3`，退出码 0。
- 长任务完成：job `pwsh-4e358b4fff3642fc` 已结束，退出码 0（日志尾部显示两臂均产出 aggregate）。E-seed：30/30 完成、0 胜、30 负，平均最高楼层 14.40，invalid rate 3.896%，fallback rate 0.361%，每局 token 均值 297,846，每局墙钟 1,630 秒。v5：30/30 完成、0 胜、30 负，平均最高楼层 9.53，invalid rate 8.589%，fallback rate 1.829%，每局 token 均值 97,159，每局墙钟 376 秒。
- 真实门控：用两份完整 aggregate 运行 `record-gate`，round `m2-05-v5-e-seed-paired-1` 写入 `lineage:evt-000003`；`selected=None`、`promoted=false`、`rounds_without_progress=1`、`trigger=none`。配对均值差 -4.8667，95% CI [-7.0, -2.9333]，Holm p 0.00019998；`primary_difference_not_positive`、`primary_ci_lower_not_positive`。v5 成本显著更低但质量回退，不晋级。
- 反馈机制与记录：真实报告暴露 `_guardrail_checks` 对 invalid/fallback 误用 `delta >= -margin`，两项上升超限仍显示 passed；已按 ADAPT-010 修复为 `delta <= margin` 并新增 2 个拒绝测试。`tests/test_gate.py` 13 passed、全量 694 passed in 4.51s、Ruff 通过；修复后复算 v5 到 `artifacts/gates/m2-05-v5-corrected-gate.json`，selected 仍为 None 且正确列出两项 guardrail failed。为保持追加式台账，不手改 evt-000003，并在 ADAPT-010 说明其旧布尔字段的更正依据。
- 下一步执行：注册 v6 `h-accb89b91f9fb793`（parent=`h-65181666de6f282b`，lineage_events=4），启动唯一长任务 job `pwsh-fdf6a8979e84465b`，8 workers 跑 30 个 `meta-val` 种子；输出 `artifacts/llm-eval/m2-05-v6-h-accb89b91f9fb793-meta-val`，日志 `artifacts/llm-eval/m2-05-v6-full.log`。13:58 已见 seed 2000–2003/2006 的 step 1 日志，运行中。
- 判断与待办：v5 证明预算压缩能把成本降低约 2/3、墙钟降低约 3/4，但 floor 明显回退且协议/回退率变差，不能靠“更快”替代门控；v6 用规则树继续测试确定性工具能否在保持低成本的同时补救决策质量。D 臂、v6 门控、持久性复测仍未完成。
- 凭证/约束：未打印 token；不并行启动第二个长任务；不提交 artifacts/日志/模型。GitHub issue 已刷新：OPEN=3、CLOSED=2，仍为 #1/#2 closed，#3/#4/#5 open；M2 本地进度保持 4/6。

### 2026-12-27 14:25 +08:00 | v6 门控拒绝；归因长度截断；启动 v7 预算树评测

- 同步：初次 `scripts\sync_github.ps1 -Merge` 走本地代理重试后 `FETCH=failed`；稍后重试得到 `FETCH=ok`、`incoming_commits=0`、`MERGE=skipped_dirty`（因本轮文档尚在工作区）、退出码 1，`head` 保持 `3fcfc6d`。远端无新提交，稍后完成文档后统一提交推送。
- v6 完成与真实门控：v6（`h-accb89b91f9fb793`）30/30 完成、0 胜、30 负，平均最高楼层 `9.6667`（E-seed `14.40`），invalid rate `8.5616%`（E-seed `3.8961%`），fallback rate `1.1801%`；每局 token 均值 `84,654.63`，平均 LLM 调用 `4.31` 秒，每局墙钟 `338.15` 秒。真实 `record-gate` 写入 round `m2-05-v6-e-seed-paired-1`、`lineage:evt-000005`：`selected=None`、`promoted=false`、`rounds_without_progress=2`、`trigger=none`，incumbent 仍为 E-seed `h-65181666de6f282b`。
- 门控细节：配对均值差 `-4.7333`，95% CI `[-7.0333,-2.5333]`，raw/Holm p `0.0003`；拒绝原因 `primary_difference_not_positive`、`primary_ci_lower_not_positive`、`guardrail_failed:invalid_reply_rate`。invalid 增量 `+0.046655` 超过 0.02，fallback 增量 `+0.008194` 未超过 0.01；按 v6 数据即使只看护栏，invalid 也单独构成拒绝。
- 反馈归因（ADAPT-011）：逐条解析 v6 决策日志后确认，169 条 `invalid_attempts>0` 的决策全部为 `kind=2`（COMBAT），全部 `first_finish_reason=length`，样本为空文本或被截断到 `{`；v6 的 COMBAT 预算 `low/2048`，修复循环复用同一预算，所以重试无法解决长度截断。v5/v6 在成本大幅下降的同时 floor 均低于 E-seed，反馈机制要求换适配方向而不是继续同向压缩。
- 元数据核对：v6 另有 2,167 次 LLM、456 次 `harness_rule`、4 次 `harness_forced`；规则计数 `lethal-block=103`、`free-attack=353`。这些是触发计数，不直接等同收益。
- v7 候选（ADAPT-011）：创建 `configs/harness/e-rule-v7.json`，版本 `h-d20eab620a0c92da`、parent 为当前 incumbent seed `h-65181666de6f282b`。保留 v6 规则树/工具/强制旁路，仅重排预算：COMBAT/CARD_SELECT/EVENT `medium/4096/120`，CARD_REWARD/SHOP `low/2048/60`，REST/TREASURE `low/1024/45`，默认 `none/768/45`。`load_harness_artifact` 与 `compile_harness` 成功；`tests/test_harness_runtime.py + tests/test_harness_rules.py` 通过；`register-candidate` 返回 `registered=h-d20eab620a0c92da`、`lineage_events=6`。
- 启动：v7 作为当前唯一长任务，job `pwsh-2486aabf908f48d4`，8 workers、`meta-val` 30 种子；输出 `artifacts/llm-eval/m2-05-v7-h-d20eab620a0c92da-meta-val`，日志 `artifacts/llm-eval/m2-05-v7-full.log`。已确认 job 仍在运行、尚无新输出；下一轮只检查同一任务，不重复启动。
- 下一步：待 v7 30 局及 aggregate 完成后运行真实配对门控；若仍不晋级，`rounds_without_progress` 将到 3 并触发 REVIEW，届时必须先完成适配评审再生成下一轮。D 臂 30 种子、持久性复测、GitHub issue 刷新状态见本轮提交。

### 2026-12-27 14:55 +08:00 | v7 运行中：15/30，部分指标未改善

- 同步：`scripts\sync_github.ps1 -Merge` 返回 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=7873c5c`，退出码 0。
- 长任务进度：job `pwsh-2486aabf908f48d4` 仍在运行，当前唯一长任务。输出目录已有 15 个终局摘要（seed-2000 至 seed-2022 范围内的完成项），全部 `LOSS`，`furthest_floor` 范围 7–17、均值 `9.53`；已完成局共 1,181 个决策，其中确定性决策 210，`usage.requests=1,048`，invalid replies 94（按请求约 `8.97%`），tokens/game 约 `113,134`，平均 LLM 调用 `8.47` 秒。
- 协议诊断：对已有 `seed-*.jsonl`（含在跑局）检查到 1,557 条决策记录，其中 116 条 `invalid_attempts>0`；`first_finish_reason` 全为 `length`，按决策类型为 COMBAT 66、EVENT 31、CARD_SELECT 18、SHOP 1，前三类请求预算均为 `medium/4096`，SHOP 为 `low/2048`。这说明从 `low/2048` 提到 `medium/4096` 仍未消除长度截断；该结论来自部分运行日志，不用于门控统计。
- 核对：E-seed/v5/v6 的 30 局聚合与门控结果未变；外环状态仍为 `incumbent=h-65181666de6f282b`、`lineage_events=6`、`rounds_without_progress=2`、`pending_trigger=none`。v7 尚未生成完整 `aggregate.json`，未运行门控。
- 下一步：只检查同一 job，等 30/30 与 aggregate 后再运行真实配对门控；若 v7 仍不晋级，第 3 轮无进展将触发 REVIEW。本轮不启动第二个长任务，不改正在运行的 v7 artifact。
- 限制：15/30 的部分均值、token 和 invalid 指标不是最终门控数据；运行中种子可能继续写入日志，协议诊断计数是部分观测。

### 2026-12-27 15:16 +08:00 | v7 完成并被门控拒绝；三轮停滞评审完成；启动 v8 隔离规则树评测

- 同步：`scripts\sync_github.ps1 -Merge` 返回 `worktree_clean=False`、`FETCH=ok`、`incoming_commits=0`、`MERGE=skipped_dirty`，退出码 1；因本轮文档尚在修改而跳过合并，远端没有新提交，当前 `head=1f41d7c`。
- v7 完成：job `pwsh-2486aabf908f48d4` 已退出且日志显示 30 局完成；30/30、0 胜、30 负，平均 `furthest_floor=10.3333`（E-seed `14.40`），invalid reply rate `9.9958%`（237 次，E-seed `3.8961%`），fallback rate `1.4762%`（39 次），每局 tokens `130,483.23`、每局墙钟 `693.90` 秒，batch `2,814.415` 秒；共 2,642 个决策、2,371 次 LLM 请求。
- 真实门控：`m2-05-v7-detailed-gate.json` 生成后，`record-gate` 成功写入 `lineage:evt-000007`、round `m2-05-v7-e-seed-paired-1`：`selected=None`、`promoted=false`、`rounds_without_progress=3`、`trigger=review`、`pending_trigger=review`。配对均值差 `-4.0667`，95% CI `[-6.4333,-1.6333]`，Holm p `0.0031`；拒绝原因 `primary_difference_not_positive`、`primary_ci_lower_not_positive`、`guardrail_failed:invalid_reply_rate,fallback_rate`。v7 的 COMBAT/EVENT/CARD_SELECT 使用 `medium/4096` 仍有长度截断；预算提升没有恢复决策质量。
- 三轮停滞评审：按 ADAPT-012 执行 `run_harness_rsi.py review --choice revise_harness`，退出码 0。证据包含 v5 修正门控、v6/v7 detailed gate 与 `lineage:evt-000007`；评审输出 `choice=revise_harness`、`rounds_without_progress=0`、`pending_trigger=none`、`lineage_events=7`。结论：三轮失败均伴随推理预算压缩后的质量/协议回退，停止预算压缩主轴；延迟优化留待质量有正向信号后单独进行。
- v8 候选（ADAPT-012）：创建 `configs/harness/e-rule-v8.json`，版本 `h-18dac7a7ec9d5e32`，parent 为 incumbent seed `h-65181666de6f282b`。内容只在 E-seed 上加入 `lethal-block`/`free-attack` 两条规则；删除 `inference` 覆盖和 `bypass_forced_actions`，因此相对 E-seed 的唯一差异是规则树，推理使用基线 `xhigh/8192/180`。`load_harness_artifact`/`compile_harness` 校验输出 `version h-18dac7a7ec9d5e32 parent h-65181666de6f282b rules ('lethal-block','free-attack') compiled True`，退出码 0；`register-candidate` 返回 `registered=h-18dac7a7ec9d5e32`、`parent=h-65181666de6f282b`、`lineage_events=8`，退出码 0。
- 已启动当前唯一长任务：job `pwsh-90bbef4a6e3a405e`，8 workers、30 个 `meta-val` 种子，输出 `artifacts/llm-eval/m2-05-v8-h-18dac7a7ec9d5e32-meta-val`，日志 `artifacts/llm-eval/m2-05-v8-full.log`。启动后日志已出现 seed 2000–2007 的首批请求，job 状态为运行中；尚未有终局摘要，不能声称效果改善。
- 核对：E-seed/v5/v6/v7 的聚合与门控产物保持不变；v8 没有修改代码、观测、动作协议或冻结模型，只新增候选 artifact 与适配文档。当前仍无任何晋级候选，incumbent 仍为 E-seed。
- 验证：`tests/test_harness_runtime.py`、`tests/test_harness_rules.py`、`tests/test_outer_loop.py` 共 `29 passed`（退出码 0）；`git diff --check` 退出码 0；`run_harness_rsi.py status` 输出 `incumbent=h-65181666de6f282b`、`lineage_events=8`、`rounds_without_progress=0`、`pending_trigger=none`、`journal_events=4`。
- GitHub issue：刷新输出 `OPEN=3 CLOSED=2 ISSUES=5`；#1/#2 closed，#3/#4/#5 open。
- 下一步：只检查同一 v8 job，等 30/30 与 aggregate 后生成详细门控并写入真实 `record-gate`；若仍不晋级，按 ADAPT-012 优先检查规则覆盖率、规则动作质量和更广的公开工具/决策树，不重复预算压缩。D 臂、持久性复测、M3/M4 仍待完成。
- 限制：v8 尚未完成，首步日志只证明任务运行，不构成胜负、门控或延迟结论；本轮评审只解除停滞阻塞，不改变 incumbent。

### 2026-12-27 15:25 +08:00 | v8 基线预算评测运行中：尚无终局，保持单任务

- 同步：`scripts\sync_github.ps1 -Merge` 返回 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=ebc0151`，退出码 0。
- 长任务进度：当前唯一长任务仍为 job `pwsh-90bbef4a6e3a405e`（v8 `h-18dac7a7ec9d5e32`，8 workers）。输出目录已有 0 个 `seed-*.json` 终局摘要，`aggregate.json` 尚未生成；日志显示 seed 2000/2005/2006 等已推进到第 40–60 步，仍在正常采样。该进度来自运行日志，不是最终统计。
- 判断：v8 使用基线 `xhigh/8192/180`，单局决策与请求耗时显著高于 v7，因此约 9 分钟内没有终局符合预期；尚未观察到胜负、floor、invalid、fallback 或门控结果，不能判定规则树有效或无效。
- GitHub issue：执行 `scripts\sync_github_issues.ps1 -UpdateIssues`，退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open。
- 本轮操作：没有新代码或配置变更，没有重复启动评测，也没有改动正在运行的 v8 artifact；只同步、核对实际进度、更新文档与 issue。
- 下一步：继续只检查同一 v8 job，待 30/30 和 aggregate 后再生成 detailed gate 并执行真实 `record-gate`；若仍不晋级，按 ADAPT-012 检查规则覆盖率、规则动作质量与更广的公开工具/决策树，不重复预算压缩。

### 2026-12-27 15:55 +08:00 | v8 完成 10/30：部分样本 0 胜，仍无门控

- 同步：`scripts\sync_github.ps1 -Merge` 退出码 1；输出 `worktree_clean=True`、`direct_fetch=failed; retrying_with_local_proxy`、`FETCH=failed`。随后用 SOCKS5 和 HTTP 代理分别重试 `git fetch origin --prune`，均以退出码 128 失败（`TLS connect error: error:00000000:lib(0)::reason(0)`）。`git rev-list --left-right --count HEAD...origin/main` 为 `0 0`，但 `origin/main` 本次未刷新，不能据此确认远端没有新提交。
- v8 当前唯一长任务：job `pwsh-90bbef4a6e3a405e` 仍在运行。输出目录已有 10 个 `seed-*.json` 终局摘要（seed 2000、2001、2002、2004、2005、2006、2007、2008、2009、2012），最高完成 seed 为 2012；`aggregate.json` 未生成。
- 部分统计（仅已落盘 10 个种子）：全部 `result_name=LOSS`、0 胜；平均 `furthest_floor=9.9`；共 943 次决策，invalid replies 27（`2.8632%`）、fallback 1（`0.1060%`）、规则决策 145；每局平均 tokens `164,030.6`、平均墙钟 `898.16` 秒。10/10 个种子 `completed=True`、`truncated=False`。
- 判断：协议指标目前接近基线（E-seed invalid `3.90%`、fallback `0.36%`），但样本仍是较早完成的较短对局，0 胜且平均 floor 低于 E-seed `14.40`；这些数字只反映部分进度，不能作为质量、成本或门控结论。v8 使用基线预算，确认比 v7 慢，继续等待剩余 20 个种子。
- GitHub issue：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open。
- 本轮操作：没有重复启动任务、没有修改 v8 artifact 或运行参数；只核对产物、记录部分统计、刷新 issue 并更新文档。本地提交已创建；GitHub fetch 与 push 均因 TLS 连接错误失败，当前 `main` 相对 `origin/main` ahead 1，等待网络恢复后重试推送；未改动运行中的评测。
- 下一步：继续只检查同一 v8 job；下一周期先重试远端同步与推送；待 30/30 与 aggregate 后生成 detailed gate 并写入真实 `record-gate`。同步故障不改变评测结论，也不重启评测。

### 2026-12-27 16:25 +08:00 | v8 完成 21/30：仍为 0 胜，部分均值 11.29

- 同步：`scripts\sync_github.ps1 -Merge` 退出码 3，输出 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`。进一步核对：`git rev-list --left-right --count HEAD...origin/main` 为 `1 0`，且 `git merge-base --is-ancestor origin/main HEAD` 退出码 0，即 `origin/main` 是本地 `6ec02a0` 的祖先，不存在远端分叉或远端新提交；脚本的 `blocked_diverged` 来自本地未推送提交领先 1 个。
- 推送：对本地 `6ec02a0` 直接推送失败（connect github.com:443 超时），使用 `http://127.0.0.1:10808` 的 HTTP/1.1 代理重试失败（`TLS connect error`）。本轮未强推、未 rebase，本地领先继续保留等待网络恢复。
- v8 当前唯一长任务：job `pwsh-90bbef4a6e3a405e` 仍在运行；输出目录已有 21 个 `seed-*.json` 终局摘要，`aggregate.json` 未生成；日志显示 seed 2019/2023/2025/2027 等仍在推进。
- 部分统计（21 个已落盘种子）：全部 `result_name=LOSS`，0 胜、21 负；平均 `furthest_floor=11.2857`；共 2267 次决策，invalid 89（`3.9259%`）、fallback 6（`0.2647%`）；规则决策 361；每局平均 tokens `210,366.48`、平均墙钟 `1180.22` 秒。21/21 个种子 `completed=True`、`truncated=False`。
- 判断：invalid 已靠近基线 `3.90%`，fallback 低于基线 `0.36%`，但当前仍 0 胜、部分平均 floor `11.29` 低于 E-seed `14.40`。完赛种子仍偏向较短的失败局，且尚未完成 30/30 配对，不能据此判定 v8 失败或成功；继续等待剩余 9 个种子。
- GitHub issue：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open。
- 本轮操作：没有启动第二个长任务、没有修改 v8 artifact 或运行参数；只核对同步状态、实际产物与日志、刷新 issue 并更新文档。
- 下一步：继续只检查同一 v8 job；等 30/30 与 aggregate 后生成详细门控并执行真实 `record-gate`；网络恢复后先把本地领先的文档提交推送到 `origin/main`，再处理后续候选。

### 2026-12-27 16:55 +08:00 | v8 完成 29/30：最后一条仍在跑，推送恢复

- 同步：`scripts\sync_github.ps1 -Merge` 退出码 3，输出 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`；此时本地 `0010d58` 比 `origin/main` 领先 2 个提交，`origin/main` 是本地 HEAD 的祖先，无远端分叉。随后直接 `git push origin main` 成功（退出码 0，`e752d91..0010d58`），当前 `main...origin/main` 已同步，此前网络阻塞解除。
- v8 当前唯一长任务：job `pwsh-90bbef4a6e3a405e` 仍在运行。输出目录有 29 个 `seed-*.json` 终局摘要，`aggregate.json` 未生成；唯一剩余 seed 2027 的日志已到 step 150，仍有正常 LLM 请求。`job_output` 等待 120 秒后仍为 running。
- 部分统计（29 个已落盘种子）：全部 `result_name=LOSS`，0 胜、29 负；平均 `furthest_floor=11.9310`；共 3367 次决策，invalid 130（`3.8610%`）、fallback 9（`0.2673%`）；规则决策 561；每局平均 tokens `220,500.14`、平均墙钟 `1232.33` 秒；29/29 个种子 `completed=True`、`truncated=False`。
- 判断：invalid/fallback 已回到基线附近（E-seed `3.90%/0.36%`），但部分样本仍 0 胜、平均 floor 低于 E-seed `14.40`；由于最后 seed 2027 和 aggregate 尚缺，当前仍不能运行配对门控，也不能判定 v8 最终结果。
- GitHub issue：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open。
- 本轮操作：没有启动第二个长任务、没有修改 v8 artifact 或运行参数；只核对同步与状态、统计已落盘种子、刷新 issue、更新文档并推送。
- 下一步：继续只检查同一 v8 job；待 seed 2027 完成并生成 aggregate 后运行 30 种子配对 detailed gate，再执行真实 `record-gate`。若 v8 不晋级，按 ADAPT-012 转向规则覆盖率、规则动作质量与更强的公开工具/决策树。

### 2026-12-27 17:25 +08:00 | v8 仍为 29/30：最后一个种子进入长尾

- 同步：`scripts\sync_github.ps1 -Merge` 退出码 0，输出 `worktree_clean=True`、`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=2e2461f`；本地与 `origin/main` 已同步。
- v8 当前唯一长任务：job `pwsh-90bbef4a6e3a405e` 仍在运行；输出目录仍是 29 个 `seed-*.json`，`aggregate.json` 未生成。最后 seed 2027 的日志在检查时从 16:55 的 step 150 推进到 step 260（`[seed 2027]` 日志共 439 行），提交前复查已到 step 270；step 260 行显示该局累计 tokens `704,148`，仍在产生正常动作与 LLM 请求。
- 已落盘 29 个种子的统计保持不变：0 胜、29 负、平均 `furthest_floor=11.9310`、invalid `3.8610%`、fallback `0.2673%`、规则决策 561；没有新增终局摘要。
- 局限与风险：v8 批次于 15:16 启动，到本轮已超过 2 小时；已完赛种子摘要中的 `max_decisions=30000`，没有按种子设置墙钟或较小的决策上限，因此单个长对局可以把整个 30 种子批次拖成长尾。seed 2027 的 step 仍在前进，不能按卡死处理；本轮不改正在运行的 v8 参数，也不重启或另开同一评测。完成后应记录其实际 tokens/墙钟，并在后续实验中预先固定可复现的单种子上限。
- GitHub issue：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open。
- 本轮操作：只核对同步、job 与日志、刷新 issue、更新文档；没有启动第二个长任务，没有修改 v8 artifact 或运行参数。
- 下一步：继续只检查同一 v8 job；等最后 seed 完成并生成 aggregate 后运行 30 种子配对 detailed gate，再执行真实 `record-gate`。若下一周期日志仍无任何 step 前进，再检查请求超时与进程状态，但仍不重启正在运行的批次。

### 2026-12-27 17:35 +08:00 | v8 30/30 完成并门控拒绝；v9 规则动作排序启动

- 同步：`git fetch origin --prune` 直接退出码 1（`Recv failure: Connection was reset`）；使用本地 HTTP 代理重试仍退出码 1（`TLS connect error`）。本轮无法刷新 `origin/main`，因此不把本地 ahead/behind 当作远端已同步证据，也未做强推或 rebase。
- v8 完成：job `pwsh-90bbef4a6e3a405e` 退出码 0；30/30 完成，0 胜、30 负，平均 `furthest_floor=12.3333`（E-seed `14.40`）、最大 24；invalid `4.9421%`、fallback `0.3836%`；3,650 决策、3,197 请求、总 tokens `7,163,776`、每局 tokens `238,792.53`、每局墙钟 `1,340.84` 秒。seed 2027 最终 floor 24、283 决策、invalid 28、fallback 5、规则决策 36、tokens `769,272`、墙钟 `4,487.48` 秒。
- v8 详细门控：`artifacts/gates/m2-05-v8-detailed-gate.json` 退出码 0；配对均值差 `-2.0667`、95% CI `[-4.5333, 0.3667]`、raw/Holm p `0.1232`；判定 `not_eligible`，拒绝原因 `primary_difference_not_positive`、`primary_ci_lower_not_positive`、`holm_adjusted_p_above_alpha`。护栏全部通过：invalid 差 +0.01046、fallback 差 +0.000229、tokens 相对 -19.8269%、墙钟相对 -17.7475%、胜场差 0。
- 真实 `record-gate`：`round_id=m2-05-v8-e-seed-paired-1`、`evaluation_id=evt-000009`，`promoted=false`、`selected_candidate=null`、`trigger=none`、`rounds_without_progress=1`；incumbent 保持 `h-65181666de6f282b`；lineage_events 从 8 增至 9，journal_events 从 4 增至 5。
- v8 规则诊断：30 局 3,650 决策中 `harness_rule=597`（16.36%；`lethal-block=105`、`free-attack=492`），LLM=3,053；30 个种子均有规则命中。规则命中数与逐种子 floor 差的 Pearson r=0.209（n=30，仅描述性相关）。此前 `ActionSelector` 只按主机顺序返回首个匹配动作，攻击/格挡未按公开动作标签的伤害/格挡值排序，这是本轮规则动作质量改进的直接依据。
- 代码与测试（ADAPT-013）：`ActionSelector` 新增 `max_damage`、`max_block` 布尔排序约束，从公开合法动作标签解析 `Deal N damage`（含 `N times` 倍率）和 `Gain N Block`，取最高分值并在同分时保留主机顺序；无正分候选时回退 LLM。新增 v9 配置 `configs/harness/e-rule-v9.json`（`h-5e34a718f1a5b34d`，parent `h-65181666de6f282b`），保留 `lethal-block`/`free-attack` 并改用最高格挡/最高总伤害选择，新增 `end-turn-no-playables`（无手牌可出、无药水、存在 END_TURN 时确定性结束回合），推理预算仍为基线、未启用强制动作旁路。验证：全量 `700 passed in 4.75s`，Ruff `All checks passed!`；v9 注册后 `lineage_events=10`。
- 当前唯一长任务：job `pwsh-d41ecd23239945fd` 已启动，8 workers、30 个 `meta-val` 种子，输出目录 `artifacts/llm-eval/m2-05-e-h-5e34a718f1a5b34d-meta-val`，日志 `artifacts/llm-eval/m2-05-v9-full.log`。17:35 检查仍为 running，尚无终局摘要，日志最大 step 20，正常产生 LLM 动作。未启动其他长任务。
- 运行时观察：v9 日志中 `Twin Strike` 等动作标签以 `{HitCount:choose(2):twice|2 times}` 表示多段，当前 `max_damage` 只解析数字形式的 `N times`，因此这类多段攻击按首段计分；v8 的决策日志也有相同标签格式。为不改变运行中 v9 的行为，本轮未热改选择器，列为 v9 后的下一修正点。
- GitHub issue：`scripts\sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open。
- 提交与推送：本地提交已创建（v9 选择器、配置、测试与 v8/v9 文档记录）；`git push origin main` 直接连接 github.com:443 超时，经本地 HTTP 代理重试仍为 TLS 连接失败（退出码 1）。当前仅本地提交领先，`origin/main` 未刷新。
- 下一步：继续只检查同一 v9 job；待 30/30 与 `aggregate.json` 后生成详细配对门控并执行真实 `record-gate`。若 v9 仍不晋级，继续沿规则覆盖率与动作质量方向改进，先补齐 `{HitCount:...}` 动态多段攻击解析，再考虑目标感知的致死攻击/足额格挡判定。GitHub 网络恢复后补做 fetch 与 push。

### 2026-12-27 23:30 +08:00 | 每日汇总（补记于 2026-12-28 00:28）

- GitHub 同步：当日多次 fetch/push 受网络影响；本轮 00:27 `sync_github.ps1 -Merge` 得到 `FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`。本地 `HEAD...origin/main=1 0`，`origin/main` 是本地祖先（merge-base 退出码 0），无远端新提交；`blocked_diverged` 是脚本对本地 ahead 的标签，实际只需补推本地提交。
- 今日完成（均为 30/30、0 胜、30 负，完整 aggregate 且 0 error）：E-seed `mean_furthest_floor=14.40`、每局 297,846 tokens / 1,630 秒；v5 `9.53`、97,159 tokens / 376 秒；v6 `9.67`、84,655 tokens / 338 秒；v7 `10.33`、130,483 tokens / 694 秒；v8 `12.33`、238,793 tokens / 1,341 秒。v5/v6/v7/v8 均未通过真实配对门控；v8 配对差 -2.0667、95% CI [-4.5333,0.3667]、Holm p=0.1232，护栏全部通过，但主指标不通过，`rounds_without_progress=1`。
- 适配与工具：完成 ADAPT-010 护栏方向修复、ADAPT-012 三轮停滞评审（`revise_harness`，停止预算压缩）、ADAPT-013 规则动作排序（`max_damage`/`max_block`、`end-turn-no-playables`）；全量 700 tests、Ruff 通过；v9 注册后 `lineage_events=10`。
- 未决/阻塞：v9 首轮仅 5/30 完成即遇 25 局 HTTP 403，不能用于门控；00:26 以 4 workers 续跑。D 臂 30 种子与持久性复测未做；Codex P-group MCP 适配/runner 验证、MiniMax 登录修复待办；EX R4-02 复现与 Track B 暂缓。
- 成本观察：v5/v6/v7 以显著更低 token/墙钟换取更低质量；v8 回到接近基线成本，仍低于 E-seed tokens -19.8%、墙钟 -17.7%。v9 首轮 5 个完成局共 643,674 tokens、5 条 invalid、0 fallback，但受 403 截断，不形成完整成本结论。
- 次日下一步：完成 v9 续跑/聚合/门控；若仍不晋级，补齐 `{HitCount:...}` 动态多段解析与公开规划质量；再做 D 臂 30 种子与持久性复测。

### 2026-12-28 00:28 +08:00 | v9 首轮 HTTP 403；限额恢复后 4 workers 续跑

- 同步：`git status --short` 为空；`sync_github.ps1 -Merge` 输出 `FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`；`HEAD...origin/main=1 0`，`origin/main` 为本地祖先（merge-base 退出码 0），属本地领先一个提交，不按真实分叉处理。
- 首轮失败证据：job `pwsh-d41ecd23239945fd` 完成但退出码 1；`aggregate.json` 显示 `n_attempted=30`、`n_completed=5`、`n_errors=25`，完成种子为 2000/2001/2002/2006/2007，5 局全 LOSS，`mean_furthest_floor=8.8`、最大 13；457 决策、368 请求、总 tokens 643,674、invalid 5（1.36%）、fallback 0、总 episode 墙钟 3,360 秒、batch 847.96 秒。25 局错误均为 `LLMRequestError: LLM request returned HTTP 403: Consumer is forbidden`。因未形成 30/30，未运行详细门控或 `record-gate`，该 aggregate 仅作失败记录。
- 恢复与续跑：00:26 用同一 v9 artifact `configs/harness/e-rule-v9.json`、同一输出目录、4 workers 启动 job `pwsh-83e0a3b1546b471e`，日志 `artifacts/llm-eval/m2-05-v9-resume.log`；续跑跳过 5 个成功种子，并重跑 25 个 error 种子。00:28 检查：2003/2004/2005/2008 已进入决策流程，其中 2005 到 step 10，未再出现 403；尚无新的终局摘要。当前只保留这一个长任务。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；`OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；镜像 `docs/GITHUB-ISSUES.md` 已刷新到 2026-12-28 00:28，#3 进度仍为 4/6。
- 下一步：只检查同一续跑 job 至 30/30 和完整 `aggregate.json`，随后做详细配对门控与真实 `record-gate`；若 v9 仍不晋级，先补齐 `{HitCount:...}` 动态多段解析，再考虑目标感知的致死/格挡规则。D 臂与持久性复测仍待 v9 结束后再启动。

### 2026-12-28 00:55 +08:00 | v9 续跑至 9/30；403 未再出现

- 同步：`sync_github.ps1 -Merge` 退出码 0；`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=9785f74`，工作区 clean。
- 当前唯一长任务：job `pwsh-83e0a3b1546b471e` 仍为 running；日志最后更新 00:55:00。续跑已跳过首轮 5 个 LOSS 种子，并新增完成 2003/2004/2008/2009 四个种子（均 LOSS；floor 分别为 12/17/9/7），当前总完成 9/30。2005/2010/2011/2012 正在跑（检查时 2005 到 step 140、2010 到 step 50），日志未出现新的 HTTP 403 或非空 error；剩余 17 个种子待自动排队。
- 结果边界：首轮 `aggregate.json` 仍是 5/30、25 error 的旧快照（`n_completed=5`、`mean_furthest_floor=8.8`）；续跑结束前不会刷新完整 aggregate。当前 9 局不作为门控依据，也未执行 `record-gate`。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 00:55。
- 下一步：继续只检查同一 v9 job，至 30/30 与完整 aggregate 后再运行详细配对门控；当前无新阻塞，剩余种子仍在自动执行队列中。

### 2026-12-28 01:25 +08:00 | v9 续跑至 17/30；403 未再出现

- 同步：`sync_github.ps1 -Merge` 退出码 1；直接 fetch 失败，经本地代理重试仍为 `FETCH=failed`；`worktree_clean=True`，未合并、未改动远端，同步时本地 head `a18d7cb`。无法确认 `origin/main` 是否新增提交，不按分叉处理。
- 当前唯一长任务：job `pwsh-83e0a3b1546b471e` 仍为 running；日志最后更新 01:26:14。续跑新增完成 2003/2004/2005/2008/2009/2010/2011/2012/2013/2014/2015/2016 十二个原失败种子，均为 LOSS；总完成 17/30，2017/2018/2019/2020 在跑；日志无新 HTTP 403 或非空 error。未启动其他长任务。
- 结果边界：`aggregate.json` 修改时间仍为 2026-12-27 17:48:32，内容仍是首轮 5/30、25 error 的失败快照；续跑未结束，不能生成有效门控或晋级结论。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 01:25。
- 提交与推送：本轮文档提交已创建；直连 `git push` 退出码 128（`Recv failure: Connection was reset`），经代理重试仍退出码 128（`SSL_ERROR_SYSCALL`），未推送成功；工作区 clean，本地提交领先远端，未强推或 rebase，留待下一轮重试。
- 下一步：继续只检查同一 v9 job，凑齐 30/30 与完整 aggregate 后运行详细配对门控；GitHub fetch/push 留待下一轮重试。

### 2026-12-28 01:55 +08:00 | v9 续跑至 23/30；fetch 恢复、本地领先一个提交

- 同步：`sync_github.ps1 -Merge` 退出码 3；`FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`。`HEAD...origin/main=1 0`，且 `origin/main` 是本地祖先（merge-base 退出码 0）；实际是上一轮提交尚未推送造成的本地领先，不是分叉，未 rebase 或强推。
- 当前唯一长任务：job `pwsh-83e0a3b1546b471e` 仍为 running。续跑新增完成 2003/2004/2005、2008–2021、2023 共 18 个原失败种子，均为 LOSS；总完成 23/30；2022/2024/2025/2026 在跑，2027/2028/2029 待自动排队；日志无 HTTP 403 或非空 error。未启动其他长任务。
- 结果边界：首轮 `aggregate.json` 仍为 5/30、25 error 的失败快照（修改时间 2026-12-27 17:48:32）；续跑未结束，未生成完整聚合，未运行门控或 `record-gate`。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 01:55。
- 提交与推送：本轮文档提交已创建；直连 push 退出码 128（Connection was reset），经代理重试退出码 128（TLS connect error），未推送成功。当前本地领先 `origin/main` 2 个提交（上轮 `d1cdad2` 与本轮文档提交），工作区 clean；未强推或 rebase。
- 下一步：继续只检查同一 v9 job，凑齐 30/30 与完整 aggregate 后运行详细配对门控；本地领先提交继续留待推送重试。

### 2026-12-28 02:25 +08:00 | v9 续跑至 28/30；仅剩 2024/2028

- 同步：`sync_github.ps1 -Merge` 退出码 3；`FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`。`HEAD...origin/main=2 0`，且 `origin/main` 是本地祖先（merge-base 退出码 0）；实际是上两轮提交尚未推送造成的本地领先，不是远端分叉，未 rebase 或强推。
- 当前唯一长任务：job `pwsh-83e0a3b1546b471e` 仍为 running。续跑新增完成 2003–2005、2008–2023、2025–2027、2029 共 23 个原失败种子，均为 LOSS；总完成 28/30；2024/2028 仍在跑；日志无 HTTP 403 或非空 error。未启动其他长任务。
- 结果边界：首轮 `aggregate.json` 仍为 5/30、25 error 的失败快照，修改时间 2026-12-27 17:48:32；续跑尚未结束，未生成完整聚合，未运行门控或 `record-gate`。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 02:25。
- 下一步：继续只检查同一 v9 job；等最后两个种子和完整 aggregate 后立即运行详细配对门控，并执行真实 `record-gate` 与谱系记录。推送重试继续保留。

### 2026-12-28 02:36 +08:00 | v9 完成并被门控拒绝；v10 规则质量候选已注册启动

- 同步：`sync_github.ps1 -Merge` 退出码 1；直接 fetch 失败，经本地代理重试仍为 `FETCH=failed`；`worktree_clean=False`（本轮规则代码、测试与 v10 配置尚未提交），未改动远端，同步前 `HEAD...origin/main=0 0`。
- v9 终态：续跑 job `pwsh-83e0a3b1546b471e` 已完成，退出码 0；30/30、0 error、0 胜 30 负；平均 `furthest_floor=11.6667`（E-seed `14.40`），最大 28；invalid 116（4.0888%）、fallback 7（0.2171%）；3,225 decisions、2,837 requests；每局 tokens `195,101.13`、每局墙钟 `1,068.53` 秒，batch `7,393.08` 秒。
- v9 门控：详细门控 `artifacts/gates/m2-05-v9-detailed-gate.json` 配对均值差 `-2.7333`、95% CI `[-5.6333,0.3000]`、Holm p `0.0960`，拒绝原因为主指标差不为正、CI 下界不为正、Holm p 超阈值；invalid/fallback/token/wall 护栏全部通过。真实 `record-gate` 写入 `lineage:evt-000011`（round `m2-05-v9-e-seed-paired-1`），`selected=None`、`promoted=false`、`rounds_without_progress=2`、`pending_trigger=none`，incumbent 仍为 E-seed `h-65181666de6f282b`。
- v9 规则分析：COMBAT 2,192 决策中 `free-attack=373`、`lethal-block=124`、LLM=1,695；124 次强制格挡仅 4 次能用单张牌覆盖 incoming，120 次不足。3,225 决策中 174 个含动态 `{HitCount:choose(2):twice|2 times}` 标签（232 次），旧解析低估多段伤害。
- v10 实施（ADAPT-014）：补齐动态 HitCount 总伤害解析；新增 `has_lethal_attack`/`can_full_block` 与 `lethal` selector，仅在单敌人且公开伤害覆盖 HP+格挡时强制致死攻击；`lethal-block` 仅在单张格挡完全覆盖 incoming 时触发。规则顺序 `lethal-attack-single`、`lethal-block`、`free-attack`、`end-turn-no-playables`；`configs/harness/e-rule-v10.json` 版本 `h-3059eb30c6239d53`，parent 为 E-seed，注册返回 `lineage_events=12`。
- 验证：`python -m ruff check src tests` → `All checks passed!`、退出码 0；`$env:PYTHONPATH='src'; python -m pytest` → `706 passed in 4.23s`、退出码 0。v10 日志回放：规则命中 `lethal-attack-single=134`、`lethal-block=4`、`free-attack=349`、LLM=1,705；仅用于检查作用面，不作质量结论。
- 当前唯一长任务：v10 30 种子评测 job `pwsh-a75fcaff703447ae` 已启动；输出 `artifacts/llm-eval/m2-05-e-h-3059eb30c6239d53-meta-val`，日志 `artifacts/llm-eval/m2-05-v10.log`；启动后已看到 seed 2000–2003 的 start 记录。未启动其他长任务。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 02:36。
- 提交与推送：本轮规则代码、测试、v10 配置与文档已提交；直连 push 退出码 128（连接 github.com:443 超时），经本地代理重试退出码 128（`SSL_ERROR_SYSCALL`）；当前本地领先 `origin/main` 1 个提交，工作区 clean，未强推或 rebase，留待下一轮重试。
- 下一步：仅监控同一 v10 job，30/30 后生成详细配对门控，若被拒绝且 `rounds_without_progress=3` 则按规则进入停滞评审，不提前启动下一轮评测；GitHub 推送继续重试。

### 2026-12-28 02:55 +08:00 | 定时检查：v10 完成 2/30，远端已推送同步

- 同步：`sync_github.ps1 -Merge` 退出码 3；`FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`；`HEAD...origin/main=1 0`，原因是 v10 提交 `ce9d160` 尚未推送，不是远端分叉；工作区 clean，未 rebase 或强推。随后直连 `git push origin main` 退出码 0，推送 `9d9b3e2..ce9d160`，当前 `HEAD...origin/main=0 0`。
- 当前唯一长任务：job `pwsh-a75fcaff703447ae` 仍为 running。02:55 检查输出目录有 2 个终局摘要：seed 2000 `LOSS`、floor 7、72 decisions、14 rule decisions；seed 2002 `LOSS`、floor 17、117 decisions、13 rule decisions；累计 2/30、0 error、0 胜；seed 2001/2003/2004/2005 在跑；日志无 HTTP 403、`Consumer is forbidden`、Traceback 或 `LLMRequestError` 匹配。未启动其他长任务。
- 结果边界：当前仍是中间快照，未生成完整 aggregate，未运行详细门控或 `record-gate`；不以 2 局结果判断 v10 质量或成本。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 02:55。
- 下一步：继续只监控同一 v10 job；30/30 后生成详细配对门控；若被拒绝且 `rounds_without_progress=3`，按规则进入停滞评审；本轮检查记录随后提交并推送。

### 2026-12-28 03:25 +08:00 | 定时检查：v10 完成 7/30，0 error

- 同步：`sync_github.ps1 -Merge` 退出码 1；直连失败，经本地代理重试仍为 `FETCH=failed`；同步前工作区 clean、`HEAD...origin/main=0 0`，但因 fetch 失败无法确认远端是否有新提交，未合并、未 rebase、未强推。
- 当前唯一长任务：job `pwsh-a75fcaff703447ae` 仍为 running。03:25 检查输出目录有 7 个终局摘要：seed 2000/2001/2002/2003/2004/2005/2007 全部 `LOSS`，floor 依次 7/17/17/17/7/7/14；累计 7/30、0 error、0 胜，中间平均 floor 12.29；合计 837 decisions、123 rule decisions；seed 2008/2009/2010 在跑；日志无 HTTP 403、`Consumer is forbidden`、Traceback 或 `LLMRequestError` 匹配。未启动其他长任务。
- 结果边界：仍为中间快照，未生成完整 aggregate，未运行详细门控或 `record-gate`；不以 7 局结果判断 v10 质量或成本。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 03:25。
- 下一步：继续只监控同一 v10 job；30/30 后生成详细配对门控；若被拒绝且 `rounds_without_progress=3`，按规则进入停滞评审；本轮检查记录将提交并尝试推送。

### 2026-12-28 03:55 +08:00 | 定时检查：v10 完成 14/30，仍 0 error

- 同步：`sync_github.ps1 -Merge` 退出码 0；`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=01a880c`，工作区 clean，本地与远端一致。
- 当前唯一长任务：job `pwsh-a75fcaff703447ae` 仍为 running。03:55 检查输出目录有 14 个终局摘要：seed 2000–2012 除 2013 外及 2014 全部 `LOSS`，floor 范围 7–17、中间平均 12.2143；累计 14/30、0 error、0 胜；合计 1,694 decisions、235 rule decisions；seed 2013/2015/2016/2017 在跑（日志显示 2013 已到 step 80）；日志无 HTTP 403、`Consumer is forbidden`、Traceback 或 `LLMRequestError` 匹配。未启动其他长任务。
- 结果边界：仍为中间快照，未生成完整 aggregate，未运行详细门控或 `record-gate`；不以 14 局结果判断 v10 质量或成本。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 03:55。
- 下一步：继续只监控同一 v10 job；30/30 后生成详细配对门控；若被拒绝且 `rounds_without_progress=3`，按规则进入停滞评审；本轮检查记录将提交并尝试推送。

### 2026-12-28 04:25 +08:00 | 定时检查：v10 完成 19/30，仍 0 error

- 同步：`sync_github.ps1 -Merge` 退出码 1；直连失败，经本地代理重试仍为 `FETCH=failed`；同步前工作区 clean、`HEAD...origin/main=0 0`，但因 fetch 失败无法确认远端是否有新提交，未合并、未 rebase、未强推。
- 当前唯一长任务：job `pwsh-a75fcaff703447ae` 仍为 running。04:25 检查输出目录有 19 个终局摘要：seed 2000–2018 全部 `LOSS`，floor 范围 6–17、中间平均 11.6842；累计 19/30、0 error、0 胜；合计 2,112 decisions、294 rule decisions；seed 2019–2022 在跑；日志无 HTTP 403、`Consumer is forbidden`、Traceback 或 `LLMRequestError` 匹配。未启动其他长任务。
- 结果边界：仍为中间快照，未生成完整 aggregate，未运行详细门控或 `record-gate`；不以 19 局结果判断 v10 质量或成本。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 04:25。
- 提交与推送：本轮检查记录已提交；直连 push 退出码 128（连接重置），本地代理 push 与一次重试均为退出码 128（TLS connect error）；当前本地领先 `origin/main` 1 个提交，工作区 clean，未强推或 rebase，留待下一轮重试。
- 下一步：继续只监控同一 v10 job；30/30 后生成详细配对门控；若被拒绝且 `rounds_without_progress=3`，按规则进入停滞评审。

### 2026-12-28 04:55 +08:00 | 定时检查：v10 完成 24/30，推送仍受阻

- 同步：`sync_github.ps1 -Merge` 退出码 1；直连失败，经本地代理重试仍为 `FETCH=failed`；同步前工作区 clean、`HEAD...origin/main=1 0`（上轮提交 `5dca9cc` 未推送），未合并、未 rebase、未强推。
- 当前唯一长任务：job `pwsh-a75fcaff703447ae` 仍为 running。04:55 检查输出目录有 24 个终局摘要：seed 2000–2021 与 2023–2024 全部 `LOSS`，floor 范围 6–17、中间平均 11.9583；累计 24/30、0 error、0 胜；合计 2,738 decisions、408 rule decisions；seed 2022/2025/2026/2027 在跑、2028/2029 未开始；日志无 HTTP 403、`Consumer is forbidden`、Traceback 或 `LLMRequestError` 匹配。未启动其他长任务。
- 结果边界：仍为中间快照，未生成完整 aggregate，未运行详细门控或 `record-gate`；不以 24 局结果判断 v10 质量或成本。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 04:55。
- 提交与推送：本轮检查记录已提交；直连 push 退出码 128（连接超时），本地代理 push 退出码 1（TLS connect error / remote end hung up）；当前本地领先 `origin/main` 2 个提交（上轮 `5dca9cc` 与本轮），工作区 clean，未强推或 rebase，留待下一轮重试。
- 下一步：继续只监控同一 v10 job；30/30 后生成详细配对门控；若被拒绝且 `rounds_without_progress=3`，按规则进入停滞评审。

### 2026-12-28 05:25 +08:00 | 定时检查：v10 完成 27/30

- 同步：`sync_github.ps1 -Merge` 退出码 1；直连失败，经本地代理重试仍为 `FETCH=failed`；同步前工作区 clean、`HEAD...origin/main=2 0`（上两轮提交 `5dca9cc`、`6b8726a` 未推送），未合并、未 rebase、未强推。
- 当前唯一长任务：job `pwsh-a75fcaff703447ae` 仍为 running。05:25 检查输出目录有 27 个终局摘要：seed 2000–2025 与 2028 全部 `LOSS`，floor 范围 6–27（seed 2022 floor 27），中间平均 12.2963；累计 27/30、0 error、0 胜；合计 3,250 decisions、498 rule decisions；seed 2026/2027/2029 在跑；日志无 HTTP 403、`Consumer is forbidden`、Traceback 或 `LLMRequestError` 匹配。未启动其他长任务。
- 结果边界：仍为中间快照，未生成完整 aggregate，未运行详细门控或 `record-gate`；不以 27 局结果判断 v10 质量或成本。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 05:25。
- 提交与推送：本轮检查记录已提交；直连 push 退出码 128（Recv failure: Connection was reset），本地代理 push 退出码 128（TLS connect error）；当前本地领先 `origin/main` 3 个提交，工作区 clean，未强推或 rebase，留待下一轮重试。
- 下一步：继续只监控同一 v10 job；30/30 后生成详细配对门控；若被拒绝且 `rounds_without_progress=3`，按规则进入停滞评审。

### 2026-12-28 05:55 +08:00 | 定时检查：v10 完成 29/30，等待最后一个种子

- 同步：`sync_github.ps1 -Merge` 退出码 3；`FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`；同步前工作区 clean、`HEAD...origin/main=3 0`（此前三轮提交未推送），远端无新增提交，未合并、未 rebase、未强推。随后直连 push 退出码 128（Recv failure: Connection was reset），本地代理 push 退出码 128（TLS connect error），当前本地仍领先 3 个提交。
- 当前唯一长任务：job `pwsh-a75fcaff703447ae` 仍为 running。05:55 检查输出目录有 29 个终局摘要：seed 2000–2026、2028、2029 全部 `LOSS`，floor 范围 6–29（seed 2026 floor 29），中间平均 12.8276；累计 29/30、0 error、0 胜；合计 3,648 decisions、542 rule decisions；仅 seed 2027 在跑，日志到 step 270；日志无 HTTP 403、`Consumer is forbidden`、Traceback 或 `LLMRequestError` 匹配。未启动其他长任务。
- 结果边界：仍为中间快照，未见完整 aggregate，未运行详细门控或 `record-gate`；不以 29 局结果判断 v10 质量或成本。
- GitHub issue：`scripts/sync_github_issues.ps1 -UpdateIssues` 退出码 0；输出 `OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 05:55。
- 提交与推送：本轮检查记录已提交；直连 push 退出码 128（连接超时），本地代理 push 退出码 128（TLS connect error）；当前本地领先 `origin/main` 4 个提交，工作区 clean，未强推或 rebase，留待下一轮重试。
- 下一步：继续只监控同一 v10 job；2027 完成后读取完整 aggregate 并生成详细配对门控；若被拒绝且 `rounds_without_progress=3`，按规则进入停滞评审。

### 2026-12-28 06:05 +08:00 | v10 完成并被门控拒绝；第三次停滞评审完成；D 臂启动

- 同步：本轮开始时 `HEAD...origin/main=4 0`（前四轮 docs 提交未推送）；此前直连与本地代理均失败，未合并、未 rebase、未强推。D 臂启动与文档提交后的推送在文末另记。
- v10 终态：30/30、0 error、0 胜 30 负，`mean_furthest_floor=13.1667`、`max=29`；invalid rate 4.8718%、fallback rate 0.5330%；每局 tokens 264,290.43、每局墙钟 1,442.26 秒，batch elapsed 12,397.09 秒；模型仅 `deepseek-v4-1-flash-261214`，artifact `h-3059eb30c6239d53`。规则决策日志计数 580/3,940（14.72%）：`free-attack=455`、`lethal-attack-single=122`、`lethal-block=3`。日志无 HTTP 403/Consumer is forbidden/Traceback/LLMRequestError。
- 详细门控：`artifacts/gates/m2-05-v10-detailed-gate.json`，`decision=not_eligible`；配对均值差 -1.2333、95% CI [-3.6341666667, 1.2333333333]、raw/Holm p 0.3501649835；拒绝原因 `primary_difference_not_positive`、`primary_ci_lower_not_positive`、`holm_adjusted_p_above_alpha`；win/invalid/fallback/token/wall 护栏全部通过。与 E-seed 相比均值仍低，且 0 胜。
- 真实外环：`record-gate` 退出码 0，写入 `lineage:evt-000013`（round `m2-05-v10-e-seed-paired-1`），`selected=None`、`promoted=false`、`rounds_without_progress=3`、`trigger=review`；incumbent 仍为 E-seed `h-65181666de6f282b`。随后执行 `review`，退出码 0，`choice=revise_harness`，记录停止窄致死规则迭代并转向 D/E 控制与更广公开规划工具，评审后 `rounds_without_progress=0`、`pending_trigger=none`（ADAPT-015）。
- 新长任务：唯一长任务 D 臂 job `pwsh-3f28118d99ce422c` 已启动，命令使用 `eval_llm_val.py --harness-artifact configs\harness\d-seed.json --harness-arm D --limit 30 --workers 4`、输出 `artifacts/llm-eval/m2-05-d-h-7bb56b27490b7ffb-meta-val`、日志 `artifacts/llm-eval/m2-05-d-seed-full.log`；启动后尚未有终局结果。
- GitHub issue：`sync_github_issues.ps1 -UpdateIssues` 退出码 0；`OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 刷新到 06:05。
- 结果边界：v10 不晋级，成本下降只通过护栏，不代表质量提升；D 臂刚刚启动，不能提前判断 D/E 差异。持久性复测仍待做。
- 下一步：只监控 D 臂同一 job；30/30 后聚合并与 E-seed/D-seed 做对照，再决定下一候选（更广公开规划工具/决策树）；继续定时刷新 issue、文档并重试推送。
- 提交与推送：本轮文档提交 `cfff9c8`（含 ADAPT-015、v10 门控/评审、D 臂启动记录）；直连 `git push origin main` 退出码 0，`origin/main` 已与本地同步（`rev-list` 0/0），此前四轮积压提交一并推送成功。

### 2026-12-28 06:25 +08:00 | 定时检查：D 臂运行中，尚无终局摘要

- 同步：`sync_github.ps1 -Merge` 退出码 0；`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=f91c91a`，工作区 clean，本地与远端一致。
- 当前唯一长任务：job `pwsh-3f28118d99ce422c` 仍为 running；输出目录尚无 `seed-*.json` 终局摘要（0/30）。日志显示 seed 2000/2001/2002/2003 已分别推进到约 step 130/130/120/90，单步累计 tokens 约 19 万–23 万；日志无 HTTP 403、`Consumer is forbidden`、Traceback、`LLMRequestError` 或 `ERROR` 匹配。未启动其他长任务。
- 结果边界：D 臂仍为进行中的中间快照，不能判断 D/E 差异或成本；等待完整 30 局聚合后再分析。
- GitHub issue：`sync_github_issues.ps1 -UpdateIssues` 退出码 0；`OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 06:25。
- 下一步：继续只监控同一 D 臂 job；完成 30/30 后生成 aggregate 并做 D/E 对照；本轮记录提交并推送。

### 2026-12-28 06:55 +08:00 | 定时检查：D 臂完成 5/30，均 LOSS

- 同步：`sync_github.ps1 -Merge` 退出码 1；直连 fetch 失败，经本地代理重试仍为 `FETCH=failed`；同步前工作区 clean、`HEAD...origin/main=0 0`，但因 fetch 失败无法确认远端是否有新提交，未合并、未 rebase、未强推。
- 当前唯一长任务：job `pwsh-3f28118d99ce422c` 仍为 running。06:55 输出目录有 5 个终局摘要：seed 2000 `LOSS` floor 24、2001 `LOSS` 17、2002 `LOSS` 17、2003 `LOSS` 17、2005 `LOSS` 7；累计 5/30、0 error、0 胜，中间平均 floor 16.40。seed 2003 摘要显示 decisions=199、error=None；日志中 seed 2004/2006/2007/2008 在跑，日志无 HTTP 403、`Consumer is forbidden`、Traceback、`LLMRequestError` 或 `ERROR` 匹配。未启动其他长任务。
- 结果边界：仍为 5 局中间快照，样本少且尚未完成 30/30，不能据此判断 D 优于 E-seed；需等待完整聚合与 D/E 对照，也不以中间均值作晋级证据。
- GitHub issue：`sync_github_issues.ps1 -UpdateIssues` 退出码 0；`OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 06:55。
- 下一步：继续只监控同一 D 臂 job；30/30 后生成 aggregate 并做 D/E 对照；下一轮重试同步与推送。
- 提交与推送：本记录已提交到本地 `main`；直连 push 退出码 128（`Recv failure: Connection was reset`），本地代理 push 退出码 128（`SSL_ERROR_SYSCALL`）；当前本地领先 `origin/main` 1 个提交，未强推或 rebase，留待下一轮重试。

### 2026-12-28 07:25 +08:00 | 定时检查：D 臂完成 12/30，同种子暂时低于 E-seed

- 同步：`sync_github.ps1 -Merge` 退出码 3；`FETCH=ok`、`incoming_commits=0`、`MERGE=blocked_diverged`；同步前工作区 clean，本地领先 `origin/main` 1 个提交（上轮记录提交），远端无新增提交，未合并、未 rebase、未强推。
- 当前唯一长任务：job `pwsh-3f28118d99ce422c` 仍为 running。07:25 输出目录有 12 个终局摘要（seed 2000–2011）全部 `LOSS`、0 error：floor 依次 24/17/17/17/17/7/11/7/9/7/7/7，累计 12/30、0 胜，中间平均 floor 12.25；seed 2000–2011 的 decisions 合计 1,458。日志中 seed 2012–2015 在跑；日志无 HTTP 403、`Consumer is forbidden`、Traceback、`LLMRequestError` 或 `ERROR` 匹配。未启动其他长任务。
- 同种子描述性对照：对同一 12 个种子，D 均值 12.2500、E-seed 均值 17.0833，平均配对差 D-E = -4.8333（逐种子差 2000:-1、2001:-10、2002:-7、2003:0、2004:0、2005:-10、2006:0、2007:-7、2008:-8、2009:-4、2010:-4、2011:-7）。这是中间快照，不是最终 30 种子门控结果，不能据此晋级或判定 D 臂完成。
- GitHub issue：`sync_github_issues.ps1 -UpdateIssues` 退出码 0；`OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 07:25。
- 下一步：继续只监控同一 D 臂 job；30/30 后生成 aggregate 并做正式 D/E 对照；同步/推送留待重试。

### 2026-12-28 07:55 +08:00 | 定时检查：D 臂完成 17/30，仍全部 LOSS

- 同步：`sync_github.ps1 -Merge` 退出码 0；`FETCH=ok`、`incoming_commits=0`、`MERGE=already_up_to_date`、`head=4d4f58b`，工作区 clean、本地与远端一致。
- 当前唯一长任务：job `pwsh-3f28118d99ce422c` 仍为 running。07:55 输出目录有 17 个终局摘要，全部 `LOSS`、0 error；新增 seed 2012 floor 14（104 决策）、2013 17（101）、2014 17（155）、2015 17（142）、2017 8（86）；累计 17/30、0 胜，中间平均 floor 12.9412，17 局决策合计 2,054。日志中 seed 2016/2018/2019/2020 在跑；日志无 HTTP 403、`Consumer is forbidden`、Traceback、`LLMRequestError` 或 `ERROR` 匹配。未启动其他长任务。
- 同种子描述性对照：对同一 17 个种子，D 均值 12.9412、E-seed 均值 15.7059，平均配对差 D-E = -2.7647；2012 与 2014 D 高于 E（+5、+6），其余多为持平或低于 E。这是中间快照，不是最终 30 种子门控结果，不能据此晋级或判定 D 臂完成。
- GitHub issue：`sync_github_issues.ps1 -UpdateIssues` 退出码 0；`OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 07:55。
- 下一步：继续只监控同一 D 臂 job；30/30 后生成 aggregate 并做正式 D/E 对照；本轮记录提交并尝试推送。

### 2026-12-28 08:25 +08:00 | 定时检查：D 臂完成 19/30，仍全部 LOSS

- 同步：`sync_github.ps1 -Merge` 退出码 0；直连 fetch 失败后本地代理 fetch 成功，`incoming_commits=0`、`MERGE=already_up_to_date`、`head=c6c2fa5`，工作区 clean、本地与远端一致。
- 当前唯一长任务：job `pwsh-3f28118d99ce422c` 仍为 running。08:25 输出目录有 19 个终局摘要，全部 `LOSS`、0 error；新增 seed 2018 floor 5（47 决策）、2019 floor 11（122）；累计 19/30、0 胜，中间平均 floor 12.4211，19 局决策合计 2,223。日志中 seed 2016 已到 step 290，2020/2021/2022 仍在跑；日志无 HTTP 403、`Consumer is forbidden`、Traceback、`LLMRequestError` 或 `ERROR` 匹配。未启动其他长任务。
- 同种子描述性对照：对同一 19 个种子，D 均值 12.4211、E-seed 均值 14.7895，平均配对差 D-E = -2.3684；2012/2014/2019 的 D 高于 E，2018 低 1，其余多为持平或低于 E。这是中间快照，不是最终 30 种子门控结果，不能据此晋级或判定 D 臂完成。
- GitHub issue：`sync_github_issues.ps1 -UpdateIssues` 退出码 0；`OPEN=3 CLOSED=2 ISSUES=5`，#1/#2 closed、#3/#4/#5 open；`docs/GITHUB-ISSUES.md` 已刷新至 08:25。
- 下一步：继续只监控同一 D 臂 job；30/30 后生成 aggregate 并做正式 D/E 对照；下一轮重试同步与推送。
- 提交与推送：本记录已提交到本地 `main`；直连 push 退出码 128（`Recv failure: Connection was reset`），本地代理 push 退出码 128（`TLS connect error: error:00000000:lib(0)::reason(0)`）；当前本地领先 `origin/main` 1 个提交，未强推或 rebase，留待下一轮重试。

### 2026-12-28 08:38 +08:00 | 用户要求暂停；D 臂中止于 23/30

- 暂停动作：删除 30 分钟定时 `schedule-15a742e9-740b-4872-82af-f069acb3506b` 与每日 23:30 定时 `schedule-6f2eb05b-ba47-47b6-9ac3-1bb0be6f5f94`（`schedule_list` 现在为空）；向唯一长任务 D 臂 job `pwsh-3f28118d99ce422c` 发送取消，状态确认 `killed`（用户要求暂停，便于检查当前进展）；暂停期间不自动开始下一步。
- 暂停快照：D 臂已完成 23 个终局摘要（seed 2000–2022），全部 `LOSS`、0 error、0 胜，平均 floor 14.2609；同一 23 个种子 E-seed 均值 14.2174，描述性 D-E=+0.0435（非最终 30 种子门控，不作晋级依据）；7 个种子未完成。未完成种子的在跑中间状态可能丢失，恢复时从同一输出目录跳过已完成摘要重跑。
- 版本状态：本地提交 `506b321`（19/30 检查记录）此前直连与代理推送均失败，仍领先 `origin/main` 1 个提交；未强推、未 rebase。`docs/PROGRESS.md` 此前仅记录至 19/30，本条补记暂停快照。

### 2026-12-28 16:17 +08:00 | 修复决策粒度过细与 LLM 调用延迟（混合调度烟测）

- 起因：用户要求先修复“决策粒度太细，调用太慢”。原 E-seed 每个主机原子决策调用一次 LLM；同 seed 2000 为 299 决策、306 请求、3,297.40 秒。D 臂日志中 COMBAT 约占 68% 决策，说明耗时集中在战斗内出牌/目标选择等低层步骤。
- 实现（ADAPT-016）：新增 `macro.py` 的 `ActionExecutor`/`SpireNetExecutor`/`MacroPolicy`；`run_llm_episode` 每步仍让 SpireNet 生成执行提案以保持 PPO 历史一致，但只在 `CARD_REWARD,EVENT,SHOP,REST` 等战略决策类型调用冻结 LLM，其余由 SpireNet 执行。新增决策来源 `macro_executor`、混合臂策略类型 `llm_macro_hybrid` 和调用/执行计时计数；评测 CLI 增加 `--macro-executor spirenet`、`--macro-llm-kinds`，并禁止混合臂与普通 LLM 摘要混跑。纯 LLM 默认路径保持不变。
- 烟测：seed 2000 混合臂完成 388 决策，LLM 实际选择 40 次、请求 41 次（含 1 次修复），执行器提案 388 次、执行 348 次；`avg_llm_seconds=10.602`、`executor_seconds=37.884`、墙钟 `477.838` 秒，结果 `LOSS`、floor 25。同 seed E-seed 为 306 请求、3,297.403 秒、floor 25；墙钟约降 85.5%、请求约降 86.6%。该单种子结果只验证调度/延迟路径，不是 30 种子质量结论或晋级证据。
- 验收：新增 `tests/test_llm_macro.py` 覆盖类型过滤、最高概率合法动作、非法行与元数据；全量 pytest `709 passed`，Ruff `All checks passed!`。未启动新的 30 种子长任务，自动化保持暂停。
- 限制：混合臂额外使用 SpireNet 执行器，不能当作纯 LLM 基线或与 E-seed 直接归因；30 种子完整评测、正式配对门控和单独报告仍待用户指示。下一步先确认该调度架构是否满足延迟预期，再决定是否降低战略调用频率或进入专用策略模型/蒸馏。

### 2026-12-28 16:47 +08:00 | 撤回 SpireNet 原子执行器方向，转回 LLM 战略层方案

- 评审结论：用户指出让 SpireNet 执行原子动作会使 LLM 成为 SpireNet 的枷锁，违背“LLM 负责战略节点，低层自动化负责日常动作”的设计理念；该方向不进入主方案，也不作为旗舰对照。
- 记录更新：`docs/ADAPTATION-LOG.md` 的 ADAPT-016 标记为方向已撤回并保留历史；`docs/TASKS.md` 的 M3-04 改为“战略层与低层自动化分层方案”，状态为方案修订中。
- 方案草案：新增 `docs/STRATEGY-AUTOMATION-PLAN.md`。核心是 LLM 通过少量战略触发点输出 `RunPlan`，低层策略网格在计划约束内完成原子动作；触发、网格权重、计划契约和策略插件由离线反馈层改进。H 组不读取 SpireNet 策略动作、概率或 value，SpireNet 仍只作 A 组外部上界与快速模拟器。
- 当前状态：只完成方案草案与撤回记录，没有继续写 H 组实现，没有启动新的长任务，自动化保持暂停。
- 待确认口径：低层第一版用显式规则/手工权重还是可学习策略网格；战略触发最小集合是否采用“开局 + 幕间 + 计划失效 + 高影响分叉”；预算是否采用目标中位数 8 次/局、硬上限 12 次/局；H 组是否作为新的主候选，同时保留 E 组为纯 LLM 历史对照。

### 2026-12-28 17:35 +08:00 | 按用户确认实现 H 组：LLM 战略层 + 显式策略网格

- 指令依据：用户回复“按照这种方式执行”，批准 `docs/STRATEGY-AUTOMATION-PLAN.md` 的分层方案；不再把 SpireNet 作为原子执行器。
- 实现：新增/修改 `run_plan.py`、`policy_grid.py`、`strategy.py`、`spire_episode.py`、`eval_llm_val.py` 与 `tests/test_llm_strategy.py`。`RunPlan` 支持六个战略分区、严格校验、部分合并与 revision；网格 `policy-grid-v0.1` 用显式规则完成战斗/地图/奖励/商店/事件/休息/宝藏等常规动作；战略层只在开局、幕间、计划失效、高影响分叉及低置信度/资源阈值触发，硬上限 12 次/局，强制触发预留 3 次；未使用任何 SpireNet 权重、动作概率或 value。
- 验证：`PYTHONPATH=src python -m pytest --disable-warnings` → `717 passed`，退出码 0；目标文件 Ruff `All checks passed!`。网格烟测 seed 2000：66 决策、0 请求、墙钟 1.927 秒，`LOSS`、floor 5。H LLM 烟测 seed 2000：66 决策、1 次战略调用、2,994 token、平均 LLM 11.353 秒、墙钟 13.203 秒，`LOSS`、floor 5；`plan_revision` 0→1，`call_outcomes={"changed": 1}`。
- 反馈与修正：首次 H LLM 烟测因网关凭据缺失返回 HTTP 401；通过 `scripts/with_dsh_gateway.ps1` 加载本机 DSH 凭据后成功请求。首次有效回复把具体牌名 “bash” 写入 `deck.upgrade_order`，被计划校验器拒绝；在战略系统提示中明确 deck 四个列表只能使用角色词、不得写牌名，重跑后计划成功更新。完整过程记录在 ADAPT-017。
- 文档同步：`STRATEGY-AUTOMATION-PLAN.md` 标为 v0.1 已实现并补实现/验证节；`LLM-RSI-Research-Plan.md` 增加 H、A0、A1 分组和必做对照；`TASKS.md` 的 M3-04 改为“第一版已实现，待 30 种子评测”；`ADAPTATION-LOG.md` 新增 ADAPT-017。
- 边界：反馈层沿用已有 `StagnationTracker`/`AdaptationJournal`（3 轮无进展评审、5 轮强制评审），第一版网格为手工权重；自动权重搜索/自动策略插件尚未接入，须在下一阶段实现并记录。单种子烟测只验证调用链与成本，不构成质量结论；未启动 30 种子长任务，自动化仍保持暂停。

### 2026-12-28 21:05 +08:00 | SpireNet 离线教师加速策略网格 v0.2：教师模型未晋级

- 触发：用户要求先基于 SpireNet 等离线信息优化 `policy-grid-v0.1`，并坚持反馈修改机制和全部调整留痕。先在旧 teacher 数据中发现泄漏，随后重建干净数据链路。
- 去泄漏与数据：废弃使用 meta-val seeds 2000–2004 的旧采集/模型；采集脚本、训练脚本加入 meta-train 种子护栏；合并脚本按最大动作宽度补零。重建 seeds 1000–1014 训练、1015/1020–1023 验证，共 9,544 个 COMBAT 决策；MLP 归一化统计只覆盖非法 mask 之外的合法动作。
- 代码与文档：`policy_grid.py` 版本 v0.2，支持可选静态 MLP/blend 与显式开关 `SPIRE_GRID_STATIC_RATINGS`；保留“LLM 战略 → RunPlan → 本地网格 → 原子动作”，运行时不调用 SpireNet。当前默认启发式读取 SpireNet 静态 removal-ratings 卡表，按 teacher-assisted 口径；clean 需同时关闭卡表与模型。ADAPT-018 已记录全部尝试、失败与回退。
- 结果（meta-val30，平均 floor / 胜场）：A0-teacher-assisted 默认网格 10.6333 / 0 胜、4.25 秒/局；clean 无静态表 10.1333 / 0 胜、2.80 秒/局；干净数据训练的 MLP 纯模型（v1/regularized）为 10.1667/10.5667，blend1.0 为 9.9333，均 0 胜。meta-train holdout20 上启发式 11.55，blend/卡牌效用试验 10.9–11.7，未选出优于启发式的默认模型。卡牌效用规则试验均回退。
- 决策：保留 v0.2 启发式 teacher-assisted 默认（静态卡表开、模型关）；拒绝把干净 MLP/blend 作为默认；teacher-assisted 与 clean 单列。多轮无进展已触发反馈评审：下一轮改能力层（更强特征/容量、带价值函数的低层搜索或自博弈），不继续盲扫权重；仍无证据把 0 胜网格宣称为 H 主结果。
- 验收：目标 `tests/test_llm_strategy.py` 10 项通过；全量 pytest 719 项、0 失败/0 错误（JUnit `artifacts/llm-eval/pytest-grid-v15.xml`）；默认参数复测 `artifacts/llm-eval/grid-v15-default-final-val30/` 与 10.6333 一致。未启动新的 30 种子自动化长任务，test 3000–3029 保持封存。

### 2026-12-29 10:45 +08:00 | 能力升级：状态特征、价值头与 DAgger 迭代

- 触发：ADAPT-018 的无进展评审要求改能力层；用户要求往“更强状态特征/模型容量、带学习价值函数的低层搜索、meta-train 自博弈迭代”探索。全部试验按 ADAPT-019 留痕。
- 实现：`policy_grid.py` 新增 40 维状态特征（HP/格挡/能量/来袭/斩杀、双方 Power、敌人血线、手牌构成、牌堆、可用格挡、敌方成长与 Enrage）；运行时/训练器布局扩展为 dense49+state40+context57+buckets128=274。`train_combat_mlp.py` 支持 `--state-features v1`，`merge_teacher_datasets.py` 保留 `value/pwin/state`。新增 `collect_dagger_combat.py`、`train_state_value.py`、`paired_floor_stats.py`。
- 数据与模型：meta-train 重采状态教师数据 9,544 个 COMBAT 决策（训练 6,835、验证 2,709；pwin 均值 .9348）。状态模型 val_acc：仅状态 .5567、状态+上下文 .5600；对照上下文 .5556、regularized v1 .5489。状态价值头 val_loss .1876、val_mae .0361、val_corr .5580，尚未接入搜索。DAgger 第一轮 713 个当前策略决策、第二轮 406 个；第一轮模型 holdout floor 11.75，第二轮 11.60。
- 结果：meta-train holdout20 上 clean 启发式 11.00；状态+上下文纯模型 11.00、blend1.0 11.65；DAgger 第一轮纯模型 11.75。meta-val30：状态+上下文 blend1.0 10.0667 / 0 胜（拒绝）；DAgger 第一轮纯模型 12.0667 / 0 胜 / 3.014 秒，配对差 +1.4333（对 teacher-assisted 默认 10.6333，CI [0.2667,2.7333]，p=.0349）；对 clean 10.1333 差 +1.9333（CI [0.7000,3.2667]，p=.0045）。仍是 teacher-assisted 蒸馏、0 胜，且按两候选 Holm 校正 p≈.0698，不宣告过正式晋级门槛。
- 验证：`tests/test_llm_strategy.py` 11 passed；全量 pytest 720 项、0 失败/0 错误（`artifacts/llm-eval/pytest-adapt019.log`，退出码 0）；状态特征测试覆盖长度/有限性/HP 与来袭比例。未改默认：teacher-assisted 启发式仍为工作默认，模型为候选；clean 与 teacher-assisted 单列。
- 下一步：把状态价值头接入可重放的低层搜索，或在 holdout 上继续筛选更稳定的 DAgger 数据；当前 0 胜，仍与 SpireNet 91.83% 有本质差距。test 3000–3029 保持封存。

### 2026-12-29 12:00 +08:00 | 学习价值头接入确定性重放浅层搜索（负结果，默认关闭）

- 触发：ADAPT-019 价值头尚未接入低层决策；用户要求“开始下一步”，本轮实现带学习价值函数的低层搜索并按 ADAPT-020 记录。
- 实现：`GridDecision.alternatives` 暴露排序候选；新增 `src/spire_rsi/llm/value_search.py`，`StateValueModel` 加载 `state-value-v1`，`ReplayValueSearch` 在无快照接口的 host 上用“重置 + 前缀重放 + 候选动作 + 短 rollout”评分，校验 `step_id`；终局按胜负、离开战斗按 HP 生存分数。搜索只在 `SPIRE_GRID_VALUE_SEARCH=1` 且存在战略计划时启用，默认关闭；trace 写入决策日志与 episode summary。新增 `min_value_gain`（默认 0.02）防止价值头微小噪声改写网格首选。
- 评测工具：`scripts/eval_llm_val.py` 新增 `--seeds`，仅允许所选非密封 split 内的显式种子；未改 meta-val/test 口径。
- 结果（meta-train holdout seeds1030–1034，平均 floor / 胜场 / 平均墙钟）：默认网格 12.4 / 0 胜 / 2.1416 秒；未加价值差门控的搜索 10.2 / 0 胜 / 5.1848 秒（1033 从 12 降到 7，1034 从 12 降到 6，5 个决策改写首选）；加 `min_value_gain=0.02` 且 rollout2 后 12.4 / 0 胜 / 5.2792 秒，逐种子 floor 与基线一致，仅 2 个决策改写首选，未产生收益，墙钟约为基线 2.46 倍。seed1000 smoke 搜索 4 次、0 replay mismatch/error。
- 结论：价值头预测偏正、缺少 afterstate 标签，浅层搜索会覆盖原本正确的网格动作；加门控只能避免伤害，不能带来提升。搜索保留为实验开关，默认关闭，不进入 meta-val，不替换默认网格。下一步先改价值标签/特征或只在斩杀、致死来袭、关键资源等高影响节点启用，再在 meta-train holdout 筛选。
- 验证：`tests/test_llm_strategy.py` 13 passed；全量 pytest 722 项、0 失败/0 错误（`artifacts/llm-eval/pytest-adapt020.log`，退出码 0）。test 3000–3029 保持封存。

### 2026-12-29 12:20 +08:00 | 价值头扩容仍未改善搜索（ADAPT-021，负结果）

- 触发：ADAPT-020 的 v1 价值头 val_corr .5580，先验证容量不足是否是主因。训练 `state-value-clean-v2.json`（h256/128、dropout .2、300 epochs、seed7），数据/标签/归一化不变，仍只用 meta-train；验证 val_loss .1864、val_mae .0347、val_corr .5838，较 v1 略好。
- 筛选：同一 meta-train holdout seeds1030–1034、搜索参数（top2、max8、margin2.0、rollout2、min_value_gain .02）不变。v2 搜索仍为平均 floor 12.4、0 胜、5.067 秒/局，逐种子 floor 与基线一致；仅 2 个决策改写首选，均发生在离开战斗后的 `post_combat` 分数，未产生收益。
- 结论：容量不是当前搜索瓶颈的主因。保留 v2 为候选产物，不设为搜索默认模型，搜索继续默认关闭，不进入 meta-val。下一步改 afterstate 价值标签/特征或把搜索限制在真正高影响的战斗节点。
- 验收：`artifacts/llm-eval/value-search-v2-g02-r2-holdout1030-1034/` 结果已核对；代码未变，前一轮全量 pytest 722 passed 仍适用。test 3000–3029 保持封存。

### 2026-12-29 13:20 +08:00 | v0.2 四循环 Harness 一次性落地（ADAPT-022）

- 触发：用户要求“一次性落地实现”v0.2 架构；此前的价值搜索/容量试验未形成可复用闭环，需要把在线快慢循环、离线策略学习和离线 Harness 进化拆开，并让记忆、技能、特征与失败归因成为可版本化构件。
- 实现：新增 `policy_contract.py`（`LowLevelPolicy`/`PolicyRouter`/`PolicyContext`/`HeuristicGrid`）、`memory.py`（candidate/active/retire + 有界检索）、`skills.py`（版本化技能卡）、`strategic_packet.py`（`StrategicPacket`/`ExecutionReport`）、`evolve.py`（`DemoBank`/`FailureCase`/`HarnessCandidate`/`HarnessEvolver`）、`entity_features.py`（`entity-hash-v1` 64 维实体特征）。`strategy.py` 改为路由器执行、StrategicPacket 慢循环输入、可选 `memory_candidates`（只写 candidate）；`policy_grid.py` 支持模型声明实体特征块；`collect_teacher_combat.py`/`train_combat_mlp.py` 增加 `--entity-features entity-hash-v1`；新增 `scripts/feedback_evolve.py` 离线失败报告→归因候选。
- 默认边界：低层默认仍是启发式网格；实体模型、技能、记忆提升、离线候选晋级均未设为默认；默认启发式仍读 SpireNet 静态 `removal-ratings.json`，继续按 teacher-assisted 口径，clean H/A0 需 `SPIRE_GRID_STATIC_RATINGS=0` 且不加载蒸馏模型。未启动 30 种子正式评测，未训练新实体模型；test 3000–3029 保持封存。
- 验证：`PYTHONPATH=src python -m pytest -o addopts= -q --disable-warnings` → `731 passed in 4.15s`，退出码 0（`artifacts/llm-eval/pytest-adapt022.log`）；目标文件 Ruff `All checks passed!`。
- 文档：`docs/STRATEGY-AUTOMATION-PLAN.md` 升级为 v0.2 并补四循环与实现节；`docs/ADAPTATION-LOG.md` 新增 ADAPT-022；`docs/TASKS.md` 与 `docs/LLM-RSI-Research-Plan.md` 同步更新。下一步在 meta-train holdout seeds1030–1049 做实体特征/路由/记忆消融，再决定是否接入默认。

### 2026-12-29 15:25 +08:00 | 实体特征 holdout 消融（ADAPT-023，未晋级）

- 触发：用户要求“开始下一步”；按 ADAPT-022 计划在 meta-train holdout seeds1030–1049 先做可隔离的 `entity-hash-v1` 消融。
- 数据：用同一教师、同一批 meta-train 种子 1000–1014、1015、1020–1023 重新采集 9,544 个 COMBAT 决策，新增 entity 64 维与 state 40 维，产物 `artifacts/llm-eval/teacher-combat-entity-all.npz`。
- 训练：state（w217，val_acc .5378）、state+entity（w281，.5556）、state+context（w274，.5548）、state+context+entity（w338，.5511）；均未使用 meta-val/test。
- 结果（seeds1030–1049，20 局，全部 0 胜）：clean 启发式 floor 11.00；state 11.60；state+entity 11.75；state+context 11.25；state+context+entity 11.60。state→state+entity 配对差 +0.15，95% CI [-0.40,0.65]，p=.7130；state+context→+entity +0.35，CI [-0.10,0.90]，p=.3224；clean→state+entity +0.75，CI [-0.05,1.80]，p=.1821。全部臂 0 错误。
- 结论：实体特征未达到提升门槛，保留为可选特征/训练入口，不接入默认；默认仍是启发式网格。路由/记忆消融尚未启动：当前只有 `HeuristicGrid` 一个低层实现，在线记忆也没有可复用的 active 来源；下一步补第二策略/记忆注入接口，再做同种子对照。
- 记录：`docs/ADAPTATION-LOG.md` 新增 ADAPT-023；产物在 `artifacts/llm-eval/entity-holdout-*` 与 `combat-mlp-clean-state*.json`。test 3000–3029 保持封存。

### 2026-12-29 16:30 +08:00 | 全决策类型教师采集与低层候选模型落地（ADAPT-025，已完成；ADAPT-026 进行中）

- 触发：ADAPT-024 诊断显示 COMBAT top1 一致率 44.1%、CARD_REWARD 27.8%、SHOP 35.2%，holdout20 平均 floor 11.6 且全部 Act 1 死亡；用户要求按优先级开始实现，先补齐全类型教师数据与专用低层模型。
- 实现：新增 `decision-text-v1` 通用特征（256 维，动词/语义/数值/卡牌桶/文本哈希，不读网格分数或教师概率）；新增 `scripts/collect_teacher_all.py` 覆盖全部决策类型，按 kind 保存 NPZ、state、可选 entity、决策日志与 metadata；新增 `scripts/train_low_level_policy.py` 按 kind 训练 masked-softmax MLP；新增 `CandidateModel`/`DistilledLowLevelPolicy`，缺模型或版本不匹配回退启发式网格，`SPIRE_LOW_LEVEL_MODEL_DIR` 显式启用，默认仍为 `heuristic_grid`。
- 验证：`tests/test_decision_features.py` 5 passed；目标文件 Ruff `All checks passed!`；全量测试 `736 passed in 5.25s`（`artifacts/llm-eval/pytest-adapt025-full-v3.log`）；COMBAT smoke 模型加载 input=281（177+40+64），entity 版本 `entity-hash-v1`；COMBAT smoke val_acc 0.4837，CARD_REWARD smoke val_acc 0.3000（仅 10 条验证决策，仅验证链路）。
- 加载修复：训练脚本 `--normalize` 保存全输入 mean/std；`CandidateModel` 现支持全输入归一化，`load_model_dir` 跳过不兼容 payload；补测试覆盖全输入归一化。
- 运行时修复：`DistilledLowLevelPolicy` 在 CARD_REWARD 选 Skip 后，基础网格在 REWARD 会反复重开 Card 导致 30000 决策死循环；新增跳过状态与 `_reward_after_card_skip`，跳过卡牌后优先药水/遗物/金币，否则离开。修复后 seed1030 运行时烟测 1 局完成、0 错误、77 决策、floor 8、2.23s（`artifacts/llm-eval/low-level-smoke-runtime-1030-v2/`），仅验证链路，不作性能结论。
- 数据：单种子 smoke seed1000 714 决策、9 类、终局 floor 49；3 种子 smoke 1009 决策、10 类；50 个 meta-train 种子（1000–1049）全类型采集完成，共 37,279 条决策、10 类，产物 `artifacts/llm-eval/teacher-all-1000-1049/`。
- 全量模型（200 epochs，hidden 64/32，`--normalize`，训练 1000–1029、验证 1030–1049）：COMBAT val_acc 0.5422（best_epoch=7，val_loss=1.5330）；CARD_REWARD 0.6250（best_epoch=8，val_loss=1.1088）；CARD_SELECT 0.4079；SHOP 0.4333；MAP 0.8721；REST 0.8601；EVENT 0.8801；REWARD 0.8034；TREASURE 1.0000；CRYSTAL 0.0000（仅 6 条验证决策）。目录 `artifacts/llm-eval/low-level-full-all-models/`。
- holdout20（种子 1030–1049，`--strategy-mode grid`）floor：基线 11.6；仅 COMBAT 11.0；仅 CARD_REWARD 9.5；COMBAT+CARD_REWARD 9.8；全 10 类 10.2；非 COMBAT/CARD_REWARD 8 类 10.15；全部 20 局完成、0 错误。教师 top1 一致率提升未转化为 floor 提升。
- CARD_REWARD skip-bias：教师 Skip 226/584（38.7%），模型 189/584（32.4%）；bias 0.2 调至 234/584。实际 floor 仅 CARD_REWARD 9.5→9.4，COMBAT+CARD_REWARD 9.8→9.2；不晋级，默认 `skip_bias=0.0`。
- 边界：所有训练/采集仅 meta-train；教师蒸馏单独标注 teacher-assisted，不混入 clean H；meta-val 2000–2029 与 test 3000–3029 未参与；默认策略与模型未改变。
### 2026-12-29 17:45 +08:00 | DAgger 第一轮结果：COMBAT 候选首次超过基线（ADAPT-026）

- 触发：ADAPT-025 全量行为克隆模型未超过 holdout20 基线 11.6；按 ADAPT-024 优先级，采集学生策略实际访问的状态并由教师纠偏。
- 实现：`collect_teacher_all.py` 增加 `--model-dir`，学生执行、教师只标注；`merge_teacher_datasets.py` 保留 `entity`/`feature_version`/`kind`/`entity_features`；DAgger 模型仍通过 `SPIRE_LOW_LEVEL_MODEL_DIR` 显式加载，默认策略不变。
- 第一轮数据：30 个训练种子（1000–1029）共 4,093 条决策、9 类（无 CRYSTAL）；学生平均 floor 11.3、最高 25；学生-教师 top1 一致率 66.1%（COMBAT 59.6%、CARD_REWARD 72.3%、CARD_SELECT 59.2%）。
- 训练：教师+DAgger 合并后按 1000–1029 训练、1030–1049 验证；COMBAT val_acc 0.5394（best_epoch=6，val_loss=1.5395），CARD_REWARD 0.6062（best_epoch=5，val_loss=1.1169）。
- holdout20：仅 DAgger COMBAT 平均 floor **12.55**（max 22，20 局完成、0 错误）；仅 CARD_REWARD 9.2；两者 10.75；COMBAT+8 个非战斗模型 11.4。基线 11.6，首次出现正向候选。
- 统计与成本：仅 COMBAT 相对基线 +0.95，95% CI [-0.951, 3.05]，raw p=0.421；墙钟 4.497s/局 vs 基线 3.001s/局。未达统计门槛，不提升默认。
- 决定：保留 `artifacts/llm-eval/low-level-dagger-combat/` 候选，其他类型继续启发式网格；启动第二轮 DAgger（仅 COMBAT 学生）。CARD_REWARD DAgger 与非战斗模型当前有害，不纳入。
- 边界：仅 meta-train；teacher-assisted 单独标注；meta-val/test 未参与；默认策略未改变。

### 2026-12-29 19:10 +08:00 | DAgger 第二/三轮、集成与特征 v2（ADAPT-027/028，候选未晋级）

- 触发：ADAPT-026 后继续按优先级做数据扩展、容量、特征与集成实验；多轮无稳定收益后按反馈机制做强制复盘，转向战斗特征表达。
- 数据与训练：
  - DAgger 第二轮（1000–1029）4,364 条决策，COMBAT 3,173；合并 COMBAT 30,522 条；h64 模型 holdout20 12.4。
  - DAgger 第三轮扩展到 1050–1099，共 6,234 条决策，COMBAT 4,463；合并 COMBAT 34,985 条；h128/64 训练 val_acc 0.5417，holdout20 **12.7**（max 24，0 错误），未超过 h128 12.95。
  - 中心化动作上下文 h64 10.5；置信度门控 h128 阈值 0.3/0.45/0.6 为 11.45/10.5/11.25；CARD_REWARD skip 门控 12.15/12.1；均低于 12.95。
  - 硬标签 h128 11.9；集成 `ensemble-b`（h64+h128 logit 平均）**13.2**（max 24，0 错误），相对基线 +1.6，95% CI [-0.15,3.45]、raw p=0.111；但墙钟 4.64s/局，比基线 3.00s 高约 55%，超过 25% 护栏，不能晋级。
  - 集成目标离线蒸馏回单 h128 仅 12.25，说明单模型未保留集成排序收益。
- 特征 v2：新增 12 维战斗特征（卡牌升级、目标意图攻击/伤害/占比/格挡/增益/减益、目标力量/易伤/虚弱/荆棘/毒），宽度 177→189；`PolicyGrid.combat_features_v2` 与 `collect_teacher_all.py --combat-feature-version v2` 已实现，旧 v1 模型继续按 177 维加载。v2 50 种子教师采集完成（5,589 条决策、10 类）；v2 COMBAT h128/64 val_acc 0.4929，holdout20 **10.0**（max 21，0 错误），低于 v1 12.95 与基线 11.6，弃用。全量 pytest 741 passed（`artifacts/llm-eval/pytest-adapt028.log`）。
- 当前最佳候选仍是 h128 12.95（CI 跨 0，不晋级）与运行期集成 13.2（墙钟超护栏）；默认策略仍为启发式网格。所有实验仅 meta-train，meta-val/test 未触碰；teacher-assisted 单独标注。
- 决定：v2 无提升，下一步转向动作列表上下文/DeepSets 或自博弈 RL，而不是继续加同分布教师数据。

### 2026-12-29 19:55 +08:00 | 运行态价值嵌入与教师成功轨迹（ADAPT-029）

- 触发：用户提出两条方向——从成功对局学习卡牌配合/精英准备/药水时机等先验；把 HP、金币、牌组、遗物、药水、幕数、楼层映射为可解释的高维价值，并观察关键牌/药水带来的非单调通关率变化。
- 实现：新增 `run_state.py`（公开表抽取 RunState；128 维数值+卡/遗物/药水 hash 编码；线性岭回归价值头与 token 归因）、`train_run_state_value.py`、`probe_run_state_value.py`；`collect_teacher_all.py` 增加 `--execute-teacher` 与 `--run-state-log`，离线采集教师成功轨迹，运行时仍不执行 SpireNet。
- 教师轨迹：1000–1009 共 10 局、7,167 决策、10 类；9 胜 1 负（seed 1002 floor 15），样本通关率 90%。产物 `artifacts/llm-eval/teacher-rollouts-1000-1009*`。
- 价值头：全部决策验证 Pearson r **0.1924**（MSE 0.0152）；仅胜局种子 r **0.2124**；仅战略类 r **0.1829**。方向为正但解释力有限，标签是教师 `pwin`，不是真实结局。
- 选牌反事实重排：255 条 CARD_REWARD 决策，模拟加牌后重编码，价值头 Top1 与教师一致率仅 **23.9%**，被选牌平均预测变化 **-0.0009**；当前线性 hash 价值头不能直接做选牌排序。
- 低层迁移：教师轨迹单独训练 COMBAT h128 holdout20 **10.5**（max 21）；与 teacher-all 合并后 **10.65**（max 17）；均低于基线 11.6 与现有候选 12.95。教师成功轨迹不能直接当低层行为克隆数据。
- 验证：`tests/test_run_state.py` 3 passed；全量 pytest **744 passed**（退出码 0，`artifacts/llm-eval/pytest-adapt029.log`）；改动文件 Ruff 通过。默认策略未改变；仅 meta-train，meta-val/test 未触碰。
- 决定：保留价值编码/解释基础设施；教师轨迹 BC 不晋级。下一步把价值头接到关键牌/药水的反事实评估与战略层 RunPlan，并扩充真实结局种子；低层仍优先动作列表上下文/DeepSets 或自博弈 RL。

### 2026-12-29 20:10 +08:00 | 可解释性研究立项（ADAPT-030）

- 触发：用户明确“线性 hash 肯定是不行的，把这个项目做好，还需要充分研究可解释性相关的工作”；ADAPT-029 的低相关、低选牌一致率也证明 hash 线性只能作失败基线。
- 产出：新增 [`INTERPRETABILITY-RESEARCH.md`](INTERPRETABILITY-RESEARCH.md)，系统梳理显式词表、GAM/EBM、GA2M、FM、概念瓶颈、规则/树、单调约束、SHAP/LIME/IG/TCAV/SAE、反事实解释；给出评估指标（预测性、忠实性、稳定性、可操作性、校准、因果谨慎）、数据计划、实验矩阵和分阶段路线。
- 路线：`run-state-hash-v1` 退役为基线；主线改为“公开概念抽取 → 概念瓶颈/显式词表主效应 → 稀疏成对交互/因子分解机 → 校准价值头 → 紧凑解释接口 → LLM 战略层”。真实结局标签与候选卡牌/遗物/药水记录列为前置条件。
- 验证：仅文档与计划，未训练新模型、未改默认策略、未进入 meta-val；下一步实现 `run_concepts.py`、真实结局采集、可解释价值模型与解释评估脚本。
- 决定：以 M3-05 作为可解释性主线；所有实验继续记录 ADAPT。

### 2026-12-29 20:30 +08:00 | 可解释性主线第一步：显式词表、公开概念与结果标签（ADAPT-031）

- 触发：按 ADAPT-030 推荐主线开始实现，替换线性 hash 的运行态表示。
- 实现：新增 `run_concepts.py`（30 个公开概念 + 显式卡牌/遗物/药水词表 + 概念归因）、`run_state_from_summary`、`collect_run_outcomes.py`（真实结果标签 + 候选标签）、`train_interpretable_value.py`（explicit/concepts/concept_explicit）、`evaluate_explanations.py`（全局系数、Top 贡献、deletion/random-deletion）。
- 数据：10 局、7,167 行、9 胜 1 负；输出 `artifacts/llm-eval/run-outcomes-1000-1009.jsonl`。
- 同 split 教师 `pwin` 目标：hash 线性 r **0.2132**；显式词表 r **0.1739**；概念模型 r **0.4350**（MSE 0.00503，30 特征）；概念+显式 r **0.1687**。概念模型明显优于 hash/显式词表；显式 ID 在小样本上过拟合。
- 概念成对交互（30+435 特征）：默认/L2 0.1/L2 0.5 的验证 r 为 0.0569/0.0489/0.2035，均低于纯概念 0.4350；当前数据量不足以支撑 465 维交互，成对交互不晋级。
- 分箱概念 GAM（3/5/8 箱）验证 r 为 0.3119/0.3575/0.3377，也低于纯概念线性 0.4350；当前样本下 GAM 暂不晋级。
- 真实 `win` 目标：唯一失败局在训练集，验证全胜，AUC 无定义；当前 10 局不足以评估真实通关率。
- 解释忠实性：Top-1 删除 0.0249 vs 随机 0.0033；Top-3 0.0278 vs 0.0075；Top-10 0.0342 vs 0.0169；这是加性模型自洽性检查。
- 验证：`tests/test_run_concepts.py` 4 passed；全量 pytest **748 passed**（退出码 0）；改动文件 Ruff 通过。默认策略不变；仅 meta-train，meta-val/test 未触碰。
- 决定：保留概念模型为下一轮候选；显式词表/hash 作对照；真实 win 模型暂不晋级。下一步扩充真实结局数据，并加入 GAM/EBM、GA2M/FM、概念瓶颈、稳定性/反事实评估。

### 2026-12-29 20:50 +08:00 | 真实结局数据扩充到 100 局（ADAPT-032）

- 触发：用户要求真实结局数据必须同时包含通关与未通关；10 局样本只有 1 负，无法评估通关率。
- 数据：meta-train 1000–1099 共 100 局、76,399 行、**93 胜 7 负**；失败种子 1002(15)、1010(17)、1033(49)、1052(49)、1074(33)、1079(49)、1080(49)；平均最终楼层 48.22，最高 51。输出 `run-outcomes-all.jsonl`、`run-outcomes-100games-summary.json`。
- 新工具：`merge_run_outcomes.py`、`summarize_run_outcomes.py`；`collect_run_outcomes.py` 对 `(seed, step)` 去重；`collect_teacher_all.py` 新增 `--action-noise`（仅教师执行模式）以采集更平衡的失败样本，episode 记录 `action_noise`。
- 真实 win 模型（训练 1000–1049，验证 1050–1099）：概念模型 AUC 0.4966/Brier 0.0718/ECE 0.0346；显式词表 AUC 0.4714/Brier 0.0807；概念+显式 AUC 0.4686/Brier 0.0807；5 箱 GAM AUC 0.4563/Brier 0.0723。训练集 AUC 0.88–0.999，验证接近随机；93:7 的分布仍不足以训练可靠通关率模型。
- 决定：100 局数据满足“胜负都有”的数据口径，但失败样本仍少；下一步用 action-noise 采集更平衡的探索轨迹，并单独标注 policy/noise，不与纯教师数据混为同一口径。默认策略不变。

### 2026-12-29 21:20 +08:00 | 行动噪声校准与 2% 噪声胜负数据（ADAPT-033）

- 触发：纯教师 100 局 93:7 过于偏胜，真实 win 模型验证 AUC 仅 0.46–0.50；需要更多失败样本。
- 校准：noise 0.01 为 7 胜 3 负；noise 0.02（6 批 58 局）为 **47 胜 11 负**、42,778 行；noise 0.03 为 9 胜 1 负（10 局）；noise 0.04 首 10 局 **4 胜 6 负**，最接近平衡，继续扩到 50 局；noise 0.05 为 0 胜 10 负；noise 0.1/0.2 全负。
- 数据：`run-outcomes-noise002.jsonl`；`collect_run_outcomes.py`/`merge_run_outcomes.py` 记录 `action_noise` 并按 `(seed, step, action_noise)` 去重，不同策略不混淆。
- 真实 win 模型（noise 0.02；训练 1010–1039、验证 1040–1069；训练 6 负、验证 5 负）：概念模型 AUC **0.5824**/Brier 0.1304/ECE 0.0718；显式词表 0.5783/0.1553/0.1192；概念+显式 0.5762/0.1562/0.1201；5 箱 GAM 0.5936/0.1365/0.0951。训练 AUC 0.806–0.999，仍明显过拟合；当前只作候选。
- 决定：保留 noise 0.02 数据和模型作为“有胜负两类的真实结局”第一版；后续补 noise 0.03–0.04 样本并单独报告 policy/noise。默认策略不变；meta-val/test 未触碰。

### 2026-12-29 21:35 +08:00 | 4% 噪声 50 局平衡结局数据（ADAPT-034）

- 触发：2% 噪声 47:11 仍偏胜；4% 噪声校准为 4 胜 6 负，最适合作为平衡样本。
- 数据：noise 0.04、种子 1000–1049、50 局、**28 胜 22 负**、30,721 行；训练 1000–1029（14 负）、验证 1030–1049（8 负）；`run-outcomes-noise004.jsonl`。
- 真实 win 模型：概念模型验证 AUC **0.5901**/Brier 0.2141/ECE 0.0704；5 箱 GAM AUC **0.6059**/Brier 0.2187/ECE 0.1026；显式词表 AUC 0.4257/Brier 0.3490（过拟合）；概念+显式 AUC 0.4235。训练 AUC 概念 0.8047、GAM 0.8163、显式 0.9997。
- 解释忠实性（概念模型，13,044 行）：Top-1 删除 0.2422 vs 随机 0.0330；Top-3 0.1751 vs 0.0665；Top-5 0.1544 vs 0.0884；Top-10 0.1454 vs 0.1261。
- 决定：保留 noise 0.04 的平衡数据与概念/GAM 候选；显式词表不晋级。默认策略不变；meta-val/test 未触碰。下一步补到 100 局以上并做稳定性/反事实/校准/LLM 可用性。

### 2026-12-30 00:05 +08:00 | 试跑 LLM 逐步控制整回合（ADAPT-035）

- 触发：用户要求先试 CharTyr/STS2-Agent 的 LLM 逐步控制方法，再决定如何利用。
- 试跑：`eval_llm_val.py --strategy-mode none`（无 macro，LLM 对每个决策负责）在 meta-train seed 1030 跑 5/40 决策；同 seed/40 决策跑 grid 对照。
- 结果：5 决策 5 请求/6,757 tokens/37.8s/floor 2；40 决策 42 请求/70,608 tokens（reasoning 50,604）/425.4s/floor 5；grid 同 40 决策 0 请求/2.255s/floor 6。纯 LLM 约 188 倍墙钟，40 决策 floor 还低 1；平均 10.6s、1,765 tokens/决策，整局外推约 2 小时/1.2M tokens。
- 决定：逐动作一请求的纯 LLM 控制不作为默认路线；下一步试其整回合计划（一次请求最多 9 步、逐步校验/分歧停止）、紧凑状态与前缀缓存。若仍不可接受，则只把 STS2-Agent 当游戏适配/数据采集/悬浮窗，不让 LLM 接管原子动作。仅 meta-train seed 1030、40 决策 smoke，不是完整对局；默认策略未变。

### 2026-12-30 00:30 +08:00 | 4% 噪声 100 局与解释评估（ADAPT-036）

- 数据：4% 噪声 100 局（1000–1099）、62,038 行、**56 胜 44 负**；训练/验证各 28 胜 22 负；`run-outcomes-noise004-100games.jsonl`。
- 真实 win 模型（训练 1000–1049、验证 1050–1099）：概念 AUC 0.5832/Brier 0.2268/ECE 0.0700；3 箱 GAM 0.5657/0.2265/0.0612；5 箱 0.5638/0.2328/0.0994；8 箱 0.5847/0.2368/0.0995；GA2M 成对概念 L2 0.1 AUC 0.5961 但 Brier 0.2640/ECE 0.1802。概念模型综合最稳，GA2M 排序好但校准差；无模型晋级。
- 校准：概念模型低分段欠自信（0.2–0.3 预测 0.270/实际 0.745；0.3–0.4 预测 0.358/实际 0.568），高分段过度自信（0.9–1.0 预测 0.930/实际 0.679）；分幕 AUC 0.537/0.535/0.578。
- 反事实：2,397 条 CARD_REWARD，教师 Top1 一致率 26.5%，执行选牌 26.2%，被选牌平均变化 -0.0055；HP +10 单调率 100%。
- 稳定性：三个重叠切分模型 Top-10 Jaccard 0.43–0.54、权重 Pearson 0.42–0.84、预测 Pearson 0.78–0.88。
- 解释忠实性：Top-1 删除 0.1779 vs 随机 0.0241；Top-10 0.1413 vs 0.0973。
- LLM 可用性代理：8 对胜负状态，带概念信号 8/8；无概念信号 7 个有效回答中 6 个正确（1 个空回复）；小样本代理，不是完整战略规划质量。
- 决定：保留 100 局数据和概念/GAM/GA2M 对照；不晋级、不接入 StrategicPacket。下一步优先做校准与更可靠的反事实/稳定性评估。

### 2026-12-30 00:50 +08:00 | 概率校准与独立切分稳定性（ADAPT-037）

- 触发：ADAPT-036 的 ECE 0.0700，可靠性曲线低分段欠自信、高分段过度自信；稳定性只用重叠切分。
- 校准：基础模型 1000–1024，校准集 1025–1049，评估集 1050–1099。原始 Brier 0.2300/log loss 0.6675/ECE 0.0940/AUC 0.5892；Platt 0.2229/**0.6441**/0.0625；Temperature T=1.05 0.2295/0.6641/0.0933；Isotonic **0.2218**/0.6906/**0.0454**/AUC 0.5927。Platt 最均衡，isotonic Brier/ECE 最好但 log loss 变差。
- 独立切分：三个模型分别用 1000–1029、1030–1059、1060–1089 训练，共同验证 1090–1099；Top-10 Jaccard **0.11–0.33**、权重 Pearson -0.18–-0.05、预测 Pearson 0.29–0.37。比重叠切分明显更差，100 局仍不足以让解释跨独立样本稳定。
- 决定：保留 Platt 校准候选；概念解释稳定性不达标，仍不接入 StrategicPacket、不改默认策略。下一步增加数据/正则/简化概念，并改进选牌反事实。

### 2026-12-30 01:00 +08:00 | 概念正则/特征选择与独立卡牌排序（ADAPT-038）

- 触发：ADAPT-036/037 的概念模型区分度约 0.59、独立稳定性差、选牌反事实 Top1 仅 26.5%。
- 正则：全 30 概念 L2 0.5 验证 AUC 0.5881/Brier 0.2178/log loss 0.6265/ECE 0.0126；L2 1.0 ECE 0.0110；L2 10 ECE 0.0099 但 Brier 0.2213。强 L2 显著改善校准。
- 特征选择（L2 0.5）：top5 AUC 0.5985/Brier 0.2168/ECE 0.0076；top8 AUC **0.6021**/Brier **0.2163**/log loss **0.6227**/ECE 0.0099；top10 AUC 0.5992；top15–25 回落。最佳 top8：`relic_count, act_index, total_floor, hp_fraction, deck_size, upgrade_fraction, potion_count, self_damage_count`。top8 独立切分 Top-5 Jaccard 0.667、权重 Pearson 0.04–0.30、预测 Pearson 0.92–0.96；预测更稳，单个权重仍不稳。
- 独立 CARD_REWARD 排序模型：100 局 4% 噪声、2,397 决策、平均 5 候选，h128/64；验证 teacher top1 **63.67%**（val_loss 1.0907，best_epoch=6），远高于概念反事实 26.5%。
- 决定：top8 + L2 0.5 为当前最佳概念基线；CARD_REWARD 用独立排序模型；仍不接入默认策略/StrategicPacket。下一步把 4% 噪声扩到 200 局并复评稳定性。

### 2026-12-30 01:10 +08:00 | 4% 噪声 200 条轨迹与独立稳定性复评（ADAPT-039）

- 数据：100 个 meta-train 种子 × 两条 4% 噪声轨迹（noise_seed 0/1），共 200 条轨迹、123,987 行、**118 胜 82 负**；训练 1000–1049 为 60 胜 40 负，验证 1050–1099 为 58 胜 42 负。新增的是同种子第二条轨迹，不是 100 个新种子。
- 200 局模型：概念 top8 + L2 0.5 AUC **0.6154**/Brier **0.2027**/log loss **0.5938**/ECE 0.0216；全 30 概念 AUC 0.6108/Brier 0.2032/ECE 0.0236；3 箱 GAM AUC 0.5545；GA2M 成对概念 AUC 0.6029/Brier 0.2380/ECE 0.1492。
- 独立稳定性（1000–1029、1030–1059、1060–1089 训练，共同验证 1090–1099）：Top-5 Jaccard 0.43–0.67；权重 Pearson 0.48/0.21/-0.12；预测 Pearson 0.93–0.98。预测稳定性略升，权重稳定性仍差。
- 决定：保留 200 条轨迹；top8 + L2 0.5 仍最佳；仍不接入默认策略。若要真正提升独立稳定性，需要更多独立种子或更强结构先验，而不是只加同种子噪声轨迹。

### 2026-12-30 09:50 +08:00 | 纠正目标：AIow | STS2 AI Assistant（ADAPT-040）

- 用户指出之前检索错对象：正确 Mod 是 AIow | STS2 AI Assistant（创意工坊 3856723951），不是 CharTyr/STS2-Agent 或 lithegreat/Sts2AiAutoPlay。
- AIow 本体：纯 C# 游戏内神经网络助手，6 角色，F4 Top-1 提示、F5 自动游玩、顶栏实时胜率、游戏内工具栏；无外部 HTTP/MCP 控制接口。
- 公开 benchmark：`sts2bench.com` 的 `AIow v6 unified`（policy-only，14.3M 参数）5000 局 A10 胜率 **97.46%**、平均楼层 48.48、95% CI 96.99–97.86%；564 张卡牌的 offered/picked/pick_rate/win_rate_lift 统计公开。
- 结论：AIow 是专用策略上界和公开数据源，不是 H 的可调用执行器。新增 `docs/AIOW-BENCHMARK.md`；下一轮尝试用其 card/relic 统计做外部先验/验证，先解决角色与卡牌 ID 对齐。

### 2026-12-30 10:15 +08:00 | AIow 卡牌映射、相关性与报告格式（ADAPT-041）

- 映射：245 张 CARD_REWARD 候选卡中 243 张匹配 AIow `card_id`；未匹配 `COOLANT`、`FLAK_CANNON`；`aiow-card-id-map.json`。
- 相关性（n=243）：AIow `win_rate_lift` vs 我们的模型平均 logit Pearson 0.030/Spearman -0.031；AIow `pick_rate` vs 我们的 logit Pearson 0.304/Spearman 0.365；AIow pick vs 我们 teacher pick Pearson 0.588。offered≥20/50 过滤后结论不变。
- 解释：我们的 CARD_REWARD 模型更像模仿教师选牌偏好，能对齐 AIow 的 pick rate，但不能对齐 win_rate_lift；选牌质量模型仍需独立训练。
- 报告：新增 `benchmark_report.py`，200 条 4% 噪声轨迹输出 AIow 风格报告：runs 200、wins 118、win rate 0.5900、95% Wilson CI [0.5208,0.6558]、avg floor 41.94、Act1 clear 0.85、Act2 clear 0.75；card stats 已输出。deaths by room/top_killers 为 null，因为 episode log 尚未记录 room/killer。
- 决定：保留映射、相关性、报告脚本；不接入默认策略。下一步补 collector 的 terminal room/encounter 字段。

### 2026-12-30 11:50 +08:00 | Regent A10 双数据与同角色 AIow 相关性（ADAPT-042）

- 数据：Regent A10 pure teacher 100 局（95 胜 5 负、91,116 行；win rate 0.95，CI [0.8882,0.9785]，avg floor 48.57，Act1 0.99/Act2 0.98）；Regent A10 4% 噪声 100 局（57 胜 43 负、72,607 行；win rate 0.57，CI [0.4722,0.6627]，avg floor 41.19，Act1 0.84/Act2 0.72）。
- 模型：pure teacher CARD_REWARD val_acc 58.99%；4% 噪声 CARD_REWARD val_acc 59.93%。
- 同角色相关性（pure teacher 模型，236 张共享卡）：AIow pick_rate vs 我们 logit Pearson 0.377/Spearman 0.374；AIow win_rate_lift vs 我们 logit Pearson 0.012/Spearman -0.188；AIow pick vs 我们 teacher pick 0.635。offered≥50（n=109）：pick 0.678/0.719，lift 0.111/-0.200，pick vs teacher 0.728。
- 结论：同角色下模型与 AIow pick_rate 高度一致，但与 win_rate_lift 无正相关（Spearman 约 -0.2）；仍是 strategy imitator，不是 card-quality ranker。AIow lift 不能直接当监督标签。
- 决定：Regent A10 作为正式第二角色轨道；保留两套数据和两个排序模型；下一步单独做 card-quality / outcome-lift 模型。

### 2026-12-30 12:45 +08:00 | Regent 概念模型复评（ADAPT-043）

- 数据：Regent A10 4% 噪声 100 局、72,607 行、57 胜 43 负；训练 1000–1049、验证 1050–1099。
- 概念模型：全 30 概念 AUC 0.6466/Brier 0.1997/ECE 0.0472；Ironclad top8 子集 AUC **0.6677**/Brier **0.1979**/log loss 0.5813/ECE 0.0343；3 箱 GAM AUC 0.5627/ECE 0.1358；GA2M 成对概念 AUC 0.6399/Brier 0.2127。
- 结论：top8 宏观概念成功迁移到 Regent，且优于全 30 概念；GAM/GA2M 仍不如 top8 概念线性模型。
- 决定：Regent 也保留 top8 + L2 0.5 作为概念基线；下一步做 Regent 独立稳定性、校准与 card-quality/outcome-lift 模型。

### 2026-12-30 15:10 +08:00 | Regent card-quality/outcome-lift 初版（ADAPT-044）

- 触发：CARD_REWARD 模型与 AIow pick_rate 对齐、但与 win_rate_lift 不对齐；尝试独立 outcome-lift 模型。
- 模型：`train_card_outcome_model.py`，Regent 4% 噪声 100 局、CARD_REWARD 候选级 360 维逻辑回归，整局 win 标签；train_rows 4,367、val_rows 4,602；候选级验证 AUC **0.6786**、Brier 0.2088、ECE 0.0325。
- 每卡分数与 AIow：n=145，`win_rate_lift` vs 分数 Pearson -0.059/Spearman 0.034；`pick_rate` vs 分数 Pearson 0.037/Spearman 0.048；offered≥20 n=61 lift Spearman 0.084；offered≥50 n=21 lift Spearman -0.251。
- 结论：模型能利用上下文区分候选，但每卡平均分数不对齐 AIow lift，仍不是 card-quality ranker；需要更多数据、显式卡牌主效应/配对设计或 propensity 控制。
- 决定：不把该模型当 card-quality ranker，不把 AIow lift 当标签。

### 2026-12-30 15:40 +08:00 | Regent 200 轨迹与 card-quality 严格化（ADAPT-045）

- 数据：Regent A10 4% 噪声扩到 200 条轨迹（100 种子 × noise_seed 0/1），150,036 行、116 胜 84 负。
- 方法：显式卡牌 one-hot + context 的 L2 逻辑回归（card L2 5.0）、同 act/floor/HP/deck bucket 的 matched 比较、card+context propensity 的 IPW；另训练候选级 outcome-lift 逻辑回归。
- 内部稳定性：100 vs 200 局的 raw/matched/IPW/explicit 估计 Pearson 0.684/0.725/0.685/0.757（offered≥50），说明我们自己的 lift 估计可复现。
- 与 AIow：200 局 raw lift vs AIow lift Pearson -0.169/Spearman 0.001；explicit vs lift 0.012/0.137；matched -0.295/0.092；IPW -0.160/-0.026。候选级 outcome 模型 AUC 0.679，但每卡分数与 AIow lift 仍无相关。
- 结论：AIow lift 是在 97.46% 强策略下统计的；我们 4% 噪声 Regent 策略只有 57% 胜率，卡牌 lift 策略依赖，不能迁移/不能当标签。我们自己的估计可复现，但与 AIow 不一致。
- 决定：保留 200 轨迹和三种诊断；AIow lift 仅外部 benchmark。下一步需要把 Regent 策略练到接近 AIow 强度，或在策略强度相近的样本内做受控对比。

### 2026-12-30 16:30 +08:00 | 低层策略与概念模型接回 H（ADAPT-046）

- 改动：新增 `concept_value.py`；`StrategyConfig` 支持 `low_level_model_dir`/`concept_model_path`/`concept_low_win_threshold`；`StrategicPolicy` 将概念 P(win) 写入战略 packet 的 `budget.concept_value`，低于阈值触发 `concept_low_win`；`eval_llm_val.py` 新增 `--low-level-model-dir`、`--concept-model`、`--concept-low-win`。
- 烟测：seed 2000、IRONCLAD、A10、max_decisions=30；`low_level_policy=distilled_low_level`，概念 P(win)=0.6043，战略调用 1 次且 `changed`，`strategy_invalid_calls=0`。floor 3 为 30 决策截断，不作质量结论。
- 默认仍为启发式网格；teacher-assisted 低层/概念模型需显式启用，避免混入 clean H。下一步跑 H + low-level + concept 的 meta-val 30 配对评测。

### 2026-12-30 18:10 +08:00 | H + low-level + concept 30 种子评测（ADAPT-047）

- Baseline H LLM + 启发式网格：30/30、0 胜、mean floor **10.5667**、max **22**、tokens/game 17,529、wall 68.12s。
- Candidate H LLM + low-level `low-level-dagger2-h128` + concept top8：30/30、0 胜、mean floor **12.5667**、max **17**、tokens/game 21,273、wall 83.38s。
- 配对：mean diff **+2.0**、95% CI [0.8333,3.2667]、raw/Holm p **0.0039**；tokens +21.36%、wall +22.41%、invalid/fallback 0，门控 `eligible`，`selected_candidate=h-low-level-concept`。
- 注意：最高层 22→17，仍 0 胜；teacher-assisted 候选，不自动替换 clean H 默认。
