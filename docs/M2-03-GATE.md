# M2-03 候选评测与统计门控

## 契约

本步只实现冻结 LLM 候选的统计晋级规则，不调用模型，不生成新的行为改动。规则以
[ADAPT-004](ADAPTATION-LOG.md) 为准：

- 固定 `meta-val` 全部 30 个种子 2000–2029，不允许缺种子、多种子或替换种子；`test` 不进入门控。
- 诊断主指标为 `furthest_floor`；晋级要求配对均值差为正、配对 bootstrap 95% CI 下界为正、
  双侧配对 sign-flip 置换检验 p 值经全部完整候选的 Holm–Bonferroni 校正后 `<= 0.05`。
- Guardrail：胜局数不下降；invalid reply rate 上升不超过 0.02；fallback rate 上升不超过 0.01；
  tokens/game 与 wall-seconds/game 上升不超过 25%。
- 多个候选可晋级时取配对均值差最大者，平局取候选 id 字典序最小者。
- 当前仍使用全零胜率下的预注册临时诊断主指标；切回胜率主指标需另行预注册。

## 实现

- `src/spire_rsi/gate.py`：`GatePolicy`、`GateRun`、`evaluate_gate`。
  `GateRun.from_aggregate` 校验 `spire-eval-aggregate-v1`、零 error、完整 episode、
  每局 floor、非负计数与分母。门控同时暴露每个候选的原因与 guardrail 明细。
- `scripts/evaluate_gate.py`：从 baseline 与一个或多个 candidate 的 `aggregate.json`
  生成报告，`--candidate ID=PATH` 可重复传入并作为同一 Holm 家族评测。
- 随机种子固定为 bootstrap `20261227`、sign-flip `20261228`，各 10,000 次；
  同一输入和策略产生相同输出。

## 验证

- `tests/test_gate.py` 11 项覆盖：正向晋级、零差拒绝、token/胜率 guardrail、
  Holm 校正、平局 id、缺/多/错误种子、baseline 划分校验、确定性、aggregate 校验。
- `python -m pytest --disable-warnings tests\test_gate.py` → `11 passed in 0.42s`，退出码 0。
- `python -m pytest --disable-warnings` → `640 passed in 3.98s`，退出码 0。
- `python -m ruff check src tests scripts\evaluate_gate.py` → `All checks passed!`，退出码 0。
- 用真实 M1 aggregate 复核 B2 相对 B：
  `selected=None complete=1/1`，退出码 0。配对均值差 `+0.0667`，95% CI
  `[-1.9667, 2.1667]`，Holm p `0.975`；tokens/game 相对上升 `26.03%`，超过 25% guardrail。
  结论为 `not_eligible`，与原 M1 结论一致。报告保存在忽略目录
  `artifacts/m2-03/b2-vs-b.json`，不提交。

## 边界与限制

- 门控只消费已完成的 aggregate；实际候选生成、artifact 接入 runner 和完整 RSI 外环
  调用仍由 M2-00/M2-05 完成。
- B/B2 复核是历史 aggregate 的规则反检，不是新的 M2 候选晋级，也没有新增模型运行。
- 多个候选的统计家族是同一命令行/同一次调用内的完整候选；调用方需在比较前冻结家族。

## 后续修正

- 2026-12-27 真实 v5 门控暴露：invalid/fallback 两项护栏曾沿用 `delta >= -margin` 的错误方向，导致上升超过阈值仍通过；主指标拒绝不受影响。已按 [ADAPT-010](ADAPTATION-LOG.md) 改为 `delta <= margin`，并新增两项超限拒绝测试。当前目标测试为 13 项、全量为 694 passed，Ruff 通过；v5 复算仍为 `selected=None`，并正确列出 `guardrail_failed:invalid_reply_rate` 与 `guardrail_failed:fallback_rate`。
