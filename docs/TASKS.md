# Spire RSI 任务清单

最后更新：2026-12-29 15:25 +08:00

## 维护规则

- 任务状态：`待办` / `进行中` / `阻塞` / `已完成` / `已取消`。
- 每完成一次实现、验证或评测，都要在 [PROGRESS.md](PROGRESS.md) 追加一条记录；记录必须包含时间、任务 ID、改动/操作、验证命令或证据、下一步。
- 每次定时检查或人工推进后，更新本文件的状态和“最后更新”时间。
- 自动推进：每一步完成后先追加验证证据并更新本文件，再自动开始主线下一个“待办且未阻塞”的任务（优先级 `M0→M1→M2→M3→M4`）。若下一项被阻塞，选择可做的未阻塞任务；不重复接管未明确指派给主线的合作者 EX 任务。
- 同时只保留一个正在运行的长任务；启动后台任务时记录 job ID、命令和产物路径，本轮结束后由下一次定时检查继续，不重复启动。
- 每轮定时检查执行 `scripts/sync_github_issues.ps1 -UpdateIssues` 刷新 GitHub issue 状态，并更新 `docs/GITHUB-ISSUES.md`；该操作只更新 issue 的受管状态块，保留人工正文。
- 每次定时检查先同步 GitHub 其他开发者的提交：运行 `scripts/sync_github.ps1 -Merge`，审阅新提交的作者、文件和影响，并把相关变化记入本清单与 PROGRESS；工作区不干净或历史分叉时不覆盖、不自动 rebase、不强推，登记待处理项。
- `test` 种子集在 RSI 阶段保持封存；主实验臂不得读取 SpireNet 动作概率或隐藏信息。
- 产物日志在 `artifacts/`，不提交到 git；提交的是代码、配置、文档和可复现命令。
- 会改变决策行为、得分、观测、评测口径或候选去向的调整，必须在 [ADAPTATION-LOG.md](ADAPTATION-LOG.md) 登记 `ADAPT` 编号；先记录触发、改动和验证方案，完成后回填结果。当前基线的运行中代码与产物不改。

## M0：环境与吞吐基线

- [x] **M0-01 运行环境准备**：STS2 v0.114.0、Calc5/Calc6 SpireHost、SpireAdvisor v1.7.4、六个 v2.2 checkpoint。
  - 状态：已完成
  - 证据：`docs/ENVIRONMENT.md`、`artifacts/baseline/seed11-asc10-all.json`
- [x] **M0-02 网关烟测**：`deepseek-v4.1-flash`、`xhigh`。
  - 状态：已完成
  - 证据：`configs/dsh-volcano-gateway.yaml`、`llm-smoke`
- [x] **M0-03 公开帧文本化与动作解析**：只读取公开表和合法动作行。
  - 状态：已完成
  - 证据：`src/spire_rsi/llm/spire_obs.py`、`tests/test_llm_obs.py`
- [x] **M0-04 `llm-eval` 单局循环**：冻结 LLM 选动作、`host.step`、token/延迟统计、非法回复修复与 fallback。
  - 状态：已完成
  - 证据：`src/spire_rsi/llm/spire_episode.py`、10 决策烟测 `artifacts/llm-eval/smoke-10.json`
- [x] **M0-05 A10 完整 LLM 单局复核**：IRONCLAD seed 11 / A10 运行到底，记录胜负、决策数、耗时、token。
  - 状态：已完成（2026-12-26 16:18 后台任务 `pwsh-6c7ac302e07645bd` 退出码 0）
  - 结果：`LOSS`、92 个决策、98 次请求；wall 1303.053 秒；216,959 tokens；7 次非法回复、6 次修复请求、1 次 fallback
  - 证据：`artifacts/llm-eval/ironclad-seed11-a10-full.json`、`ironclad-seed11-a10-full.jsonl`、`ironclad-seed11-a10-full.log`
- [x] **M0-05a A0 完整 LLM 单局诊断**：误按 A0 完成 152 决策、LOSS；保留为诊断样本，不作为 A10 基线。
  - 状态：已完成
  - 证据：`artifacts/llm-eval/ironclad-seed11-full.json`（1255.978 秒、227,783 tokens、4 次修复、0 fallback）
  - 修复：`configs/dsh-volcano-gateway.yaml` 显式设置 `eval.ascension: 10`；`EvalConfig` 缺省值改为 10；`tests/test_config.py` 增加回归断言
- [x] **M0-06 批量 reset/step/release 包装器与吞吐基准**：测 decisions/秒、games/小时、内存。
  - 状态：已完成（2026-12-26 16:35 +08:00）
  - 实施：新增 `SpireHostBatchEnv`（并行 host 子进程的 reset/step/release 封装）和 `scripts/bench_batch_host.py`；补 `tests/test_spire_host_batch.py` 的释放/终局/对齐校验。
  - 验证：`python -m pytest -q tests/test_spire_host_batch.py tests/test_native_env.py`，4 passed；正式基准 `artifacts/throughput/a10-firstlegal-b4-s16.json`：16/16 局终局，140 决策，wall 24.085 秒，5.813 decisions/秒，2391.56 games/小时，峰值总 RSS 1110.582 MB（8 个子进程/4 个 slot），平均 8.75 决策/局。
  - 口径：`first_legal`、无 LLM 调用的短局，主要用于 transport/启动吞吐基线；A10 完整 LLM 单局为 98 次请求 / 92 决策（M0-05）。
  - 证据：`src/spire_rsi/envs/spire_host_batch.py`、`scripts/bench_batch_host.py`、`tests/test_spire_host_batch.py`、`artifacts/throughput/a10-firstlegal-b4-s16.json`、`artifacts/throughput/` 烟测产物。
- [x] **M0-07 版本与产物核验固化**：把 host/vocab/catalog/checkpoint 哈希与复现命令写入可复查清单。
  - 状态：已完成（2026-12-26 16:35 +08:00）
  - 实施：新增只读核验脚本 `scripts/verify_versions.py`，校验固定 SpireHost dist、STS2 文件、SpireAdvisor `infer.py`、vocab/catalog 与六个 checkpoint 的存在性、字节数、SHA-256，并输出版本元数据；`docs/VERSION-MANIFEST.md` 记录完整指纹和复现命令。
  - 验证：`$env:PYTHONPATH='src'; python scripts\verify_versions.py` 输出 23 项全部 `ok`、`all_ok=True`、退出码 0；`python scripts\verify_versions.py --json` 可机读复核。
  - 证据：`scripts/verify_versions.py`、`docs/VERSION-MANIFEST.md`。

## M1：LLM 协议与基线

> 当前执行顺序（覆盖条目编号）：M1 已全部完成（M1-06/07/08 均有终态证据）。M2-01 已完成最小可观测失败挖掘（ADAPT-003 实跑验证公开状态与合法动作证据）；M2-02 的原子化编辑核心已完成并有测试；M2-03 的配对评测与统计门控已实现并用历史 aggregate 复核，真实 v5 门控暴露的 invalid/fallback 护栏方向错误已按 ADAPT-010 修正；M2-04 的谱系归档与复测记录核心已完成；当前执行 M2-05：D/E artifact 已接入实际评测 runner，真实外环入口已接通（ADAPT-008），E-seed 与 v5/v6/v7/v8/v9/v10 的 30 种子配对门控已写入（v5/v6/v7/v8/v9/v10 均不晋级）；v10 完成 30/30 后被门控拒绝（配对均值差 -1.2333、Holm p 0.3502），触发第三次停滞评审并已按 ADAPT-015 记录（`rounds_without_progress=0`、`pending_trigger=none`）；D 臂 30 种子对照已启动（ADAPT-015）；持久性复测待做。M2-00 状态机、运行 JSON/JSONL 台账与真实外环入口已实现，尚无真实晋级。

- [x] **M1-01 数据划分**：确定并落盘 `meta-train` / `meta-val` / `test` 种子范围，封存 `test`。
  - 状态：已完成（2026-12-26 16:37 +08:00）
  - 实施：新增 `configs/data-splits.yaml`（`M1-01-v1`）与 `src/spire_rsi/splits.py`：`meta-train` 1000–1099（100）、`meta-val` 2000–2029（30）、`test` 3000–3029（30，封存）；诊断种子 11–26 不与划分重叠。加载器默认 `access="rsi"`，读取 `test` 会抛 `SealedSplitError`，只有 `access="final"` 可以解锁。
  - 验证：`python -m pytest -q tests/test_data_splits.py`，4 passed；`docs/DATA-SPLITS.md` 记录封存规则与复现命令。
  - 证据：`configs/data-splits.yaml`、`src/spire_rsi/splits.py`、`tests/test_data_splits.py`、`docs/DATA-SPLITS.md`。
- [x] **M1-02 JSON 动作 schema 与日志 schema**：固定字段、版本号、合法性校验。
  - 状态：已完成（2026-12-26 16:39 +08:00）
  - 实施：新增 `src/spire_rsi/protocol.py`，定义 `spire-action-v1` JSON Schema、`spire-decision-log-v1` 决策日志和 `spire-episode-log-v1` 摘要校验；`llm-eval` 默认使用严格 JSON 动作协议，保留 `--action-format legacy-text` 复现 M0。`llm/spire_episode.py` 写入前校验日志并记录协议版本；动作拒绝额外字段、错误版本、非整数索引和越界动作。
  - 验证：`$env:PYTHONPATH='src'; python -m pytest -q`，43 passed；`tests/test_protocol.py` 14 项覆盖动作解析、旧文本兼容和 schema 校验。
  - 证据：`src/spire_rsi/protocol.py`、`src/spire_rsi/llm/spire_episode.py`、`src/spire_rsi/cli.py`、`tests/test_protocol.py`、`docs/LLM-PROTOCOL.md`。
