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

## 5. 实测代入（2026-12-26，M1-03 冻结基线）

数据源：`artifacts/llm-eval/m1-03-meta-val-json/aggregate.json`，30 局全部无错误完成。

- 单局平均：`P_e=62,248.97` prompt token，`C_e=179,982.30` completion token，`W_e=1,406.47` 秒；合计 242,231.27 token/局。
- reasoning token 为 5,343,152，已包含在 completion token 中，不再重复相加。
- 正式估算命令：

```powershell
$env:PYTHONPATH='src'
python scripts/estimate_rsi_cost.py `
  --aggregate artifacts/llm-eval/m1-03-meta-val-json/aggregate.json `
  --output artifacts/cost/m1-05-rsi-cost.json
```

- 按默认 `10 轮 × 4 候选/轮 × 每候选 30 局验证 + 30 局最终测试`：
  - 每轮验证 120 局，约 29,067,752 token；串行对局时间 168,776.3 秒（46.9 小时），4 并行理想时间 42,194.1 秒（11.7 小时）。
  - 总计 1,230 局，约 297,944,458 token；串行约 1,729,956.6 秒（20.0 天），4 并行理想约 432,489.2 秒（5.0 天）。
- proposal 与 reflection 的 token 尚未实测，估算器在 `unmeasured_components` 中保留这两个缺口；输入/输出单价未提供，金额为 `null`，不伪造货币成本。
- 该估算只覆盖 LLM 调用和对局墙钟，不含 PPO 教师/评论家训练、SpireHost 启动、失败重跑和调度开销；失败重跑用 `--episode-overhead-factor` 另算。
- M1-04 完成后可用 `--notes artifacts/llm-eval/m1-04-bounded-notes/notes.json` 把实测反思 token 代入，替换当前的 reflection 缺口。

## 6. 设计期读法

- 若预算只允许较小搜索，先缩减候选数和轮数，而不是偷偷减少每候选验证种子；例如 `5 轮 × 2 候选` 的验证对局数为 300，加最终测试共 330 局，约为默认 token 量的 26.8%，但候选覆盖和统计稳定性也同步下降。
- 候选数必须包含未通过门控或直接失败的候选；只按“进入验证的候选”计费会低估 RSI 搜索税。
- 报告时同时给出“每个候选跑满 30 局”的最坏情况和 early stopping 后的实际值；两者不能混写。
