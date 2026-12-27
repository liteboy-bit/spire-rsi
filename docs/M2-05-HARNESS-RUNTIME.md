# M2-05 公开 Harness 运行时

日期：2026-12-28（Asia/Shanghai）  
适配记录：ADAPT-006、ADAPT-007、ADAPT-009、ADAPT-010、ADAPT-011、ADAPT-012、ADAPT-013、ADAPT-014、ADAPT-015
状态：runner 接入、E-seed/v5/v6/v7/v8/v9/v10 完整门控完成；v10 第三次门控拒绝后已按 ADAPT-015 完成停滞评审，先启动 D 臂 30 种子对照；D 臂与持久性复测待完成。

## 目标

把冻结 LLM 的 harness artifact 变成可执行、可审计的公开运行时，并保留两条实验臂：

| 臂 | 允许的 artifact 区段 | 运行时作用 |
| --- | --- | --- |
| D | `prompt`、`skills`、`memory`、`retrieval` | 追加系统指令；按决策类型提供公开技能/记忆指引 |
| E | D 全部区段，加 `tool_policy`、`control_flow`、`serializer`、`inference` | 追加公开状态确定性工具；控制流当前为单步决策，可启用语义强制动作旁路；按决策类型分配推理预算 |

D 中出现 E 专属区段会被拒绝；未知区段、未知键、禁用泄漏键、超过预算、版本不一致都会在编译或加载时失败，不静默截断。

## 实现

- `src/spire_rsi/harness/runtime.py`：`HarnessRuntime`、`compile_harness`、`load_harness_artifact`、`resolve_observation_mode`。
- `src/spire_rsi/llm/spire_episode.py`：`run_llm_episode` 接受 `harness_artifact`/`harness_arm`；artifact 与 bounded notes 互斥；策略摘要记录 `llm_harness_d` 或 `llm_harness_e`、观测模式、artifact 版本与元数据。
- `scripts/eval_llm_val.py`：新增 `--harness-artifact` 与 `--harness-arm`；输出目录为 `artifacts/llm-eval/m2-05-{arm}-{version}-{split}`；恢复时校验观测模式与 artifact 版本。
- `configs/harness/d-seed.json`（`h-7bb56b27490b7ffb`）与 `configs/harness/e-seed.json`（`h-65181666de6f282b`）：D 种子只有空的 prompt/skills/memory 和 `retrieval.mode=all`；E 种子另含两个工具、`single_decision` 和默认序列化器。
- `configs/harness/e-reflex-v1.json` 至 `e-reflex-v5.json`（ADAPT-007）：延迟候选，v5（`h-5d08fb2d4be173f8`）使用 default none/512/45、COMBAT low/2048，并启用语义强制动作旁路。
- `configs/harness/e-rule-v6.json`（ADAPT-009，`h-accb89b91f9fb793`）：v5 预算加 `lethal-block`、`free-attack` 两条公开规则；30 种子门控已拒绝。
- `configs/harness/e-rule-v7.json`（ADAPT-011，`h-d20eab620a0c92da`，parent 为 E-seed）：保留 v6 规则树，按决策类别重排预算：COMBAT/CARD_SELECT/EVENT medium/4096/120，CARD_REWARD/SHOP low/2048/60，REST/TREASURE low/1024/45，default none/768/45；30 种子门控已拒绝。
- `configs/harness/e-rule-v8.json`（ADAPT-012，`h-18dac7a7ec9d5e32`，parent 为 E-seed）：仅保留 v6 规则树，删除 `inference` 覆盖与 `bypass_forced_actions`，用基线预算配对检验规则树本身；30 种子门控已拒绝。
- `configs/harness/e-rule-v9.json`（ADAPT-013，`h-5e34a718f1a5b34d`，parent 为 E-seed）：保留 v8 两条规则，新增公开动作标签的 `max_damage`/`max_block` 排序选择和 `end-turn-no-playables` 规则；保持基线预算，不启用强制动作旁路；首轮 5/30 后遇 HTTP 403，续跑完成 30/30、0 error，门控已按 ADAPT-014 记录并拒绝。

## 公开输入与预算

- 系统提示：原有 JSON 系统提示 + artifact prompt；prompt 预算 4,000 字符。
- user 消息：公开观测文本；E 另加工具块。guidance 预算 4,000 字符、工具输出预算 2,000 字符；skills/memory 各最多 64 条。
- `retrieval.mode=all` 提供所有指引；`kind` 只提供与当前决策类型匹配的指引，memory 始终可召回。
- `combat_budget` 只解析公开文本中的玩家 HP/护甲/能量、可出牌数量与敌人 `dmg N xH` 意图，输出来袭伤害/次数和未格挡估算；非战斗时返回 `unavailable (not a COMBAT decision)`。
- `action_inventory` 只统计已渲染合法动作的动词、数量和最大/结束回合索引。
- 工具不读取种子、split、RNG、隐藏抽牌或 SpireNet 输出；没有任何网络或外部工具调用。