- [x] **M1-03 零样本基线 B**：在 `meta-val` 上跑一批对局，记录胜率、invalid rate、token、延迟和置信区间。
  - 状态：已完成（2026-12-26 19:50 +08:00，后台 job `pwsh-93198f08f13b4576` 退出码 0）
  - 结果：30/30 局完成，0 error，30 LOSS；win rate 0.0，Wilson 95% CI [0.0, 0.1135]；3,534 decisions、3,668 requests、invalid replies 149（4.06%）、repairs 134、fallbacks 15（0.42%）。
  - token 与延迟：prompt 1,867,469 / completion 5,399,469（reasoning 5,343,152）/ total 7,266,938；242,231 token/局；平均单次 11.48 秒，平均单局墙钟 1,406.47 秒。
  - 楼层：确定性重放回填 30 局（`changed=30 skipped=0`，退出码 0），`furthest_floor` 均值 12.67、最大 28（seed 2013）、最小 6（seed 2018）；逐种子楼层已在重建后的 `aggregate.json` 中。
  - 实施：`src/spire_rsi/eval_stats.py`（Wilson 95% CI 与失败局隔离汇总）、`scripts/eval_llm_val.py`（可恢复批量、逐局原子摘要、`aggregate.json`）、`src/spire_rsi/floor_progress.py`、`scripts/annotate_floors.py`。
  - 修复：首轮正式批次遇到 `JSON_REPAIR_PROMPT.format` 花括号未转义导致 `KeyError`；已修复并增加回归测试。恢复守卫只跳过终态 `WIN`/`LOSS` 且无错误的摘要。
  - 证据：`artifacts/llm-eval/m1-03-meta-val-json/`（`aggregate.json`、30 份 `seed-*.json/.jsonl`）、`artifacts/llm-eval/m1-03-meta-val-json.log`、`artifacts/llm-eval/m1-03-floor-backfill.log`、`docs/EVAL-METHOD.md`。
- [x] **M1-04 bounded notes 基线 C**：实现经验记忆并评测。
  - 状态：已完成（2026-12-27 02:52 +08:00，后台 job `pwsh-73d8fecda0ef4d07` 退出码 0；30/30 评测终态，0 error，30 `LOSS`；负结果：预注册诊断 primary 未改善）
  - 留出评测：30/30 `LOSS`，win rate 0.0，Wilson 95% CI [0.0, 0.1135]；`furthest_floor` 均值 12.40、最大 29；3,697 decisions、3,846 requests、invalid 167（4.34%）、repairs 149、fallbacks 18（0.49%）。
  - token 与延迟：prompt 4,747,320 / completion 5,896,404（reasoning 5,837,540）/ total 10,643,724；平均单次 11.49 秒，平均单局墙钟 1,474.73 秒；批次墙钟 11,440.942 秒。
  - 对照 B：均值楼层 12.67 → 12.40（配对均值差 -0.27；9 升、12 降、9 平），胜率均 0；总 token 增加 46.5%（7,266,938 → 10,643,724），invalid 149 → 167；按当前诊断门槛未晋级。
  - 冻结 notes：10 次更新、3,300 字符、压缩 1 次；30 份评测摘要 notes SHA-256 全部一致（`f2c24c165edcdcfc5e8f4623eed09ed1d92bd61f58fa598d240015cb197d8dce`）。训练 10/10 `LOSS`，floor 9/15/15/8/9/7/15/17/11/17，均值 12.30；训练与 11 次反思合计 2,973,206 tokens（其中反思 27,822）。
  - 实施：新增 `src/spire_rsi/llm/notes.py`（有界笔记状态、反思追加、超预算压缩/确定性回退、摘要与成本记录）；`run_llm_episode` 支持可选 `notes`，仅把有界 Hints 追加到系统提示，不改动作协议、工具、控制流或逐决策上下文，并在摘要写入 `policy.kind=llm_bounded_notes` 和笔记字符数/SHA-256。
  - 执行：新增 `scripts/eval_llm_notes.py`（`--phase train|eval|all`，默认在 `meta-train` 顺序训练 10 局，`meta-val` 30 局并行评测；笔记状态 `notes.json`、逐局摘要/日志、按笔记哈希跳过已完成评测；反射调用成本单独记入笔记历史与 `aggregate.json`）。
  - 验证：`python -m ruff check --no-cache scripts/eval_llm_notes.py src/spire_rsi/llm/notes.py src/spire_rsi/llm/spire_episode.py tests/test_llm_notes.py` 通过；`python -m pytest --disable-warnings` → `506 passed`，退出码 0；`eval_llm_notes.py --help` 正常。若反思调用失败或返回空文，训练运行器保留已完成对局摘要，下次只重试反思而不重跑对局；训练未完成时跳过评测。
  - 证据：`artifacts/llm-eval/m1-04-bounded-notes/aggregate.json`、`train/seed-1000.json`…`seed-1009.json`、`eval/seed-2000.json`…`seed-2029.json`、`notes.json`、`artifacts/llm-eval/m1-04-bounded-notes.log`。
- [x] **M1-05 成本估算**：给出 RSI 每轮及总成本的估算方法。
  - 状态：已完成（2026-12-26 19:52 +08:00）；M1-04 结束后补充实测反思成本：10 次训练反思共 11 requests、27,822 tokens（prompt 16,440 / completion 11,382 / reasoning 9,833）。
  - 实施：新增 `src/spire_rsi/cost_estimate.py`（候选生成、训练/适应、反思、验证、最终测试的 token/金额/墙钟估算）；新增 `scripts/estimate_rsi_cost.py`（从 M1-03 `aggregate.json` 读取单局均值，可读 `notes.json` 估反思成本）。支持错误局开销系数 `--episode-overhead-factor`，proposal/reflection 未测时输出 `unmeasured_components` 与 null 金额，不假设单价。
  - 实测代入：`artifacts/cost/m1-05-rsi-cost.json`；默认 10 轮 × 4 候选 × 30 局验证 + 30 局最终测试共 1,230 局、297,944,458 token；串行约 20.0 天，4 并行理想约 5.0 天；单局均值 242,231 token、1,406.47 秒。输入/输出单价未提供，金额为 `null`；proposal/reflection token 仍标为未测。
  - 文档：`docs/COST-ESTIMATION.md` 给出 `T_round`/`T_total`/金额公式、候选包含失败与拒绝的计数口径、reasoning token 不重复计费、early stopping 双列报告要求。
  - 验证：`python -m pytest --disable-warnings` → `511 passed`，退出码 0；目标 Ruff 通过；`scripts/estimate_rsi_cost.py --help` 正常。
  - 证据：`src/spire_rsi/cost_estimate.py`、`scripts/estimate_rsi_cost.py`、`tests/test_cost_estimate.py`、`docs/COST-ESTIMATION.md`。
- [x] **M1-06 P 组现成 Agent harness 适配器与可行性**：为 DSH、Codex、MiniMax 提供只暴露 SpireHost 公开观测、合法动作和 `step` 的受限适配器；固定产品版本、模型和工具集，先做单局烟测与泄漏检查。
  - 状态：已完成（2026-12-27 06:56 +08:00，后台 job `pwsh-82adec6912514c90` 退出码 0）；DSH 单局烟测通过。Codex/MiniMax 当时未安装；2026-12-27 11:00 已补装并配置同模型，见下。
  - 实施：新增 `src/spire_rsi/p_group/mcp_server.py`（无第三方依赖的 stdio JSON-RPC MCP 服务，只暴露 `observe`/`step`，资源与提示为空）、`src/spire_rsi/p_group/spire_session.py`（SpireHost 公共帧会话、逐步落盘、楼层/工具错误统计、延迟启动避免 DSH probe 重复开局）和 `scripts/p_group_mcp_server.py`；`configs/dsh-spire-p.patch.yml` 关闭 shell/文件/网络/子代理等工具并接入 `mcp-spire`；`scripts/run_p_group_dsh.ps1` 提供可复现启动入口。
  - 验证：`python -m ruff check src\spire_rsi\p_group scripts\p_group_mcp_server.py scripts\summarize_p_group.py scripts\run_p_group_batch.py tests\test_p_group_mcp.py tests\test_p_group_aggregate.py tests\test_dsh_events.py` 通过；`python -m pytest --disable-warnings` → 521 passed，退出码 0；`dsh --profile headless --patch configs/dsh-spire-p.patch.yml --dump-config` 退出码 0；`with_dsh_gateway.ps1` 已补充导出 `VOLC_GATEWAY_API_KEY`。
  - 汇总链路：新增 `src/spire_rsi/p_group/dsh_events.py`（解析 DSH `--json` 事件并累计 usage、工具调用/错误、非法 JSON 行和终态）、`src/spire_rsi/p_group/aggregate.py` + `scripts/summarize_p_group.py`（胜率/Wilson CI、楼层、非法动作、工具调用、token、版本、可选基线配对比较），以及 `scripts/run_p_group_batch.py`（可恢复批量与失败归档）。
  - 可用性（2026-12-27 11:00 更新）：DSH 可用；Codex `@openai/codex@0.180.0` 与 MiniMax Code `@minimax-ai/code@0.9.2` 已安装。Codex 通过直接 exe、`--no-daemon` 和 `CODEX_HOME=configs/p-group/codex-home` 连接同一 `deepseek-v4.1-flash`，非交互 `exec` 烟测退出码 0；MiniMax custom provider `volcano-gateway` 的 `provider test` 返回 `available`，但 `mcode exec`/Agent 模式仍要求 MiniMax 账号登录，尚未完成 P 组对局。P-CODEX/P-MINIMAX 的 Spire MCP 适配器与批量 runner 仍待做。
  - 单局烟测验收（逐项通过）：seed 2000 / IRONCLAD / A10，DSH `0.2.2-alpha.2`；`summary.json` 为 `LOSS`、`completed=true`、`terminal=true`、`error=null`；470 decisions、471 tool calls、0 tool errors、0 invalid actions；`furthest_floor=43`、`final_floor=43`，与 `decisions.jsonl` 的 `after_total_floor` 最大值和末条 `total_floor`=43 一致；MCP 工具日志只出现 `observe`（1）与 `step`（470），DSH 事件流只出现 `mcp__spire__observe`（1）与 `mcp__spire__step`（470），参数仅 `action_index`；`unauthorized_tool_calls` 为空；`process.json` 的 `dsh_exit=0`，DSH 事件终态 `final.reason.kind=completed`，无 error 事件。
  - DSH 用量与墙钟：DSH 事件 472 个 usage step，input 664,661 / output 149,298 / reported total 17,532,039（`totalTokens` 含缓存读取口径）；MCP 会话墙钟 1,525.129 秒、DSH 进程墙钟 1,528.527 秒。汇总产物 `artifacts/p-group/m1-06-summary.json`，退出码 0。
  - 证据：`artifacts/p-group/m1-06/seed-2000/`（`summary.json`、`process.json`、`decisions.jsonl`、`tool_calls.jsonl`、`dsh-events.jsonl`、`dsh-stderr.log`）；`src/spire_rsi/p_group/`、`scripts/p_group_mcp_server.py`、`scripts/run_p_group_dsh.ps1`、`configs/dsh-spire-p.patch.yml`、`tests/test_p_group_mcp.py`、`docs/P-GROUP-COMPARISON.md`。
