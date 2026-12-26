# RSI 成本估算（M1-05）

目的：在开跑 RSI 外层循环前，用已经测得的对局成本推出“每轮候选生成 + 验证 + 反思”的 token、金额和墙钟时间，避免只报一个不可复核的总数。

## 1. 计量口径

设一轮外层循环生成 `K` 个候选 harness（**包含被拒绝和失败的候选**）。每个候选：

- 生成阶段：`C_prop` 次模型调用，每次平均 `P_prop` 个 prompt token、`C_prop_out` 个 completion token；
- 训练/适应阶段（可选）：`E_train` 局对局；
- 反思阶段：`C_ref` 次反思/压缩调用，每次平均 `P_ref`、`C_ref_out`；
- 验证阶段：`E_val` 局 `meta-val` 对局。

一局对局的实测平均成本来自 M1-03 的 `aggregate.json`：

- `P_e = aggregate.prompt_tokens / aggregate.n_completed`
- `C_e = aggregate.completion_tokens / aggregate.n_completed`
- `W_e = aggregate.mean_episode_wall_seconds`
- `f`：对局开销系数，默认 `1.0`；用于把错误局、被重跑局和额外重试计入成本。若 `n_attempted > n_completed`，估算脚本会提示；可先用 `f = n_attempted / n_completed`，最好用实际失败局的 token 单独核算。

单轮 token 数：

```text
T_round = K * [
    C_prop * (P_prop + C_prop_out)
  + (E_train + E_val) * f * (P_e + C_e)
  + C_ref * (P_ref + C_ref_out)
]
```

若最后做一次封存的 `test` 评测，设 `E_test` 局：

```text
T_total = R * T_round + E_test * f * (P_e + C_e)
```

金额（当调用方提供每百万 token 的输入/输出单价时）：

```text
cost = prompt_tokens * input_price / 1_000_000
     + completion_tokens * output_price / 1_000_000
```

`completion_tokens` 已包含 reasoning token，不能把 `reasoning_tokens` 再加一次。缓存命中价、批处理折扣和网络/工具费用不在公式内，结算时以账单为准。

## 2. 脚本

`src/spire_rsi/cost_estimate.py` 实现纯计算，`scripts/estimate_rsi_cost.py` 读取实测聚合文件：

```powershell
$env:PYTHONPATH='src'
python scripts/estimate_rsi_cost.py `
  --aggregate artifacts/llm-eval/m1-03-meta-val-json/aggregate.json `
  --rounds 10 `
  --candidates-per-round 4 `
  --proposal-calls-per-candidate 1 `
  --proposal-prompt-tokens 4000 `
  --proposal-completion-tokens 1000 `
  --validation-episodes-per-candidate 30 `
  --reflection-calls-per-candidate 1 `
  --final-test-episodes 30 `
  --workers 4
```

默认假设：

- `rounds=10`、`candidates-per-round=4`（其中包含拒绝/失败候选）；
- 每个候选验证 30 个 `meta-val` 种子；
- 每个候选 1 次反思调用；
- 最后做 30 局 `test` 评测；
- `train-episodes-per-candidate=0`（RSI harness 编辑通常不重新训练策略；若候选需要适应集，再显式设置）。

没有提供 proposal/reflection 的 token 数时，输出会在 `unmeasured_components` 中标出，金额字段为 `null`，不会悄悄假设为 0 成本。`--notes` 可读取 M1-04 的 `notes.json`，用历史反思调用自动估计每次反思的 prompt/completion token。

## 3. 成本控制与报告规范

- 每个候选都计入成本，即使没有通过门控；这是 RSI 的“搜索税”。
- 对局内部的 JSON 修复调用已计入该局 `usage.requests`/tokens；不要额外加一次。
- 若采用 early stopping，报告“最坏情况（每个候选都跑满 `E_val`）”与“实测/预期”两列，不能只报提前停止后的低成本。
- 失败重跑、反思失败重试和笔记压缩调用都按实际 usage 计入；已有脚本把反思历史保存在 `notes.json`，评测汇总在 `aggregate.json` 的 `notes` 与 `training_cost` 中。
- 最终结果分别报告：每轮 token/金额、总 token/金额、串行对局时间、按 `workers` 的理想并行时间；墙钟时间不是并发调度保证。
- 单价由调用方按当时火山网关账单填入，仓库不内置假设价格。金额字段只有在输入/输出单价都给出时才计算。

## 4. 验收检查

```powershell
python -m ruff check --no-cache src/spire_rsi/cost_estimate.py scripts/estimate_rsi_cost.py tests/test_cost_estimate.py
python -m pytest --disable-warnings tests/test_cost_estimate.py
```

测试覆盖：候选数/轮数/最终测试的 token 汇总、输入输出单价、错误开销系数、未测组件提示、单边单价拒绝。