## 推理预算与强制动作旁路（ADAPT-007）

- `inference.default` 与 `inference.by_kind` 可覆盖 `reasoning_effort`、`max_tokens`、`timeout_seconds`；支持的 effort 为 `none/low/medium/high/xhigh`，`max_tokens` 64–8192，`timeout_seconds` 5–180。
- `control_flow.bypass_forced_actions=true` 仅在合法动作标签只有一个，或所有标签完全相同时选择索引 0；记录为 `decision_source=harness_forced`、`finish_reason=harness_forced`、零 usage，不调用 LLM。其他状态必须交给模型。
- 每步决策日志记录 `reasoning_effort_requested`、`max_tokens_requested`、`timeout_seconds_requested` 和 `decision_source`；摘要记录 `deterministic_decisions`。
- 该设计只减少无信息量的决策开销，不声称产生了新的策略启发式。下一候选计划把规则树/选择器做成 artifact 可编辑、可回滚的确定性工具，再走同一门控与谱系流程。

## 规则树与预算树（ADAPT-009、ADAPT-011、ADAPT-013）

- v6 在 v5 预算上加入两条规则：`lethal-block`（致死来袭且有格挡动作）与 `free-attack`（未格挡伤害为 0 且有攻击动作）。完整 30 种子共 2,167 次 LLM、456 次 `harness_rule`、4 次 `harness_forced`；规则触发计数为 `lethal-block=103`、`free-attack=353`。
- v6 门控结果：0 胜、平均 `furthest_floor=9.67`、invalid rate `8.56%`；配对均值差 `-4.7333`、95% CI `[-7.0333,-2.5333]`、Holm p `0.0003`，因主指标/CI 和 `invalid_reply_rate` 护栏被拒绝（`lineage:evt-000005`）。
- 非法回复归因：169 条 `invalid_attempts>0` 的决策全部为 COMBAT，`first_finish_reason=length`；v6 的 COMBAT 使用 `low/2048`，修复重试复用同一预算，因此会在同样的截断处重复失败。
- v7 保持 v6 规则树和工具不变，只把预算按决策类别重排：COMBAT/CARD_SELECT/EVENT 用 `medium/4096/120`，SHOP/CARD_REWARD 用 `low/2048/60`，REST/TREASURE 用 `low/1024/45`，默认 `none/768/45`。30 种子结果：0 胜、平均 floor `10.33`、invalid `9.9958%`、fallback `1.4762%`；配对均值差 `-4.0667`、95% CI `[-6.4333,-1.6333]`、Holm p `0.0031`，因主指标/CI、invalid 和 fallback 护栏被拒（`lineage:evt-000007`）。提高输出预算没有消除长度截断，继续压缩预算的方向已由 ADAPT-012 停止。
- v5 的 invalid/fallback 护栏方向已由 ADAPT-010 修正；v6 报告由修复后的门控代码生成。v6 的 invalid 增量 `+0.0467` 超过 0.02，即使主指标不降至负值也会被该护栏单独拦截；v7 的 invalid 增量 `+0.0610` 与 fallback 增量 `+0.0112` 同样超限。
- v8（ADAPT-012）在 E-seed 上只加入同一规则树，推理预算恢复基线 `xhigh/8192/180`，不启用强制动作旁路，以隔离规则树贡献。30 种子完成：0 胜、平均 floor `12.3333`、invalid `4.9421%`、fallback `0.3836%`；配对均值差 `-2.0667`、95% CI `[-4.5333,0.3667]`、Holm p `0.1232`，因主指标/CI/p 值被拒（`lineage:evt-000009`），护栏全部通过。30 局 3,650 决策中规则命中 597 次（`free-attack=492`、`lethal-block=105`）。
- v9（ADAPT-013）修正 v8 的首匹配问题：`ActionSelector` 新增 `max_damage`/`max_block`，从公开动作标签解析总攻击伤害（`Deal N damage`，含数字 `N times` 倍率）与格挡值，选择最高分动作；没有正分候选时回退 LLM。新增 `end-turn-no-playables` 规则（无可出牌、无药水且存在 END_TURN）。v9 已注册（`lineage_events=10`）并完成 30 种子评测：30/30、0 error，0 胜 30 负，平均 `furthest_floor=11.6667`，invalid `4.0888%`、fallback `0.2171%`，每局 tokens `195,101.13`、每局墙钟 `1,068.53` 秒。详细门控配对均值差 `-2.7333`、95% CI `[-5.6333,0.3000]`、Holm p `0.0960`，主指标未通过、护栏全部通过；`record-gate` 写入 `lineage:evt-000011`，`selected=None`、`promoted=false`、`rounds_without_progress=2`。
- v10（ADAPT-014）修复 v9 的两类规则质量缺口：动态 `{HitCount:choose(2):twice|2 times}` 计入总攻击伤害；新增公开 `has_lethal_attack`/`can_full_block` 特征与 `lethal` selector，仅在单敌人且公开伤害覆盖 HP+格挡时强制致死攻击，`lethal-block` 仅在单张格挡足以完全防住 incoming 时触发。规则顺序为 `lethal-attack-single`、`lethal-block`、`free-attack`、`end-turn-no-playables`；候选 `configs/harness/e-rule-v10.json`（`h-3059eb30c6239d53`，parent 仍为 E-seed），已注册（`lineage_events=12`）。30 种子于 06:02 完成：30/30、0 error、0 胜 30 负，平均 `furthest_floor=13.1667`、invalid `4.8718%`、fallback `0.5330%`、每局 tokens `264,290.43`、每局墙钟 `1,442.26` 秒；3,940 个决策中规则命中 580（14.72%：`free-attack=455`、`lethal-attack-single=122`、`lethal-block=3`）。详细门控配对均值差 `-1.2333`、95% CI `[-3.6342,1.2333]`、Holm p `0.3502`，主指标/CI/p 拒绝、护栏全部通过；`record-gate` 写入 `lineage:evt-000013`，`selected=None`、`promoted=false`、`rounds_without_progress=3`、`trigger=review`。随后真实 review（ADAPT-015）记录 `choice=revise_harness`，评审后 `rounds_without_progress=0`、`pending_trigger=none`；D 臂 job `pwsh-3f28118d99ce422c` 已启动。全量 `706 passed`、Ruff 通过。