- [x] **M1-07 P 组现成 harness 产品对照**：在 `meta-val` 配对种子上运行 DSH、Codex、MiniMax（各自默认模型；支持时附加同一 `deepseek-v4.1-flash` 子臂），与 B/C 分表比较。
  - 状态：已完成（2026-12-27 08:23 +08:00，后台 job `pwsh-4125ec614ebc4216` 退出码 0，`batch complete: 30/30 failed=0`）
  - 结果：唯一可用产品 DSH `0.2.2-alpha.2`（`deepseek-v4.1-flash`、`reasoningEffort=medium`）30/30 终局、0 run error、30 `LOSS`；win rate 0.0（Wilson 95% CI [0.0, 0.1135]）；最高楼层均值 18.70、最大 40（seed 2005/2021）、最小 6；6,063 decisions；MCP 非法动作 0、未授权工具调用 0；MCP 工具错误 0。
  - 用量与延迟：DSH 报告 input 8,483,996 / output 2,223,589 / total 208,068,737（`totalTokens` 含缓存读取，与 B/C 记账口径不同）；平均进程墙钟 632.99 秒、MCP 墙钟 628.92 秒。
  - 对照（探索性，非确定性配对）：楼层均值 B 12.67 → P-DSH 18.70（配对均值差 +6.03，bootstrap 95% CI [+2.40, +9.77]，18 升/5 降/7 平，精确符号检验 p=0.0106）；C 12.40 → 18.70（+6.30，CI [+2.43, +10.43]，18/6/6，p=0.0227）。胜率均为 0，P-DSH 不并入 A–G 主表、不作为 RSI 训练/验证/晋级依据。
  - 异常与限制：seed 2000 发生 MCP 连接关闭后 DSH 重连并从头发起最终局（3 个 DSH `tool_result` 错误；首个连接 22 decisions，最终局 125 decisions、floor 11）；最终摘要只计最终局，DSH 工具/ token 计入重连前消耗，故 MCP 与 DSH 事件工具数有 3 observe/21 step 差异；无未授权调用。DSH 同种子非确定性（seed 2000 烟测 43 层 vs 批次 11 层）。本批开始时 Codex/MiniMax 本机未安装，二者未进入本批结果；后续已补装并完成同模型连通性检查（Codex 非交互烟测通过；MiniMax provider test 通过但 agent 登录未完成），P 组对局仍未跑，未伪造结果。
  - 验收：30 份逐局摘要的终局、楼层、决策数、工具白名单/参数、DSH 终态均通过检查（`PER_SEED_BAD_CHECKS []`）；汇总为 `artifacts/p-group/m1-07-summary.json`，30 个 `dsh_exit=0`、`missing_seeds=[]`。
  - 报告与证据：`docs/M1-07-P-GROUP-REPORT.md`；`artifacts/p-group/m1-07/`（30 个种子目录）、`artifacts/p-group/m1-07-summary.json`、`artifacts/p-group/m1-07-batch.log`。
- [x] **M1-08 B2 完整公开观测诊断臂**：在不加 notes、技能或派生摘要的前提下，补全模型可见的牌组与牌堆内容，隔离测量观测完整性。
  - 状态：已完成（2026-12-27 06:30 +08:00，后台 job `pwsh-dd158afa08714ff8` 退出码 0）；**负结果，不晋级**。
  - 结果：30/30 completed、0 error、30 `LOSS`；win rate 0.0，Wilson 95% CI [0.0, 0.1135]；最高楼层均值 12.73、最大 33（seed 2021）；3,523 decisions、3,708 requests、invalid 200（5.39%）、repairs 185、fallbacks 15；总 token 9,158,811；平均单次 12.86 s、平均单局墙钟 1,591.29 s。
  - 对照 B：楼层均值 12.67 → 12.73（配对均值差 +0.07，中位数 0，10 升/11 降/9 平；事后 bootstrap 95% 区间 [-1.97, +2.13]，区间跨 0）；胜率均 0；总 token +26.03%，invalid 149 → 200。按 B 基线分层：≤10 层 13 局配对均值 +1.54，11–17 层 13 局 +0.54，≥18 层 4 局 -6.25；失败切片为探索性。
  - 结论：诊断指标近乎持平且不确定性覆盖 0，协议错误与成本同时回退，高基线楼层段回归；保留为独立负结果，不并入 B/C、不改默认渲染器。
  - 报告与证据：`docs/M1-08-B2-REPORT.md`；B2 聚合与 30 份逐局摘要位于 `artifacts/llm-eval/m1-08-b2-meta-val-json/`，批次日志 `artifacts/llm-eval/m1-08-b2-meta-val-json.log`。
  - 实施：`PublicFrameRenderer(observation_mode="full_public_cards")` 输出 `DECK`、`DRAW PILE`、`DISCARD PILE`、`EXHAUST PILE` 多重集合（卡名、升级、费用；按 `(card_id, upgrade_level)` 稳定排序，只计 `COUNT`）。战斗内主机将牌组拆到抽/弃/消耗/手牌/出牌区时，当前牌组取这些公开区域的多重集合，不做抽牌顺序或隐藏状态推断；非战斗使用 `Zone.DECK`。不读取 `HDRAW`、`POS`、RNG 或 SpireNet 输出，不加入 notes/技能/派生伤害摘要。
  - 入口与记录：`run_llm_episode(..., observation_mode=...)` 将模式写入每局 `policy.observation_mode`；`eval_llm_val.py --observation-mode full_public_cards` 使用独立默认输出目录 `artifacts/llm-eval/m1-08-b2-meta-val-json`、写入 `aggregate.json.observation_mode`，并拒绝覆盖不同模式摘要；`full_public_cards` 与 notes 不可同时启用。
  - 验证（实现阶段）：`ruff check` 通过；`pytest --disable-warnings tests/test_llm_obs.py` → `7 passed`；全量 `pytest --disable-warnings` → `602 passed`；`eval_llm_val.py --help` 正常。真实主机 reset 后走到战斗帧（step=3）检查：B2 `DECK` 10（抽牌堆 5+手牌 5）、`DRAW PILE` 5 与抽牌堆 seat 计数一致；B 默认渲染无 `DRAW PILE` 行；无隐藏/位置字段。
  - 设计：状态渲染器增加当前牌组、抽牌堆、弃牌堆和消耗牌堆中的卡牌多重集合，按稳定键排序，不显示抽牌顺序；只使用公开状态，不读取 SpireNet 输出、RNG 或隐藏信息。
  - 控制：与 B 相同模型/服务版本、采样参数、动作协议、步数上限及 30 个 `meta-val` 配对种子；先只改观测内容，伤害/击杀线等派生摘要留作单独 ADAPT 条目。
  - 验收：已完成。B2 30 局逐局与聚合记录、楼层、协议错误和 token/延迟齐全；与 B 的配对差值和失败切片见报告；ADAPT-001 与 PROGRESS 已记录结论。
  - 记录：`docs/ADAPTATION-LOG.md` 的 `ADAPT-001`。

## M2：最小 RSI 闭环

