# P 组：现成 Agent harness 对照

## 目的

P 组用于外部效度对照：把同一款游戏通过受限接口交给现成 Agent harness（DSH、Codex、MiniMax），观察产品级 Agent loop、工具调用策略和默认模型在同一批 `meta-val` 种子上能达到什么水平。P 组不替代 A–G 主实验，也不进入 RSI 的训练、验证或测试数据。

## 实验臂

| 臂 | 产品 | 模型/设置 | 说明 |
| --- | --- | --- | --- |
| P-DSH | DSH `0.2.2-alpha.2` | `volc-gateway/deepseek-v4.1-flash`，`reasoningEffort=medium` | 当前可运行臂；使用受限 MCP 接口，固定版本、模型和工具集 |
| P-CODEX | Codex `@openai/codex@0.180.0` | `volc-gateway/deepseek-v4.1-flash`，非交互 exec 烟测通过 | 已安装并配置同模型；Spire MCP 适配器与 30 种子对局待做 |
| P-MINIMAX | MiniMax Code `@minimax-ai/code@0.9.2` | `custom_provider:volcano-gateway` provider test 通过 | 已安装并配置同模型；`mcode exec`/Agent 模式仍需 MiniMax 账号登录，对局待做 |

P-DSH 是“同一模型、产品级 harness 设置”的子臂，不标注为产品默认模型结果。Codex 与 MiniMax 已补装并完成连通性烟测，但尚未跑受限接口的 30 个配对种子；后续应按相同受限接口分别补齐结果，届时再与 DSH 同表比较。

## 受限接口

- MCP 服务只暴露 `observe` 与 `step` 两个工具；`step` 只接受当前合法动作索引 `action_index`。
- 模型只看到公开观测与合法动作标签；不提供种子、切分标签、SpireNet 动作概率、SpireNet value、文件路径或本地环境。
- DSH 配置关闭 shell、文件、网络、子代理、计划、技能、用户提问等通用工具，只保留 `mcp-spire`。
- MCP 服务延迟到首次工具调用才启动 SpireHost，避免 DSH 启动探测时重复开局。
- 每次运行写出 `summary.json`、`decisions.jsonl`、`tool_calls.jsonl`；DSH 运行器另写 `dsh-events.jsonl`、`dsh-stderr.log`、`process.json`。

## 烟测

在 M1-03 批次结束后，先跑一局 IRONCLAD / Standard / A10：

```powershell
& .\scripts\run_p_group_dsh.ps1 `
  -Seed 2000 -Character IRONCLAD -Ascension 10 `
  -OutputDir artifacts\p-group\m1-06\seed-2000
```

烟测验收：

1. `summary.json` 的 `result_name` 为 `WIN` 或 `LOSS`，且 `completed=true`。
2. `tool_calls.jsonl` 只出现 `observe`/`step`；`dsh-events.jsonl` 中 DSH 工具名只出现 `mcp__spire__observe`/`mcp__spire__step`。
3. 没有禁用工具或隐藏字段访问；`unauthorized_tool_calls` 为空。
4. `furthest_floor`/`final_floor` 与 `decisions.jsonl` 一致。
5. DSH 进程退出码 0，`final.reason.kind=completed`。

### 烟测结果（2026-12-27 06:56 +08:00）

单局通过全部 5 项验收：seed 2000 / IRONCLAD / A10，DSH `0.2.2-alpha.2`，`LOSS`（最高楼层 43）、470 decisions、471 tool calls（1 `observe` + 470 `step`）、0 tool errors、0 invalid actions；MCP 与 DSH 事件工具名均只在白名单内，参数仅 `action_index`，`unauthorized_tool_calls` 为空；楼层与 `decisions.jsonl` 一致，DSH 退出码 0 且终于 `final.reason.kind=completed`。DSH 报告 total token 17,532,039（其中 input 664,661、output 149,298；`totalTokens` 含缓存读取），MCP 墙钟 1,525.129 秒、DSH 进程墙钟 1,528.527 秒。原始产物在 `artifacts/p-group/m1-06/seed-2000/`，未提交版本库。

## 30 种子对照

```powershell
$env:PYTHONPATH = 'src'
python .\scripts\run_p_group_batch.py `
  --seed-start 2000 --seed-end 2029 --workers 4 `
  --output-root artifacts\p-group\m1-07
```

批量入口会跳过已完成的终端局，失败局按 `--retries` 重试；未完成或失败目录会归档到 `_failed/`，不覆盖历史尝试。

汇总：

```powershell
python .\scripts\summarize_p_group.py `
  --input-dir artifacts\p-group\m1-07 `
  --seed-range 2000-2029 `
  --baseline-dir artifacts\llm-eval\m1-03-meta-val-json `
  --output artifacts\p-group\m1-07-summary.json
```

### 30 种子结果（2026-12-27 08:25 +08:00，已完成）

DSH 30/30 终局、30 `LOSS`、0 run error；最高楼层均值 18.70、最大 40；胜率 0.0，Wilson 95% CI [0.0, 0.1135]；6,063 decisions，MCP 非法动作 0、未授权工具调用 0。相对 B/C 的探索性楼层均值差为 +6.03/+6.30，完整统计、异常与限制见 [M1-07 报告](M1-07-P-GROUP-REPORT.md)。终态聚合在 `artifacts/p-group/m1-07-summary.json`（不提交产物）。

seed 2000 在批次中发生一次 MCP 连接断开（3 个 DSH `tool_result` 错误），DSH 重连后从头重开并最终以 125 decisions、floor 11 终局；DSH 事件工具/token 计入重连前消耗，最终 `summary.json` 只计最终局。该局因此不是无异常的干净 rollout，但最终终局合法性检查通过。

## 指标

- 胜率与 Wilson 95% 置信区间；按种子列出 `furthest_floor`，报告均值、最大值和逐种子值。
- 非法动作数与非法动作率；MCP 工具调用/错误；DSH 事件工具调用/错误；未授权工具调用。
- DSH `step_end.usage` 的输入、输出、总 token；缺少分项时保留总量，不把 reasoning token 重复计入。
- 进程墙钟（DSH 进程整体）与 MCP 墙钟（游戏会话）；两者分开报告。
- DSH 版本、产品标签、模型和推理档位。
- 与 M1-03 基线按相同种子配对，报告双方胜负组合和楼层差。

## 成本口径

当前没有提供逐 token 单价，汇总文件写 `estimated_cost: null`，并保留 token 用量与 `cost_note`。提供价格后再补金额；P 组费用不混入 RSI 主实验成本表。

## 限制

- DSH `--json` 事件流没有逐事件时间戳，进程墙钟由外层运行器测量。
- DSH 的 token 用量不区分 reasoning token，因此只能报告总量与输入/输出分项。
- Codex/MiniMax 已安装并做同模型连通性检查，但尚无 P 组 adapter/runner 与真实对局结果；在补齐前不把二者计入可用产品比较。
- P-DSH 不是确定性策略：M1-06 烟测与 M1-07 批次同为 seed 2000 / IRONCLAD / A10 / DSH `0.2.2-alpha.2` / `medium`，却分别得到 43 层（470 decisions）与 11 层（125 decisions）。单种子不能视作确定性配对估计；P 组按多次 rollout 或分布报告时不得省略这一随机性。
- P 组结果是产品级系统对照，不用于推断纯模型能力；同一模型的纯净提示基线仍是 B 组。
