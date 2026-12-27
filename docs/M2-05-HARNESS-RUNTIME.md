# M2-05 公开 Harness 运行时

日期：2026-12-27（Asia/Shanghai）  
适配记录：ADAPT-006  
状态：runner 接入完成；真实 D/E RSI 候选与完整门控/复测待完成。

## 目标

把冻结 LLM 的 harness artifact 变成可执行、可审计的公开运行时，并保留两条实验臂：

| 臂 | 允许的 artifact 区段 | 运行时作用 |
| --- | --- | --- |
| D | `prompt`、`skills`、`memory`、`retrieval` | 追加系统指令；按决策类型提供公开技能/记忆指引 |
| E | D 全部区段，加 `tool_policy`、`control_flow`、`serializer` | 追加公开状态确定性工具；当前控制流为单步决策；观测模式可由序列化器声明 |

D 中出现 E 专属区段会被拒绝；未知区段、未知键、禁用泄漏键、超过预算、版本不一致都会在编译或加载时失败，不静默截断。

## 实现

- `src/spire_rsi/harness/runtime.py`：`HarnessRuntime`、`compile_harness`、`load_harness_artifact`、`resolve_observation_mode`。
- `src/spire_rsi/llm/spire_episode.py`：`run_llm_episode` 接受 `harness_artifact`/`harness_arm`；artifact 与 bounded notes 互斥；策略摘要记录 `llm_harness_d` 或 `llm_harness_e`、观测模式、artifact 版本与元数据。
- `scripts/eval_llm_val.py`：新增 `--harness-artifact` 与 `--harness-arm`；输出目录为 `artifacts/llm-eval/m2-05-{arm}-{version}-{split}`；恢复时校验观测模式与 artifact 版本。
- `configs/harness/d-seed.json`（`h-7bb56b27490b7ffb`）与 `configs/harness/e-seed.json`（`h-65181666de6f282b`）：D 种子只有空的 prompt/skills/memory 和 `retrieval.mode=all`；E 种子另含两个工具、`single_decision` 和默认序列化器。

## 公开输入与预算

- 系统提示：原有 JSON 系统提示 + artifact prompt；prompt 预算 4,000 字符。
- user 消息：公开观测文本；E 另加工具块。guidance 预算 4,000 字符、工具输出预算 2,000 字符；skills/memory 各最多 64 条。
- `retrieval.mode=all` 提供所有指引；`kind` 只提供与当前决策类型匹配的指引，memory 始终可召回。
- `combat_budget` 只解析公开文本中的玩家 HP/护甲/能量、可出牌数量与敌人 `dmg N xH` 意图，输出来袭伤害/次数和未格挡估算；非战斗时返回 `unavailable (not a COMBAT decision)`。
- `action_inventory` 只统计已渲染合法动作的动词、数量和最大/结束回合索引。
- 工具不读取种子、split、RNG、隐藏抽牌或 SpireNet 输出；没有任何网络或外部工具调用。

## 使用

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\with_dsh_gateway.ps1 `
  python scripts\eval_llm_val.py --config configs\dsh-volcano-gateway.yaml `
  --split meta-val --limit 30 --workers 4 `
  --harness-artifact configs\harness\e-seed.json --harness-arm E
```

当前种子不是“已晋级候选”，只是 D/E 运行时入口。实际 RSI 候选仍需由外环编辑、注册、配对评测并经过 ADAPT-004 门控与 M2-04 谱系记录。

## 验证证据

- `python -m pytest --disable-warnings tests\test_harness_runtime.py`：`8 passed`，退出码 0。
- 全量 `$env:PYTHONPATH='src'; python -m pytest --disable-warnings`：`661 passed in 4.70s`，退出码 0。
- `python -m ruff check src tests scripts\evaluate_gate.py scripts\eval_llm_val.py`：`All checks passed!`，退出码 0。
- E 种子短烟测（seed 2000，3 决策）：4 次请求、0 error、1 次回复长度截断后修复、结果 `INCOMPLETE`；3 条决策记录均含 artifact 版本与公开工具块。该运行不用于胜负、晋级或性能结论。

## 限制与下一步

- 当前只支持单步 `single_decision` 控制流；多步规划和工具动作控制留待后续候选。
- 工具是对公开文本的确定性解析，格式变化时应先补测试，不能把解析失败当成策略信号。
- 尚无真实 D/E RSI 候选的完整 30 个 `meta-val` 种子结果、门控选择与持久性复测；M2-05 仍为进行中。
- M2-00 仍需真实外环在每个 round 调用 `AdaptationJournal.record_round()`，评审调用 `record_review()`。