- [ ] **M2-00 停滞反馈与适配评审**：连续无晋级时强制评审并修改适配，禁止无限重复同类失败编辑。
  - 状态：进行中（2026-12-28 02:36 +08:00；v5/v6/v7/v8/v9 五轮真实门控均未晋级；三轮停滞评审已按 ADAPT-012 完成 `revise_harness`，评审后 `rounds_without_progress=0`；v8 门控后为 1，v9 门控后为 `rounds_without_progress=2`、`pending_trigger=none`；v10 已注册并评测中；真实晋级分支仍待验证）
  - 规则：连续 3 轮无晋级触发普通评审，连续 5 轮触发强制评审；评审未完成时不得生成新 round；真正修改后清零，`CONTINUE` 保留计数，强制评审不得原样继续。阈值、评审选择和台账规则见 [ADAPTATION-LOG.md](ADAPTATION-LOG.md)。
  - 实施：新增 `src/spire_rsi/adaptation.py`（`StagnationPolicy`、`StagnationTracker`、审计快照）与 `tests/test_adaptation.py`；新增 `src/spire_rsi/adaptation_journal.py`（`AdaptationJournal`：原子写入运行 JSON、逐事件追加 JSONL 台账、重启恢复、前缀崩溃修复、策略/run_id 不一致拒绝）与 `tests/test_adaptation_journal.py`。
  - 外环接线（ADAPT-008）：新增 `src/spire_rsi/outer_loop.py` 与 `scripts/run_harness_rsi.py`。`record_gate()` 校验 incumbent 与 pending review，先写 `LineageArchive.record_gate()`，仅谱系接受时晋级，再调用 `AdaptationJournal.record_round()`；`record_review()` 转发真实评审写入。CLI 提供 `init/register-candidate/record-gate/review/status`。
  - 验证：`tests/test_outer_loop.py` 3 passed（3 轮触发 REVIEW、pending 重启保留、评审清除阻塞、晋级清零 streak、非法选择不写 journal）；全量 pytest 与 Ruff 结果见 PROGRESS。合成 30 种子 CLI 烟测写入 `evt-000003` 并更新 incumbent，仅验证接线，不是实际策略晋级。
  - 真实首轮（ADAPT-008）：E-seed 对 v5 的完整 30 种子配对门控已写入 `lineage:evt-000003`，`selected=None`、`promoted=false`、`rounds_without_progress=1`、`trigger=none`；v5 主指标与护栏均不合格（见 M2-05/ADAPT-010）。尚未触发 3/5 轮评审阈值，也尚无真实晋级。
  - 真实后续（ADAPT-013）：ADAPT-012 评审后 v8 完成 30 种子；真实门控写入 `lineage:evt-000009`，`selected=None`、`promoted=false`、`rounds_without_progress=1`、`pending_trigger=none`。v8 护栏全部通过但主指标配对差为负（见 M2-05 与 ADAPTATION-LOG）。
  - 真实后续（ADAPT-014）：v9 完成 30 种子并被门控拒绝，真实 `record-gate` 写入 `lineage:evt-000011`，`selected=None`、`promoted=false`、`rounds_without_progress=2`、`pending_trigger=none`，incumbent 仍为 E-seed；v10 已注册（`lineage_events=12`）并启动 30 种子，尚未门控。
  - 验收：首个真实 E-seed 对 v5 的 30 种子配对门控已写入，activation、rounds 与 trigger 已复核；真实晋级/评审分支仍待后续轮次验证，当前不勾选完成。
- [x] **M2-01 失败轨迹挖掘**：从 `meta-train` 采集失败模式。
  - 状态：已完成最小可观测闭环（10 局 v1 信号挖掘 + 1 局 v2 诊断验证）
  - 实施：新增 `src/spire_rsi/failure_mining.py`、`scripts/mine_failures.py` 与 `tests/test_failure_mining.py`；只读 `meta-train`（加载器拒绝其他划分），校验种子范围、摘要/日志配对和 JSON 格式，提取终局、幕/楼层、协议修复、动作分布、同层停滞候选及状态证据可用性。
  - 结果：M1-04 bounded-notes 训练 10 局（seed 1000–1009、1,127 decisions、1,175 requests）全部 `LOSS` 且最高只到第 1 幕；最高楼层均值 12.30、最小 7、最大 17；非法回复 50（4.26%）、48 个决策修复、2 次 fallback；战斗决策占 68.2%；0/10 局日志含公开状态/合法动作证据。
  - 限制：没有渲染给模型的公开状态、合法动作或敌人/玩家数值，伤害/目标/资源/路线/奖励/构筑/规则理解/随机性错误均不能从现有日志证实；同层连续决策只作排查候选，不当作循环或根因。自反思笔记也不作为客观失败标签。
  - 验证：`$env:PYTHONPATH='src'; python scripts\mine_failures.py --input-dir artifacts\llm-eval\m1-04-bounded-notes\train --output artifacts\m2-01\meta-train-c-bounded-notes.json` → `episodes=10 losses=10 mean_floor=12.30 invalid_replies=50 state_evidence=0`，退出码 0；目标测试 6 passed；全量 `614 passed`；目标 Ruff 通过。
  - 报告与证据：`docs/M2-01-FAILURE-MINING.md`；本地产物 `artifacts/m2-01/meta-train-c-bounded-notes.json`（不提交）。
  - 诊断日志与实跑：按 ADAPT-003 将决策日志升级为 `spire-decision-log-v2`，每步保存实际公开观测与合法动作标签；模型输入和动作协议不变。目标测试 `21 passed`，全量退出码 0，Ruff 通过。独立 `meta-train` seed 1000 实跑 74 decisions，74/74 行为 v2，空公开观测 0、空合法动作 0、动作不在合法集合 0；重跑挖掘 `state_evidence=1`。观察到高层高伤害意图下的无格挡攻击选择，以及 `SELECT_CARD` 选择带自伤文本的 `Infection`；仅作机制验证与因果候选，不作失败率外推。
  - 证据/限制：v1 的 10 局状态证据 0/10 保留原记录；v2 单局验证诊断链路，不加入 B/C 对照或晋级统计。更大样本失败率评估留给后续 RSI 运行和 M3 对照。
  - 下一步：进入 M2-02 原子化 harness 编辑（prompt、skill、memory、工具策略的版本化小步修改）。
- [x] **M2-02 原子化 harness 编辑**：prompt、skill、memory、工具策略可版本化地小步修改。
  - 状态：已完成（2026-12-27 09:15 +08:00；编辑核心与不变量已验证）
  - 实施：新增 `src/spire_rsi/harness/edits.py`。`HarnessEdit` 只允许一个 JSON 键路径和 `set`/`delete`；`apply_edit` 深拷贝基础内容、校验基础/候选快照、拒绝无变化/缺失路径/禁用键，并返回带父版本与内容寻址版本（规范 JSON SHA-256 前 16 位）的新 `HarnessArtifact`。支持 prompt、skills、memory、tool_policy、control_flow、serializer、retrieval；基础快照不变。
  - 验证：目标测试 `17 passed`，退出码 0；目标 Ruff `All checks passed!`；详见 [M2-02 报告](M2-02-HARNESS-EDITS.md)。
  - 限制：当前 runner 尚未消费候选 artifact，本次不改变模型输入/动作/策略得分，不新增行为 ADAPT；skill 目前用映射键存放，不支持数组下标单点插入。
  - 后续：候选 artifact 接入实际评测 runner 在 M2-05 完成；持久化与谱系在 M2-04 完成。M2-02 的本体验收只覆盖已验证的纯编辑原语。
- [x] **M2-03 候选评测与统计门控**：`meta-val` 配对种子、置信区间、多重比较控制。
  - 状态：已完成（2026-12-27 09:30 +08:00；门控核心与历史 aggregate 复核通过）
  - 实施：新增 `src/spire_rsi/gate.py`，强制完整官方 `meta-val` 30 个种子，实现配对 bootstrap 95% CI、双侧 sign-flip 置换 p、Holm–Bonferroni 校正与胜率/invalid/fallback/token/时延 guardrail；按 ADAPT-004 选择最大均值差候选。新增 `scripts/evaluate_gate.py` 供 aggregate 批量复核。
  - 验证：目标测试 `11 passed`，全量 `640 passed in 3.98s`，Ruff 通过；用 B/B2 历史 aggregate 复核得到 `selected=None complete=1/1`，均值差 `+0.0667`、95% CI `[-1.9667, 2.1667]`、tokens/game `+26.03%`，`not_eligible`。详见 [M2-03 报告](M2-03-GATE.md)。
  - 门控缺陷修复（ADAPT-010）：真实 v5 门控暴露 `invalid_reply_rate`/`fallback_rate` 护栏误用 `delta >= -margin`，导致上升超阈值仍通过；已改为 `delta <= margin`，新增两项超限拒绝测试。目标 `13 passed`，全量 `694 passed in 4.51s`，退出码 0，Ruff 通过；v5 复算结果仍 `selected=None`、`eligible=false`，并正确列出两项 `guardrail_failed`。
  - 限制：未接入实际 RSI 外环或新候选判分；B/B2 是历史复核，不新增模型运行。
- [x] **M2-04 谱系归档与持久性复测**：保存候选、改动理由、结果和复测记录。
  - 状态：已完成归档与复测记录核心（2026-12-27 09:59 +08:00；按 ADAPT-005 记录，未新增模型运行）
  - 实施：新增 `src/spire_rsi/harness/lineage.py`。单一追加式 JSONL 台账在写入前校验状态并 `flush` + `fsync`；记录根/候选不可变快照、父版本、改动理由、门控报告、唯一晋级及后续复测；启动时重放重建。晋级要求门控选中、当前 baseline 和父版本一致；复测要求至少一次后续晋级、记录时间在后、baseline 与晋级时一致，并用 `true`/`false`/`null` 区分保留、未保留、数据不完整。
  - 验证：目标 `13 passed in 0.22s`，全量 `653 passed in 4.02s`，Ruff `All checks passed!`；详见 [M2-04 报告](M2-04-LINEAGE.md)。
  - 限制：单写者台账，无文件锁、外部签名或哈希链；结构与引用一致不等于报告防伪。实际候选生成、runner 消费、真实晋级和持久性复测仍待 M2-05/外环，不能用测试夹具代替。
  - 后续：进入 M2-05，把候选 artifact 接入实际 runner，运行 D/E 主实验臂并产出真实门控/复测记录。