## 使用

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\with_dsh_gateway.ps1 `
  python scripts\eval_llm_val.py --config configs\dsh-volcano-gateway.yaml `
  --split meta-val --limit 30 --workers 4 `
  --harness-artifact configs\harness\e-seed.json --harness-arm E
```

当前种子不是“已晋级候选”，只是 D/E 运行时入口。实际 RSI 候选仍需由外环编辑、注册、配对评测并经过 ADAPT-004 门控与 M2-04 谱系记录。

## 验证证据

- `python -m pytest --disable-warnings tests\test_harness_runtime.py`：`11 passed`，退出码 0。
- 全量 `$env:PYTHONPATH='src'; python -m pytest --disable-warnings`：`665 passed in 4.07s`，退出码 0。
- `python -m ruff check src tests scripts\evaluate_gate.py scripts\eval_llm_val.py`：`All checks passed!`，退出码 0。
- E 种子短烟测（seed 2000，3 决策）：4 次请求、0 error、1 次回复长度截断后修复、结果 `INCOMPLETE`；3 条决策记录均含 artifact 版本与公开工具块。该运行不用于胜负、晋级或性能结论。
- ADAPT-007 延迟候选（seed 2000，30 决策，全部为短烟测）：v3 `COMBAT medium/2048` 为 34,296 tokens / 129.35 秒 / 4 次非法（修复）；v4 `COMBAT medium/4096` 为 43,252 tokens / 206.36 秒 / 3 次非法；v5 `COMBAT low/2048` 为 24,503 tokens / 76.96 秒 / 0 非法 / 0 fallback / floor 4。它们是不同短路径，不能据此判定策略优劣。

## 限制与下一步

- 当前控制流仍以单步 `single_decision`、公开状态规则树为主；v10 已完成并被门控拒绝，D 臂（`d-seed`，`h-7bb56b27490b7ffb`）正在做 30 种子 `meta-val` 对照，推理预算保持基线，未启用强制动作旁路。
- 工具是对公开文本的确定性解析，格式变化时应先补测试，不能把解析失败当成策略信号。ADAPT-007/009/011/012/013/014/015 的候选必须经完整 30 种子配对门控后才能称为晋级；v5/v6/v7/v8/v9/v10 已完成完整评测并被拒绝，不能把成本下降当成质量提升或把规则命中率当成收益证据。
- E-seed、v5、v6、v7、v8、v9、v10 已完成真实 30 种子 E 臂评测和门控；D 臂 30 种子对照刚启动，持久性复测尚未完成，M2-05 仍为进行中。
- M2-00 已写入真实 `record_round()`（v10 后曾为 `rounds_without_progress=3`、`trigger=review`；ADAPT-015 评审后清零），当前状态 `rounds_without_progress=0`、`pending_trigger=none`，incumbent 仍为 E-seed。真实晋级分支仍需后续验证。