- [ ] **M2-05 主实验臂 D/E**：纯 harness RSI 与完整 harness RSI 对照。
  - 状态：已暂停（2026-12-28 08:38 +08:00，用户要求暂停检查进展；E-seed 与 v5/v6/v7/v8/v9/v10 均已完成 30 局；v5/v6/v7/v8/v9/v10 的门控均不晋级；v10 于 06:02 完成 30/30、0 胜 30 负，门控拒绝，`rounds_without_progress=3` 触发第三次停滞评审并已按 ADAPT-015 记录，评审后 `rounds_without_progress=0`；D 臂 30 种子对照评测被中止于 23/30、全部 LOSS、0 error、平均 floor 14.2609，同一 23 种子 E-seed 均值 14.2174（描述性 D-E=+0.0435，非最终门控），job `pwsh-3f28118d99ce422c` 已 killed、7 个种子未完成；30 分钟与每日定时任务均已删除，暂停期间不自动启动下一轮）
  - 已完成：新增公开运行时编译与 D/E artifact 消费者；`run_llm_episode` 可加载 artifact 并记录版本、元数据与每步确定性工具输出；`eval_llm_val.py` 支持 `--harness-artifact/--harness-arm`、独立输出目录与恢复守卫；新增 D/E 种子 artifact（`configs/harness/`）。
  - 延迟优化（ADAPT-007）：新增 `inference` 预算区段与 `control_flow.bypass_forced_actions`；逐决策记录请求的 reasoning effort、max_tokens、timeout 与来源；语义强制动作可零 LLM 调用旁路。候选 `e-reflex-v5`（`h-5d08fb2d4be173f8`）30 决策烟测 76.96 秒、24,503 tokens、0 非法、floor 4；v3 30 决策 129.35 秒、4 次非法（已修复），v4 206.36 秒、3 次非法。短烟测不作为胜负或晋级证据。
  - 验证：`tests/test_harness_runtime.py` 11 项通过，客户端新增 none 推理测试；ADAPT-007 全量 `665 passed in 4.07s`，Ruff 通过；E 种子 seed 2000 / 3 决策短烟测 4 次请求、0 error、1 次非法回复修复。
  - 外环接线（ADAPT-008）：新增 `src/spire_rsi/outer_loop.py`、`scripts/run_harness_rsi.py` 与 `tests/test_outer_loop.py`；真实 lineage run 目录 `artifacts/rsi-loop/m2-05-v5-gate` 已初始化（root `h-65181666de6f282b`，candidate `h-5d08fb2d4be173f8`），合成 CLI 烟测完成“门控→谱系→晋级→`record_round()`”全链路。
  - 确定性规则树（ADAPT-009）：新增 `src/spire_rsi/harness/rules.py`，artifact 的 `control_flow.rules` 用公开特征和合法动作标签匹配，命中则零 LLM 选首个匹配动作并记录 `harness_rule`/`rule_id`，未命中回退模型；E 专属并有限深、节点数、规则数和类型校验。新增候选 `configs/harness/e-rule-v6.json`（`h-accb89b91f9fb793`，parent 仍为种子 `h-65181666de6f282b`），含 `lethal-block` 与 `free-attack` 两条规则。验证：规则/运行时目标 26 passed，全量 692 passed，Ruff 通过；v6 于 13:58 注册（lineage_events=4）并完成 30 种子评测，14:25 记录为门控拒绝。
  - 长任务：2026-12-27 11:17 +08:00 启动 job `pwsh-4e358b4fff3642fc`，按序运行 E-seed（`h-65181666de6f282b`）与 v5（`h-5d08fb2d4be173f8`）的 30 个 `meta-val` 种子，各 8 workers；输出 `artifacts/llm-eval/m2-05-e-h-65181666de6f282b-meta-val` 与 `artifacts/llm-eval/m2-05-v5-h-5d08fb2d4be173f8-meta-val`，日志 `artifacts/llm-eval/m2-05-e-seed-full.log` 与 `artifacts/llm-eval/m2-05-v5-full.log`。仅保留这一个长任务；下一轮只检查进度，不重复启动。11:55 检查：job 仍在运行；E-seed 已有 6 个终局摘要（2002–2007，均 LOSS，floor 11–24），seed-2000 仍在深局推进；v5 输出目录尚无摘要。12:25 检查：job 仍在运行；E-seed 已有 16 个终局摘要（2000–2014、2017，均 LOSS，floor 8–27，均值 15.63），其余种子仍在跑；v5 输出目录仍无摘要。12:55 检查：job 仍在运行；E-seed 已有 26 个终局摘要（全部 LOSS，floor 6–27，均值 13.54），剩余 4 个种子仍在跑；v5 输出目录仍无摘要。13:25 检查：job 仍在运行；E-seed 已有 29 个终局摘要（全部 LOSS，floor 6–27，均值 13.90），仅 seed-2026 仍在跑（step 310）；v5 输出目录仍无摘要。13:55 检查：E-seed 已完成 30 局（全 LOSS，floor 6–29，均值 14.40；batch 7816.486 秒；aggregate 已生成），job 继续顺序运行 v5；v5 已有 29 个终局（全 LOSS，floor 3–17，均值 9.28，token 均值 94,321），仅 seed-2026 仍在跑。
  - 真实门控结果（2026-12-27 13:58；ADAPT-008/ADAPT-010）：E-seed 对 v5 的 30 种子配对门控写入 `lineage:evt-000003`，`selected=None`、`promoted=false`、`rounds_without_progress=1`、`pending_trigger=none`；配对均值差 `-4.8667`，95% CI `[-7.0, -2.9333]`，Holm p `0.0002`。E-seed 与 v5 均为 0 胜，v5 `mean_furthest_floor` 9.53 低于 14.40；v5 每局 token 97,159 对 297,846、每局墙钟 376 秒对 1,630 秒，成本显著下降但不晋级。修复后 guardrail 复算还判定 `invalid_reply_rate`（+0.0469 > 0.02）与 `fallback_rate`（+0.0147 > 0.01）超限。
  - 真实门控结果（v6，2026-12-27 14:25）：E-seed 对 v6 的 30 种子配对门控写入 `lineage:evt-000005`，round `m2-05-v6-e-seed-paired-1`，`selected=None`、`promoted=false`、`rounds_without_progress=2`、`trigger=none`。v6 30/30 完成、0 胜、30 负，平均最高楼层 `9.67`（E-seed `14.40`），invalid rate `8.56%`（E-seed `3.90%`）；配对均值差 `-4.7333`，95% CI `[-7.0333,-2.5333]`，Holm p `0.0003`。拒绝原因：主指标差值不为正、CI 下界不为正、`guardrail_failed:invalid_reply_rate`（+0.0467 > 0.02）；成本降至每局 84,655 tokens、平均墙钟 338 秒。全部 169 条非法记录都是 COMBAT 的 `finish_reason=length`（低推理/2048 输出预算被耗尽）。
  - v7 完成与真实门控（2026-12-27 15:16）：v7 `h-d20eab620a0c92da` 30/30、0 胜、30 负，平均 `furthest_floor=10.3333`（E-seed `14.40`），invalid `9.9958%`、fallback `1.4762%`，每局 tokens `130,483`、每局墙钟 `693.9` 秒，batch `2,814.415` 秒。配对门控写入 `lineage:evt-000007`：均值差 `-4.0667`，95% CI `[-6.4333,-1.6333]`，Holm p `0.0031`，拒绝原因含主指标不为正、CI 下界不为正、invalid 与 fallback 护栏超限；`selected=None`、`promoted=false`、`rounds_without_progress=3`、`trigger=review`。
  - 停滞评审（2026-12-27 15:16）：按 ADAPT-012 选择 `revise_harness`，停止推理预算压缩主轴；评审后 `rounds_without_progress=0`、`pending_trigger=none`。原因：三轮失败都伴随压缩预算后的质量与协议回退，继续同向调整无证据；下一轮只隔离公开规则树。
  - v8 隔离规则树完成与真实门控（2026-12-27 17:30）：job `pwsh-90bbef4a6e3a405e` 退出码 0；v8 `h-18dac7a7ec9d5e32` 30/30、0 胜、30 负，平均 `furthest_floor=12.3333`（E-seed `14.40`），最大 24，invalid `4.9421%`、fallback `0.3836%`，每局 tokens `238,792.53`、每局墙钟 `1,340.84` 秒，batch `7,944.72` 秒。详细门控 `artifacts/gates/m2-05-v8-detailed-gate.json`：配对均值差 `-2.0667`、95% CI `[-4.5333, 0.3667]`、Holm p `0.1232`；拒绝原因 `primary_difference_not_positive`、`primary_ci_lower_not_positive`、`holm_adjusted_p_above_alpha`；invalid/fallback/token/wall 护栏全部通过。真实 `record-gate` 写入 `lineage:evt-000009`，round `m2-05-v8-e-seed-paired-1`，`selected=None`、`promoted=false`、`rounds_without_progress=1`、`pending_trigger=none`，incumbent 仍为 E-seed `h-65181666de6f282b`。
  - v8 规则行为分析（2026-12-27 17:32）：30 局共 3,650 决策，`harness_rule=597`（16.36%；`lethal-block=105`、`free-attack=492`），LLM=3,053；全部 30 个种子均至少命中一次规则。规则命中数与逐种子 floor 差的 Pearson r 为 0.209（n=30，仅描述性相关，不作因果结论）。首匹配按动作列表顺序选择，攻击/格挡动作未按公开标签中的伤害或格挡数值排序，是 ADAPT-013 的直接改进点。
  - v9 完成与门控拒绝（2026-12-28 02:30）：续跑 job `pwsh-83e0a3b1546b471e` 退出码 0，30/30、0 error，0 胜 30 负，平均 `furthest_floor=11.6667`（E-seed `14.40`），最大 28，invalid 116（4.0888%）、fallback 7（0.2171%），3,225 decisions、2,837 requests，每局 tokens `195,101.13`、每局墙钟 `1,068.53` 秒。详细门控 `artifacts/gates/m2-05-v9-detailed-gate.json`：配对均值差 `-2.7333`、95% CI `[-5.6333, 0.3000]`、Holm p `0.0960`；拒绝原因 `primary_difference_not_positive`、`primary_ci_lower_not_positive`、`holm_adjusted_p_above_alpha`，护栏全部通过。真实 `record-gate` 写入 `lineage:evt-000011`，round `m2-05-v9-e-seed-paired-1`，`selected=None`、`promoted=false`、`rounds_without_progress=2`、`pending_trigger=none`，incumbent 仍为 E-seed `h-65181666de6f282b`。
  - v9 规则行为分析（2026-12-28 02:32）：3,225 决策中 174 个含动态 `{HitCount:choose(2):twice|2 times}` 标签（232 次），旧解析按单段伤害计分。COMBAT 2,192 决策中 `free-attack=373`、`lethal-block=124`、LLM=1,695；`lethal-block` 触发的 124 次中仅 4 次单张格挡足以覆盖 incoming，120 次不足，说明规则过度强制格挡是 v9 质量回退的直接候选原因。按 v10 更保守条件在 v9 日志上回放：`lethal-attack-single=134`、`lethal-block=4`、`free-attack=349`、LLM=1,705；原 `lethal-block` 106 次回退 LLM、14 次改走致死攻击、4 次保留，24 次原 `free-attack` 升级为致死攻击，96 次原 LLM 决策新增致死攻击。
  - v10 规则动作质量候选（2026-12-28 02:36；ADAPT-014）：补齐动态 `HitCount` 总伤害解析；新增公开 `has_lethal_attack`/`can_full_block` 特征与 `lethal` selector，要求单敌人、公开伤害覆盖目标 HP+格挡才走致死攻击；`lethal-block` 仅在单张格挡足以完全覆盖 incoming 时强制。规则顺序 `lethal-attack-single`、`lethal-block`、`free-attack`、`end-turn-no-playables`；`configs/harness/e-rule-v10.json` 版本 `h-3059eb30c6239d53`，parent 仍为 E-seed，`register-candidate` 返回 `lineage_events=12`。验证：全量 `706 passed in 4.23s`，Ruff `All checks passed!`。06:02 评测完成 30/30、0 error、0 胜 30 负，平均 floor 13.1667（E-seed 14.40），max floor 29；invalid rate 4.8718%、fallback rate 0.5330%，每局 tokens 264,290.43、每局墙钟 1,442.26 秒；3,940 decisions 中规则命中 580（14.72%：free-attack 455、lethal-attack-single 122、lethal-block 3）。详细门控 `artifacts/gates/m2-05-v10-detailed-gate.json`：配对均值差 -1.2333、95% CI [-3.6342,1.2333]、Holm p 0.3502，拒绝原因为主指标差不为正、CI 下界不为正、Holm p 超阈值；invalid/fallback/token/wall/win 护栏全部通过。真实 `record-gate` 写入 `lineage:evt-000013`（round `m2-05-v10-e-seed-paired-1`），`selected=None`、`promoted=false`、`rounds_without_progress=3`、`trigger=review`；随后按 ADAPT-015 完成真实 review（`choice=revise_harness`），状态回到 `rounds_without_progress=0`、`pending_trigger=none`，incumbent 仍为 E-seed。D 臂评测 job `pwsh-3f28118d99ce422c` 已启动，输出 `artifacts/llm-eval/m2-05-d-h-7bb56b27490b7ffb-meta-val`，日志 `artifacts/llm-eval/m2-05-d-seed-full.log`；当前为唯一长任务，下一轮只检查进度、不重复启动。
  - 待完成：等待 D 臂 30/30 与聚合；D/E 控制对照分析、持久性复测；若 D/E 显示 E 增量不足，再设计更广的公开状态规划工具/决策树候选；M2-00 后续真实晋级分支待验证。
  - 报告：[M2-05 运行时报告](M2-05-HARNESS-RUNTIME.md)；适配记录 ADAPT-006、ADAPT-007、ADAPT-008、ADAPT-009、ADAPT-010、ADAPT-011、ADAPT-012、ADAPT-013、ADAPT-014。

## M3：PPO 辅助与严格对照

- [ ] **M3-01 value/critic 接口审计**：确认可用 head 与隐藏信息边界。
  - 状态：待办
- [ ] **M3-02 F 组 PPO-assisted 实验**：单独标记、单独报告。
  - 状态：待办
- [ ] **M3-03 教师偏差审计与匹配 PPO 重训评估**。
  - 状态：待办
- [ ] **M3-04 战略层与低层自动化分层方案**：LLM 负责流派、卡组成型、跨幕与资源等关键决策；低层策略网格负责原子动作，上一版 SpireNet 执行器方向已撤回。
  - 状态：v0.2 四循环架构已实现（2026-12-29；ADAPT-022）；ADAPT-023 完成实体特征 holdout 消融，未晋级；此前 ADAPT-017/018/019/020/021 完成 H v0.1、教师辅助网格、状态价值头与 DAgger；ADAPT-024 完成全决策类型教师一致性诊断，确认 COMBAT/CARD_REWARD/SHOP/CARD_SELECT 是瓶颈；ADAPT-025 已落地全类型教师采集（50 种子、37,279 决策、10 类）、`decision-text-v1` 通用特征、按 kind 的低层候选模型训练与 `DistilledLowLevelPolicy` 运行时适配，并修复 CARD_REWARD Skip 后的 REWARD 循环。全量模型验证集 top1：COMBAT 0.5422、CARD_REWARD 0.6250、CARD_SELECT 0.4079、SHOP 0.4333、MAP 0.8721、REST 0.8601、EVENT 0.8801、REWARD 0.8034、TREASURE 1.0000、CRYSTAL 0.0000；holdout20 floor 均未超过基线 11.6（仅 COMBAT 11.0、仅 CARD_REWARD 9.5、两者 9.8、全模型 10.2、非 COMBAT/CARD_REWARD 10.15），skip-bias 0.2 亦未改善。ADAPT-026 第一轮 DAgger 采集 4,093 决策、9 类；仅 DAgger COMBAT holdout20 **12.55**（max 22），首次超过基线 11.6，但配对差 +0.95、CI [-0.951,3.05]、p=0.421，未达统计门槛；CARD_REWARD 9.2、两者 10.75、COMBAT+非战斗 11.4。默认仍为启发式网格，显式 `SPIRE_LOW_LEVEL_MODEL_DIR` 启用。DAgger 第二轮 holdout20 12.4；h128/64 12.95（max 24），第三轮数据扩展 12.7；运行期集成 `ensemble-b` 13.2（max 24）但墙钟 4.64s/局超 25% 护栏；离线集成蒸馏 12.25、硬标签 11.9，均未晋级。ADAPT-028 新增战斗特征 v2（177→189 维：目标意图/状态、卡牌升级），v1/v2 版本化兼容；50 种子 v2 采集完成（5,589 决策），v2 h128 holdout20 仅 10.0（max 21），低于 v1 12.95，弃用。ADAPT-029 新增运行态 128 维可解释编码与线性价值头（验证 r 0.19–0.21）、教师执行成功轨迹采集（1000–1009 共 7,167 决策、9 胜 1 负）；教师轨迹单独/合并 COMBAT BC holdout20 仅 10.5/10.65，不晋级。ADAPT-030 判定线性 hash 不足，转入可解释性研究：显式词表/概念瓶颈/GAM/GA2M/FM + 忠实性评估，详见 `INTERPRETABILITY-RESEARCH.md`。默认仍为启发式网格。
  - 实现：`run_plan.py`（结构化 RunPlan/校验/部分合并）、`policy_grid.py`（`policy-grid-v0.2`：显式规则 + 可选静态 MLP/blend + `SPIRE_GRID_STATIC_RATINGS` 开关）、`strategy.py`（触发/预算/LLM 战略调用）；v0.2 新增 `policy_contract.py`、`memory.py`、`skills.py`、`strategic_packet.py`、`evolve.py`、`entity_features.py` 与 `scripts/feedback_evolve.py`；`collect_teacher_combat.py`/`train_combat_mlp.py` 增加 `--entity-features entity-hash-v1`；CLI 增加 `--strategy-mode {none,grid,llm}` 等参数；teacher 采集/训练脚本加入 meta-train 种子与归一化护栏；`tests/test_llm_strategy.py`/`tests/test_v02_architecture.py` 覆盖核心契约、路由、记忆、技能、进化器与静态先验开关。
  - 验证：2026-12-29 v0.2 全量 pytest `731 passed in 4.15s`、退出码 0（`artifacts/llm-eval/pytest-adapt022.log`），目标文件 Ruff `All checks passed!`；此前 2026-12-29 全量 pytest 722 项；2026-12-28 全量 `719 passed`。seed 2000 H LLM 烟测 66 决策、1 次战略调用、2,994 token、墙钟 13.203 秒、floor 5，计划 revision 0→1；纯网格烟测 1.927 秒、floor 5。单种子只作链路验证，不作质量结论。
  - 网格结果（meta-val30，平均 floor/胜场）：teacher-assisted 默认 v0.2 10.6333/0 胜、4.25 秒；clean（关静态表）10.1333/0 胜、2.80 秒；干净数据 MLP 纯模型 10.1667/10.5667、blend1.0 9.9333，均未超过启发式，已拒绝作为默认。默认启发式读取 SpireNet 静态 removal-ratings 卡表，按 teacher-assisted 单列；教师辅助/clean 不混合。
  - 能力层结果（ADAPT-019）：状态特征模型在 meta-train holdout20 上 11.0–11.65，meta-val30 仅 10.0667（拒绝）；DAgger 第一轮 teacher-assisted 模型 meta-val30 为 12.0667/0 胜，配对差 +1.4333（对默认 10.6333，CI [0.2667,2.7333]，p=.0349），仍 0 胜且按两候选 Holm 校正不晋级；状态价值头 val_mae .0361、corr .5580。DAgger 第二轮 holdout 11.60，低于第一轮 11.75，停止继续迭代。
  - 价值搜索结果（ADAPT-020/021，meta-train holdout1030–1034）：默认网格 12.4/0 胜/2.1416 秒；无价值差门控搜索 10.2/0 胜/5.1848 秒；加 `min_value_gain=0.02` 后 12.4/0 胜/5.2792 秒；扩容价值头 v2（val_corr .5838）搜索仍 12.4/0 胜/5.067 秒，均无提升且墙钟约 2.46 倍。搜索默认关闭，不进入 meta-val；价值头缺 afterstate 标签且预测偏正，下一步改标签/特征或只在高影响节点启用。
  - 实体特征结果（ADAPT-023，meta-train holdout seeds1030–1049，20 局全 0 胜）：clean 11.00；state 11.60；state+entity 11.75；state+context 11.25；state+context+entity 11.60。state→state+entity +0.15（CI [-0.40,0.65]，p=.7130）；state+context→+entity +0.35（CI [-0.10,0.90]，p=.3224）。未达晋级门槛，`entity-hash-v1` 保持可选。
  - 待完成：v2 特征已验证无提升（holdout20 10.0），下一步转向动作列表上下文/DeepSets 或自博弈 RL，而不是继续加同分布教师数据。达到 floor≥17 后扩展 SHOP/REST/MAP/EVENT/CARD_SELECT，再做 whole-turn 搜索/RL/自博弈，目标 floor≥30。路由/记忆消融尚无第二低层策略与可复用 active 记忆来源，待低层能力改善后再做；最后完成 meta-val A0/A1/H 30 种子对照与门控；不再继续盲扫同一组权重。历史 `MacroPolicy`/`SpireNetExecutor` 只保留为历史实现。

- [ ] **M3-05 可解释性研究主线**：用显式词表/概念瓶颈/GAM/GA2M/FM 替代线性 hash；建立真实结局标签与解释忠实性评估。
  - 状态：2026-12-29 立项（ADAPT-030），产出 [`INTERPRETABILITY-RESEARCH.md`](INTERPRETABILITY-RESEARCH.md)；`run-state-hash-v1` 退役为失败基线。ADAPT-031 已落地 `run_concepts.py`、`run_state_from_summary`、`collect_run_outcomes.py`、`train_interpretable_value.py`、`evaluate_explanations.py`；同 split 教师 pwin：hash r 0.2132、显式词表 0.1739、概念模型 0.4350（30 特征）、概念成对交互 0.0569–0.2035（465 维过拟合）。ADAPT-032 扩充到 100 局（93 胜 7 负、76,399 行），真实 win 模型验证 AUC 0.456–0.497、Brier 0.072–0.081，训练集明显过拟合；失败样本仍少。ADAPT-033 校准 action-noise：noise 0.02 的 58 局为 47 胜 11 负（42,778 行），真实 win 模型验证 AUC 0.576–0.594、Brier 0.130–0.156；0.03/0.04 可继续补混合样本。ADAPT-034 的 noise 0.04 共 50 局为 28 胜 22 负（30,721 行），验证 AUC 概念 0.5901/GAM 0.6059，显式词表过拟合（0.4257）；解释删除曲线 Top-1 0.2422 vs 随机 0.0330。ADAPT-035 试跑纯 LLM 逐步控制：seed 1030 的 40 决策需 42 请求/70,608 tokens/425.4s，floor 5；同 seed grid 40 决策 2.255s、floor 6，逐动作 LLM 成本不可接受，下一步试整回合计划。ADAPT-036 将 4% 噪声扩到 100 局（56 胜 44 负、62,038 行），验证 AUC 概念 0.5832/3 箱 GAM 0.5657/8 箱 0.5847/GA2M 0.5961（GA2M 校准差）；概念模型 Brier 0.2268、ECE 0.0700，反事实选牌 Top1 仅 26.5%，Top-10 稳定性 Jaccard 0.43–0.54，LLM 可用性代理带信号 8/8、无信号 6/7 有效；无模型晋级。ADAPT-037 校准：Platt Brier 0.2229/log loss 0.6441/ECE 0.0625，isotonic Brier 0.2218/ECE 0.0454 但 log loss 0.6906；独立切分 Top-10 Jaccard 0.11–0.33、预测相关 0.29–0.37，稳定性不达标。ADAPT-038 强 L2 0.5 改善校准（ECE 0.0126）；top8 概念子集 AUC 0.6021/Brier 0.2163/ECE 0.0099；top8 独立切分 Top-5 Jaccard 0.667、权重 Pearson 0.04–0.30、预测 Pearson 0.92–0.96；独立 CARD_REWARD 排序模型 teacher top1 63.67%，远高于概念反事实 26.5%。ADAPT-039 扩到 200 条 4% 噪声轨迹（同 100 种子 × 两条噪声轨迹，118 胜 82 负），top8 AUC 0.6154/Brier 0.2027/ECE 0.0216；独立稳定性 Top-5 Jaccard 0.43–0.67、预测相关 0.93–0.98、权重相关 0.48/0.21/-0.12；提升有限。ADAPT-040 纠正目标为 AIow | STS2 AI Assistant（3856723951）；公开 benchmark 的 AIow v6 unified 为 5000 局 A10、97.46% 胜率、平均楼层 48.48，卡牌/遗物统计公开；详见 `docs/AIOW-BENCHMARK.md`。ADAPT-041 完成卡牌映射 243/245、AIow 指标相关性（pick_rate vs 我们 logit 0.304，win_rate_lift vs logit 0.030）和 AIow 风格报告脚本。ADAPT-042 完成 Regent A10 pure teacher 100 局（95 胜 5 负）与 4% 噪声 100 局（57 胜 43 负）；pure teacher CARD_REWARD val_acc 58.99%，noise 59.93%；同角色 AIow 相关性：pick_rate vs logit 0.377（offered≥50 0.678），win_rate_lift vs logit 0.012（Spearman -0.188）。ADAPT-043 Regent 概念模型：top8 AUC 0.6677/Brier 0.1979/ECE 0.0343，优于全 30 概念（AUC 0.6466）和 GAM/GA2M。ADAPT-044 Regent card-outcome 候选级逻辑回归 AUC 0.6786，但每卡分数与 AIow win_rate_lift 基本无关（全部 n=145 Pearson -0.059；offered≥50 Spearman -0.251），仍不是 card-quality ranker。ADAPT-045 Regent 4% 噪声扩到 200 轨迹（116 胜 84 负）；100 vs 200 局 raw/matched/IPW/explicit 估计相关 0.684/0.725/0.685/0.757；但与 AIow lift 仍无相关（raw Pearson -0.169/Spearman 0.001）。ADAPT-046 将低层策略与概念模型接入 H：`--low-level-model-dir`、`--concept-model`、`--concept-low-win`；烟测 low_level_policy=distilled_low_level、concept P(win)=0.6043、战略调用 changed。ADAPT-047 meta-val30：baseline H LLM+grid mean 10.5667/max22/0胜；candidate H+low-level+concept mean 12.5667/max17/0胜；配对差 +2.0、95% CI [0.8333,3.2667]、p=0.0039，tokens +21.36%、wall +22.41%，门控 eligible。全量 pytest 750 passed。
  - 待完成：用 action-noise 或更多种子扩充平衡的胜负样本（单独标注 policy/noise）；继续加入 GAM/EBM、GA2M/FM、概念瓶颈；补充稳定性、反事实一致性、校准和 LLM 可用性评估；未过门槛不进入默认策略。

## M4：OOD 与规模扩展

- [ ] **M4-01 OOD 切片**：留一角色、未见卡牌/遗物/事件、Ascension/版本切片。
  - 状态：待办
- [ ] **M4-02 最终统计报告与结论**：in-distribution 与 OOD 差距、可迁移能力、限制。
  - 状态：待办

<a id="ex"></a>

## EX 决策解释与持续改进

[详细方案](SpireAdvisor-Explanation-Research-Plan.md) · [六份并行工单](ex/README.md) · [Dot 总指令](ex/DOT.txt) · [共享约定](ex/CONTRACT.md) · [开发题](ex/CASES.md)

直接在 `main` 协作，由主代理统一集成。先做铁甲战士 Standard A10。SpireAdvisor 保留唯一默认决策权。EX 产物与 B/C/D/E 隔离。夹具、真实推理和实际续打分别验收。

- [x] **EX-00 规划与任务拆分**（已完成）　已交付研究方案、接口、验收题和六份工单。以下是实施任务。

### 第一批 · 离线起步与早期回答

- [x] **EX-01 公开题面与动作键**（已完成：人工离线题面与动作键验收通过，[W1](ex/01-public-replay.md)，EX-00）
  - **当前证据**　离线 19/19；真实公开帧覆盖另验。
  - **验收**　完整牌组、首领与路线、遗物药水、两跳衍生、选牌目的、双语规范 ID。验缺图、同名目标、临时回收和 81 项。

- [x] **EX-02 去重、隔离与数据分组**（已完成：离线隔离与分组流程通过，[W2](ex/02-blind-eval.md)，先做夹具，联调接 EX-01）
  - **当前证据**　夹具与负例通过；独立真实组仍未采集。
  - **验收**　同局、同模板、同种子和近重复合组再切分。验证检索、缓存、正文及主臂不泄漏。

- [x] **EX-03 全候选离线核对**（已完成：T4 人工全候选审计通过，[W5](ex/05-evidence.md)，EX-01，替身可先做）
  - **当前证据**　中文原文见 artifacts/explain/20261226-batch-a/reports/t4-zh.txt。
  - **验收**　T4 两张均输跳过、超过跳过仍非首选。核对最终中文、全场排名、禁选、强制与缺项。

- [ ] **EX-04 两个环境分别预检**（进行中：本机 v0.115.0 I 真实 CPU 加载成功，v0.114.0 H 阻塞，[W3](ex/03-teacher.md)，EX-00，H 衔接 M0-07）
  - **验收**　I 检查离线推理包和版本，H 检查同版 Host、游戏与难度。分别报告具体缺项，不用 H 阻塞 I。

- [x] **EX-S 早期回答对照**（已完成开发试点：40 轮真实 DeepSeek 官方 API 对照与人工终审完成，[W6](ex/06-rsi.md)，EX-01、03，开发题隔离）
  - **当前证据**　在 5 屏真实历史开发局面完成 20 轮 `deepseek-flash` 默认 `high` 严格 JSON 对照（EX0 vs EX2-manual，推理 Token −19.7%、P50 34.6s→28.6s）及 20 轮 `effort=low` 流式 Markdown + Boss 宏观简报对照（P50 3.59s 但人工终审检出敏捷药水早交误判、一次性药水作抓牌前提等低思考缺陷）。详见 [第三轮真实试点报告](ex/ROUND3-REAL-PILOT-2026-12-26.md)。独立留出集仍待 EX-05 真实帧包。
  - **验收**　先跑替身。3～5 题 EX0 对手工 EX2，各问快评和取舍。保留两组全文和漏项。真实服务缺授权或预算时单列未测。

### 第二批 · 双来源、盲测与权重干预

- [ ] **EX-05 双来源采集与导入**（阻塞：历史公开转录 2 接纳/2 拒收，仅 question_only；真实重推包 0，[W3](ex/03-teacher.md)，EX-01，按输入分别验 I/H）
  - **验收**　公开旧题可直接导入。host_v0114 与 live_capture_v0115 分库。区分 policy、advisor、client。验证清洗前后基线、同屏对应及分数可用性。

- [ ] **EX-06 盲预测与评分**（阻塞：离线封存评分、同尺度分层及独立误差带夹具通过，[W2](ex/02-blind-eval.md)，EX-02、03，真实标签接 EX-05）
  - **当前证据**　实际教师盲测待合规标签，真实分数样本 0。
  - **验收**　先锁预测后揭示。按首两项分差分桶，保留严格命中、容差、Regret、排序一致率和弃答分母。

- [ ] **EX-07 帧校验与批量干预**（阻塞：54 项夹具及 16 个历史合成帧真实权重复跑；缺合规新帧和校准，[W4](ex/04-probes.md)，夹具先行，真实接 EX-03、04 I、05 可重推包）
  - **验收**　先验引用、聚合和衍生字段，再测确定性 CPU 往返误差为零。T2/T3 做负对照，保留未翻转。无需 Host。

- [ ] **EX-08 条件知识、反例与风险**（进行中：条件预算、局部证据与归因边界夹具通过；真实证据不足，[W5](ex/05-evidence.md)，EX-02、03，按证据接 EX-07/12）
  - **验收**　机制先做，局部结论和异常逐级核验。每轮最多 4 条且不超过 800 输入 token，保留合并、淘汰原因。

### 第三批 · 解释改进与独立续打

- [ ] **EX-09 解释对照与低延迟实验**（阻塞：72 轮合成两问及 9 轮扩展通过流程，真实回答和延迟未测，[W6](ex/06-rsi.md)，EX-06、08，接 EX-S，计费衔接 M1-05）
  - **验收**　12 道开发题共 72 轮，另验三连问。L1 硬检查、校准裁判、人工终审。单列低预算与 xhigh 对照及实际显示时间。

- [ ] **EX-10 冻结模型的单项改进**（阻塞：单项候选产生/比较/冻结夹具通过，真实独立验证与发布未测，[W6](ex/06-rsi.md)，EX-09，衔接 M2）
  - **验收**　失败与随机对照各半，每次最多两个单项候选。固定评分和知识预算，保留拒绝原因与回滚路径。

- [ ] **EX-11 前缀重放准入**（阻塞：内存重放状态机通过；同版真实 Host 对拍未测，[W1](ex/01-public-replay.md)，EX-04 H、05 同版 Host 前缀）
  - **验收**　重放只 step 已执行动作，与逐步推理比较护栏、状态和轨迹。无法恢复历史时降级或退回慢路径。

- [ ] **EX-12 第一幕分支试点**（阻塞：内存分支流程通过；20 个真实独立起点缺失，[W1](ex/01-public-replay.md)，EX-11 真实通过、02）
  - **验收**　20 个独立起点。分别改首步与路线。记录前三战、首精英前、首领后跨幕回复前的结果及完整分母。整局辅助。

### 第四批 · 复核与交付

- [ ] **EX-13 候选知识包与消费端对拍**（阻塞：合成候选研究包完整性通过，消费端真实对拍未测，[W5](ex/05-evidence.md)，EX-08、09，分支条目另需 EX-12）
  - **验收**　验版本、动作、回退、现版延迟与质量。无对拍只保留研究包。不得改变原版默认选择。

- [ ] **EX-14 独立评测与持久性**（阻塞：冻结合成候选、空独立组拒绝发布、复测门控夹具通过，[W2](ex/02-blind-eval.md)，EX-10、13 候选包，衔接 M4-01）
  - **当前证据**　正式候选、独立题组、人工审核未就绪；不可发布。
  - **验收**　冻结唯一候选再开独立题。按组报配对区间、严重错误、样本与成本。第 2、5 轮复测，新职业另验。

### EX 第二轮 · 真实旧局与 EX-S 预检

- [x] **R2-01（W1/W3）：** decision/v2 + state/v2/v3 历史适配完成，六个真实公开屏、六个原版标签；实际构建、护栏、同尺度原始分数与可重推帧仍缺。
- [x] **R2-02（W1/W2/W5）：** 规范实体修复、去中文映射21/21、六屏四组开发候选、条件知识与逐条召回核对通过。无独立测试组。
- [x] **R2-03（W6/主代理）：** 四主组16轮请求 + A关联4轮预检，模型与端点锁定、预算门控。未发送；EX0/EX2 实际回答质量 blocked。
- [x] **R2-04（W4/W2）：** 一个合成基局真实权重三个控制及原删除锚点，30前向、恢复误差0；逐候选原始 logits、反事实范围和失败边界已保存。真实玩家状态不据此估计。
- [ ] **R2-05（主代理）：** 真实 EX-S 需验证网关价格/输入计量及明确预算、目的地授权；随后才可发出冻结请求。真实语义/人评、独立验证与发布仍 blocked。详细见 [第二轮交接](ex/ROUND2-REPORT-2026-12-26.md)。

### EX 第三轮 · 实跑修复与权重反事实

- [x] **R3-01（W1/W3）：** 历史真实六屏重导；114/114规则正文完成、2营火身份标识，旧36处坏模板→0；Q04过幕阶段。0.114合作者帧包需求单完成（未发送，未采集）。
- [x] **R3-02（W5）：** 五组策略知识重写与零答案泄漏审计，EX0=0、EX2各1条、520–636字节的最终序列化，语义效果待真实答复。
- [x] **R3-03（W6/主代理）：** 显式快照返回名，外层JSON围栏解析、单题失败隔离、16KiB历史槽、UNPRICED按实际计量硬限及无凭据拒绝；未改变主臂。用户已授权指定网关与总32请求/150000 token。
- [x] **R3-04（W4）：** T2-F/G、T3四格真实锁定CPU权重×2合成基局；重复/逆转误差0；无真实玩家帧/独立因果。
- [x] **R3-05（W2/主代理）：** 阶段一最终20请求260/260、10对差异与全仓551项及Ruff通过。
- [x] **R3-06（真实试点完成）：** 改用操作者本机授权的 DeepSeek 官方 API（`deepseek-flash`）完成全部 20 轮严格 JSON 对照（177,493 tokens，20/20 通过，EX2 推理量 −19.7%）与 20 轮 `effort=low` 流式 Boss 宏观对照（32,651 tokens，P50 3.59s）。人工终审检出低思考档药水机制/战术边界缺陷，确立“禁用纯 low 上线、改中/高思考+流式紧凑正文+侧栏手动调思考档”原则。见 [第三轮真实试点报告](ex/ROUND3-REAL-PILOT-2026-12-26.md)。

### EX 第四轮 · 合作者真实帧包接入与自然局反事实

- [x] **R4-01（W3 源端导出器）：** 实现只读 pre-step `v0.114.0` 导出器 `src/spire_rsi/explain/host_exporter.py` 与一键脚本 `scripts/export_ex_frames.py`（自动拒收封存 `test` 及主臂种子，输出直通 `capture.read_bundle()`），离线闭环回归测试通过；已更新 [合作者帧包需求单](ex/COLLAB-FRAME-REQUEST.md)。
- [ ] **R4-02（合作者导帧与 EX-05/07 自然局反事实；Track A 已推进）：** `3799bc8` 完成 v0.115.0 实盘导入器加固，并记录铁甲 A10 标准 Floor 49 通关局 118/118 可重放帧、实盘与 CPU 一致 113/118、1,176 个单因素变体与 43 条 Top-1 翻转；旧采集器缺 `Zone.PREVIEW` 的 5 屏已隔离。距 10–20 局/多局独立复现目标仍需 Run 3+。
- [ ] **R4-03（W5/W6 防错规则与中/高思考流式验证；Track B 实跑暴露质量瓶颈）：** `1cce239` 冻结 64 个预制请求体并实现条件知识、盲预测与配对流式评测；`e007c92` 报告 48 次 DeepSeek 实跑、119,442 tokens：盲测 21/24 截断、快评 17/24 完整 Markdown、R4-D 3/6 完成且三秒首段 0/6。当前暂缓侧栏接入与自动 EX-10，先修复动作单选表达与推理预算。见 [Track B 报告](ex/ROUND4-TRACKB-REPORT-2026-12-27.md)。

## 定时节奏

- 每 30 分钟：先运行 `scripts/sync_github.ps1 -Merge` 同步并审阅其他开发者提交，再检查后台运行/产物，追加一条进度记录，更新本清单状态；随后运行 `scripts/sync_github_issues.ps1 -UpdateIssues` 刷新 GitHub issue 与 `docs/GITHUB-ISSUES.md`。若当前任务已完成且有证据，自动推进下一项。DSH 定时任务：`schedule-15a742e9-740b-4872-82af-f069acb3506b`。
- 每天 23:30（Asia/Shanghai）：同步 GitHub 与 issue 状态后整理当日汇总、合作者改动、未决问题和下一步，提交并推送文档更新。DSH 定时任务：`schedule-6f2eb05b-ba47-47b6-9ac3-1bb0be6f5f94`。
- 后台任务结束后：立即补记最终结果、耗时与成本，再进入下一项。
