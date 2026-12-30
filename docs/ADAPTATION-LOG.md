# 适配与调整台账

最后更新：2026-12-29 13:20 +08:00

本台账记录**会改变决策行为、评分、候选去向、观测、评测口径或后续实验设计**的调整。进度和运行日志仍记录在 [PROGRESS.md](PROGRESS.md)，这里记录“为什么改、改了什么、怎么验证、结果如何”。

## 记录规则

1. 每个调整使用 `ADAPT-NNN` 编号；先登记，再实施，完成后回填验证结果和结论。
2. 每条至少包含：触发证据、影响层、旧行为、改动、预期作用、控制变量、配对验收、实际结果、保留/回退决定。
3. 必须登记：系统提示、技能、记忆、观测/序列化、动作接口、工具与控制流、模型或采样参数、统计门控、训练/验证种子、预算和评测协议的变化。会改变得分的缺陷修复也算调整。
4. 纯文档、重构且不改变行为时只记入 `PROGRESS.md`，不占 `ADAPT` 编号。
5. 正在运行的基线不中途改代码或产物。修改默认行为必须等该基线结束；新实验臂用独立名称和独立输出目录。
6. 主实验、P 组、PPO 教师组不得相互合并数据。任何隐藏信息或 test 种子进入适配流程都必须立即登记并停止该候选。
7. 没有配对验证和证据的改动只能称为“候选”，不能写成“已生效”。结果不佳的改动保留记录并注明回退原因。

## 停滞评审规则

“进展”指 M2-03 统计门控把一个候选晋级到 incumbent：预注册主指标改善，且护栏指标没有回退。一个 round 没有任何候选晋级，就算一轮没有进展；未经门控的“看起来更好”不算。

- 连续 **3 轮**无进展：触发 `REVIEW`，暂停下一轮候选生成，必须完成一次适配评审并写入台账。
- 连续 **5 轮**无进展：触发 `MANDATORY_REVIEW`，不得选择“原样继续”；必须修改 harness/观测、修改评测方法、升级到新模型或 PPO 教师实验臂，或停止该流程。
- 若初始胜率为 0、胜率置信区间不能区分策略，可在该阶段开始前把平均 `furthest_floor` 登记为**临时诊断主指标**。临时主指标和切换理由必须先写入本台账，禁止事后挑指标。
- 泄漏、test 访问、评估协议退化等严重问题不等阈值，立即评审。`MANDATORY_REVIEW` 只能选择修改或停止；所有选择必须附证据和后续验证方案。

外环状态机实现见 [adaptation module](../src/spire_rsi/adaptation.py)、持久化审计层见 [adaptation_journal module](../src/spire_rsi/adaptation_journal.py)，测试见 [tests/test_adaptation.py](../tests/test_adaptation.py) 与 [tests/test_adaptation_journal.py](../tests/test_adaptation_journal.py)；默认阈值为 3/5。接入 M2 时须在真实外环的每个 round 调用 `AdaptationJournal.record_round()`，评审调用 `record_review()`。

## 索引

| 编号 | 状态 | 影响层 | 摘要 |
| --- | --- | --- | --- |
| [ADAPT-001](#adapt-001-b2-补全公开观测) | 已完成；负结果，不晋级 | 观测/序列化 | B2 补全牌组和牌堆内容，隔离测试 |
| [ADAPT-002](#adapt-002-停滞反馈与适配修改机制) | 已实施策略模块与持久化，待实际外环调用 | 外环控制流程 | 3 轮评审、5 轮强制修改 |
| [ADAPT-003](#adapt-003-决策日志公开状态证据) | 已实现并实跑验证 | 诊断日志（非模型输入） | 保存每步公开观测与合法动作 |
| [ADAPT-004](#adapt-004-m2-03-配对门控与临时诊断主指标) | 已实施并通过验证 | 统计门控 | 30 个 meta-val 配对、bootstrap CI、符号翻转检验与 Holm 校正 |
| [ADAPT-005](#adapt-005-m2-04-谱系归档与持久性复测口径) | 已实施并通过验证 | 归档/复测口径 | 候选快照与理由、门控证据、晋级约束、至少一次后续晋级后复测 |
| [ADAPT-006](#adapt-006-m2-05-公开-harness-运行时与-de-种子) | 已实施；待真实候选验证 | 模型输入 / 工具与控制流 | artifact 编译为 D/E 两臂；E 追加公开盘面工具；runner 消费与日志 |
| [ADAPT-007](#adapt-007-逐决策推理预算与强制动作旁路) | 候选已验证；待完整门控 | 推理预算 / 控制流 | 按决策类型分配推理与输出预算；语义强制动作零 LLM 旁路；v5 30 决策烟测 77 秒 |
| [ADAPT-008](#adapt-008-真实外环入口与耐久反馈接线) | 已实施并通过合成烟测；待真实门控轮 | 外环编排 / 归档 / 反馈 | 门控报告统一写入谱系与停滞日志；CLI 提供 init/record-gate/review/status |
| [ADAPT-009](#adapt-009-公开状态规则树与确定性动作选择器) | 已实施并通过单元与全量测试；v6 门控拒绝 | E 臂控制流 / 确定性工具 | artifact 可编辑的规则树在公开观测和合法动作上零 LLM 选择；未匹配回退模型 |
| [ADAPT-010](#adapt-010-门控护栏方向修正) | 已修复；真实 v5 报告复算验证 | 统计门控 | invalid/fallback 护栏改为只拒绝超出阈值的上升；v5 复算仍不晋级 |
| [ADAPT-011](#adapt-011-按决策类别的推理预算树) | 已完成 30 种子；门控拒绝 | E 臂推理预算 | 按公开决策类别分配推理/输出预算，纠正 v6 的 COMBAT 长度截断并恢复关键非战斗决策质量 |
| [ADAPT-012](#adapt-012-三轮停滞评审停止预算压缩并隔离验证公开规则树) | REVIEW 已完成；v8 门控拒绝 | 外环适配策略 / E 臂控制流 | 三轮无进展后改向：回到基线推理预算，仅以规则树对比 E-seed，隔离评估确定性工具 |
| [ADAPT-013](#adapt-013-v8-门控拒绝改进规则动作质量而非继续调预算) | 已完成；v9 门控拒绝 | E 臂规则动作质量 | 规则选择改为最高伤害/最高格挡，新增无牌可出结束回合规则 |
| [ADAPT-014](#adapt-014-v9-门控拒绝修正动态多段伤害解析与过度格挡) | 已完成；v10 门控拒绝 | E 臂公开特征与规则选择 | 动态 HitCount 计入伤害，致死攻击规则与单张足额格挡限制 |
| [ADAPT-015](#adapt-015-v10-第三次门控拒绝停止窄规则迭代先完成-de-控制对照) | 评审完成；D 臂评测中 | 外环策略 / 实验顺序 | 停止继续堆叠局部致死规则，先完成 D/E 控制对照，再转向更广的公开规划工具 |
| [ADAPT-020](#adapt-020-学习价值头接入确定性重放浅层搜索) | 已实现并验证；负结果，默认关闭 | 低层战斗决策 | 价值头 + 前缀重放候选搜索；5 种子 holdout 无收益，未启用 |
| [ADAPT-021](#adapt-021-扩大价值头容量仍未改善搜索) | 已训练并筛选；负结果，默认关闭 | 价值模型容量 | h256/128 价值头 val_corr .5838，但搜索 holdout 仍 12.4，无收益 |

## ADAPT-001 B2 补全公开观测

- 日期：2026-12-26
- 触发证据：M1-03 零样本 30/30 `LOSS`，平均最高楼层 12.67；M1-04 已完成的前 5 个训练种子也全部 `LOSS`。当前逐决策无历史且只渲染手牌；[spire_obs.py](../src/spire_rsi/llm/spire_obs.py) 只给抽牌堆/弃牌堆数量，不显示牌组或牌堆内容。选牌奖励、商店、删牌和升级时无法依据已有牌组判断配合。
- 影响层：公共状态渲染器（serializer）。
- 旧行为：`B` 每一步只看到当前手牌和牌堆计数；没有逐局记忆（统计上的无状态）。

- 预期作用：补全当前牌组的卡名、升级和费用，以及抽牌堆、弃牌堆、消耗牌堆中**可见卡牌的多重集合**；卡牌按稳定键排序，不表达抽牌顺序。只使用游戏界面公开信息，不给隐藏牌序、RNG、未来节点、SpireNet 概率或 value。
- 控制变量：B2 与 B 使用同一冻结模型、服务版本、temperature、`reasoning_effort`、动作协议、步数上限和 30 个 `meta-val` 配对种子；B2 **不加入** notes、派生伤害摘要或额外技能。先隔离“补全公开内容”一个变量。
- 验收：B2 任务完成并保存逐局摘要、聚合、楼层、协议错误和 token/延迟；报告与 B 的逐种子配对差值和失败切片。若有效，再决定是否把该渲染器作为后续 C2/M2 臂的版本基线；若效果不足，保留为失败实验，不混入 B。
- 当前状态：**已完成，结论为负结果、不晋级**。B2 30/30 completed、0 error、30 `LOSS`；诊断楼层均值 12.73 对 B 12.67，配对均值差仅 +0.07（10 升/11 降/9 平，中位数 0；事后 bootstrap 95% 区间 [-1.97, +2.13]，跨 0），胜率均为 0。总 token 增加 26.03%（7,266,938 → 9,158,811），invalid 149 → 200（4.06% → 5.39%），repairs 134 → 185，fallbacks 保持 15；高基线楼层段（B ≥18，4 局）配对均值 -6.25。B2 不并入 B/C、不成为默认渲染器；完整数据与探索性失败切片见 [M1-08 B2 报告](M1-08-B2-REPORT.md)。B/C 默认渲染和既有产物保持不变。战斗内主机把牌组拆到公开区域后，`DECK` 以手牌/抽牌/弃牌/消耗/出牌区的多重集合重建，仅表达当前内容，不表达顺序；非战斗直接使用 `Zone.DECK`。后续如要复现或扩展该负结果，须另立 `ADAPT-NNN`。

## ADAPT-002 停滞反馈与适配修改机制

- 日期：2026-12-26
- 触发证据：此前数轮总结/反思未出现可验证晋级；用户要求框架必须具备反馈修改机制，并在多轮无进展时考虑调整适配。
- 影响层：RSI 外环控制流程。
- 实际改动：
  - 新增 `StagnationPolicy`/`StagnationTracker` 与反馈触发、评审选择枚举；3 轮无进展触发 `REVIEW`，5 轮触发 `MANDATORY_REVIEW`。
  - 待评审时阻止继续生成 round；`CONTINUE` 保留无进展计数，真正修改才清零；强制评审禁止原样继续；`STOP` 关闭循环。
  - 新增 `AdaptationJournal`：round 与 review 逐事件写入 JSONL 台账，运行 JSON 以原子替换写入；启动时重放恢复，若一个视图是另一个的完整前缀则自动修复，若内容分叉则拒绝静默选择；策略或 run_id 不一致直接报错。
  - 研究与任务文档记录规则、阈值、记录字段和 B2 候选；本次不改当前模型、采样参数、观测、动作或任何运行中的 M1-04 产物。
- 验证：`$env:PYTHONPATH='src'; python -m pytest --disable-warnings tests/test_adaptation.py tests/test_adaptation_journal.py` → `12 passed`，退出码 0；全量 `python -m pytest --disable-warnings` → `608 passed`，退出码 0；目标 Ruff 通过。
- 结果/决定：保留；这是研究流程控制，不是已验证的游戏策略改进。持久化层已完成，但真实 RSI 外环尚无调用点，因此 M2-00 尚未勾完成；接入前不改变现有基线得分。

## ADAPT-003 决策日志公开状态证据

- 日期：2026-12-27
- 触发证据：M2-01 对 M1-04 的 10 局 `meta-train` 轨迹做了 1,127 个决策的挖掘，协议修复和楼层停滞信号可观测，但 10/10 局没有记录当时渲染给模型的公开状态或合法动作集合，因此伤害计算、目标选择、能量/格挡分配、路线与构筑等语义失败只能列为待验证假设。
- 影响层：诊断日志 schema；模型可见 prompt、动作协议和策略行为保持不变。
- 旧行为：`spire-decision-log-v1` 只保存动作标签、模型回复、修复/用量元数据和楼层字段。
- 改动：`spire-decision-log-v2` 在每个决策行新增必填字段 `public_observation`（该步实际渲染给模型的公开 user 消息）与 `legal_actions`（该步合法动作标签列表）；写入前校验非空字符串和非空字符串列表。`failure_mining` 把 `public_observation` 计为状态证据。旧 v1 产物只读保留。
- 预期作用：后续 `meta-train` 失败诊断能对照当时公开盘面、合法选项和实际动作，把可观测信号与语义假设分开；该证据仅用于离线分析，不回灌模型。
- 控制变量：同一模型、采样参数、动作 JSON schema、公开渲染器、种子和决策上限；不新增 notes、工具或隐藏信息。新增字段位于日志，不进入 messages。新诊断轨迹写入独立输出目录。
- 验收：协议与挖掘测试通过；用新日志实际运行一条 `meta-train` 轨迹，逐决策字段存在且可被挖掘器计为状态证据；既有 v1 报告的 `state_evidence=0` 不变。
- 实际结果：目标测试 `21 passed`，目标 Ruff 通过。独立 `meta-train` seed 1000（B/default、无 notes）实跑完成：74 个决策全部为 `spire-decision-log-v2`，公开观测缺失 0、空合法动作 0、动作标签不在合法集合 0；累计公开观测 79,774 字符。M2-01 重跑得到 `episodes=1 losses=1 mean_floor=9.00 invalid_replies=2 state_evidence=1`。实跑结果、可证实选择证据与反事实限制见 [M2-01 报告](M2-01-FAILURE-MINING.md)。
- 决定：保留；该扩展只验证诊断证据链路，不改变策略得分。单局用于协议验收，不作总体失败率或因果结论。

## ADAPT-004 M2-03 配对门控与临时诊断主指标

- 日期：2026-12-27
- 触发证据：B/C/B2 在 30 个 `meta-val` 种子上胜率均为 0，Wilson 95% CI 不能区分策略；M2-01 已得到可复核的公开状态决策证据，但尚无候选晋级门控。按 ADAPT-002 的停滞规则，胜率不可分辨时必须先登记临时诊断主指标。
- 影响层：候选筛选与晋级统计；模型可见内容、动作协议、观测渲染器、采样参数和既有运行产物不变。
- 旧行为：B2 的配对楼层差分与 bootstrap 区间只作为探索性报告；M2 尚无“候选通过才成为 incumbent”的统一判定。
- 改动（先登记后实现）：
  - 每个候选必须在全部 30 个 `meta-val` 种子（2000–2029）上与同一 incumbent 逐种子配对，无错误局、无缺失局、无重复种子；`test` 永不进入。
  - 临时诊断主指标固定为 `furthest_floor`；候选——基线配对均值差必须严格大于 0，配对 percentile bootstrap 95% CI 下界必须大于 0（10,000 次重采样），并做配对符号翻转随机化检验（10,000 次、固定种子；双侧）。所有完整候选组成一个 Holm–Bonferroni 家族，校正后 p 值必须不大于 0.05。胜率恢复可区分或进入最终报告前，须另行预注册后再切换主指标，不能事后挑指标。
  - 护栏：胜率下降不超过 0（即不允许更少胜场）；`invalid_reply_rate` 上升不超过 0.02 绝对值；`fallback_rate` 上升不超过 0.01 绝对值；每局 `total_tokens` 与每局墙钟上升均不超过 25%。任一护栏越界则候选不晋级。
  - 一个 round 若多个候选通过，取配对均值差最大者；完全相同时按候选 id 字典序，保证可复现。未通过或数据不完整仍保留在结果中并计入尝试次数。
- 预期作用：对噪声较大的游戏结果设置可复现的晋级门槛，降低“小样本看起来更好”的错误接受，并用多重比较控制约束一轮多候选搜索。
- 控制变量：同一模型/服务版本、temperature、reasoning effort、动作协议、观测渲染器、步数上限、角色和难度；候选与 incumbent 使用完全相同的种子和评测协议。该门控只改变候选去向，不改变模型行为。
- 验收：新增门控单元测试覆盖完整配对、正/负结果、护栏拒绝、多候选 Holm 校正、缺失配对/非 meta-val 种子拒绝和可复现的确定性；不启动新的模型批次，不用既有 B/C/B2 数据伪造 M2 候选。
- 实际结果：目标门控测试 `11 passed`，全量 `640 passed in 3.98s`，Ruff 通过。`GateRun.from_aggregate` 校验零错误、完整 episode 与 floor 行；`evaluate_gate` 强制官方 30 个 `meta-val` 种子，拒绝缺失/额外/重复种子并输出逐候选原因与 guardrail 明细。用历史 B/B2 aggregate 只做规则反检：`selected=None complete=1/1`，配对均值差 `+0.0667`，95% CI `[-1.9667, 2.1667]`，Holm p `0.975`；tokens/game 相对上升 `26.03%` 超过 25% 护栏，结论 `not_eligible`。详见 [M2-03 报告](M2-03-GATE.md)。
- 决定：保留为 M2-03 默认门控。现有候选均未晋级；本轮不启动新模型批次，也不宣称 RSI 已获得策略收益。

## ADAPT-005 M2-04 谱系归档与持久性复测口径

- 日期：2026-12-27
- 触发证据：M2-02 已能生成内容寻址的候选快照，M2-03 已能判定候选是否晋级，但尚无持久记录把“改动理由—父快照—门控结果—晋级—后续复测”连成可审计链条；研究计划要求“更新后复测，记录持久性”。
- 影响层：外环归档与复测记录；模型输入、动作协议、统计门限和既有运行产物不变。
- 旧行为：候选和门控结果只在内存/独立文件中产生，无法从单一台账证明某候选基于哪个父版本、为何被改、是否真实通过门控、晋级后收益是否复测。
- 改动（先登记后实现）：
  - 采用单一追加式 JSONL 谱系台账，写入后 `flush` + `fsync`；每个事件有序号、UTC 时间、事件类型。候选注册必须先于评测，记录完整 artifact 快照（版本、父版本、kind、公开 content）、非空改动理由与注册序号。
  - 评测事件只接受 `spire-statistical-gate-v1` 报告，引用已注册的 baseline 与候选；报告的选择结果必须与“合格候选中配对均值差最大、平局按 id 字典序”一致。晋级必须引用一个选中该候选的门控事件，baseline 必须是当前 incumbent，且候选父版本必须等于当前 incumbent 的 artifact 版本；同一候选只能晋级一次。
  - 持久性复测只引用已晋级候选在至少一次后续晋级之后产生的完整门控报告，且复测报告的 baseline 必须等于该候选晋级时的 baseline，不能改用更容易的比较对象。沿用 ADAPT-004 原门限，不新增或放宽统计规则：候选行 `eligible=true` 记为 `retained=true`；完整但未通过记为 `false`；数据不完整记为 `null`（不以缺失证据充当保留失败）。同一候选/评测重复登记复测会被拒绝。
- 预期作用：让每个晋级和后续保留结论都能回溯到不可变候选与完整门控证据，防止“先晋级后补理由”或拿不完整结果冒充持久保留。
- 控制变量：本步不运行模型，不改变候选内容、评测输入或统计阈值；复测的定义复用 M2-03 报告，实际复测运行留给 M2-05/后续外环。
- 验收：单元测试覆盖追加持久化与重启恢复、父版本/理由校验、伪造或未注册评测拒绝、非选中候选/错误基线/错误父版本不能晋级、至少一次后续晋级才能复测、retained 三态、重复复测拒绝与确定性事件。
- 实际结果：已实现 `src/spire_rsi/harness/lineage.py` 的追加式 JSONL 台账、重放和晋级/复测约束。`tests/test_lineage.py` 13 项通过（含与真实 `evaluate_gate` 报告兼容）；全量 `653 passed in 4.02s`，退出码 0；Ruff `All checks passed!`。未新增模型运行。
- 决定：保留 ADAPT-005 口径。M2-04 的归档/复测记录能力完成；真实候选复测与持久性结论仍待 M2-05 外环产生，不以单元测试夹具代替。详见 [M2-04 报告](M2-04-LINEAGE.md)。

## ADAPT-006 M2-05 公开 harness 运行时与 D/E 种子

- 日期：2026-12-27
- 触发证据：M2-02 至 M2-04 已具备候选编辑、统计门控和谱系归档，但 `HarnessArtifact` 尚未进入实际模型调用；D（语言侧 harness）与 E（完整 harness）无法在同一 runner 中形成可审计配对。此前 B/B2 的静态观测对照不能代替 RSI 候选实验。
- 影响层：模型 system/user 输入、观测附加内容、确定性工具输出、控制流枚举与评测输出目录；统计阈值、模型、动作协议、种子和奖励不变。
- 旧行为：runner 只接受静态 `notes` 和固定观测模式；artifact 版本只是可编辑/归档数据，不会改变一次对局。
- 改动（先登记后实现）：
  - 新增 `HarnessRuntime` / `compile_harness` / `load_harness_artifact`。D 臂允许 `prompt`、`skills`、`memory`、`retrieval`；E 臂在此基础上允许 `tool_policy`、`control_flow`、`serializer`。D 中出现 E 专属区段直接报错，未知键/区段、禁用泄漏键、超预算和错误 artifact 版本一致性都拒绝。
  - 运行时将 artifact 的 prompt 追加到既有 JSON 系统提示；skills/memory 作为带 `COMBAT`/`NONCOMBAT`/`ALL` 条件的公开 user-message 指引块，由 `retrieval.mode` 为 `all` 或 `kind` 决定召回。E 的 `combat_budget` 与 `action_inventory` 只解析已渲染的公开观测文本和合法动作标签，输出敌人来袭伤害/次数、玩家 HP/护甲/能量与未格挡估算、动作数量与索引；非战斗时明确标注不可用。控制流当前只开放 `single_decision`，序列化只允许 `default` 或 `full_public_cards`。
  - `run_llm_episode` 新增 artifact/arm 参数，记录 `harness_version`、元数据及每步 `tool_output`；artifact 与 bounded notes 互斥。`eval_llm_val.py` 新增 `--harness-artifact`/`--harness-arm`，按版本/臂使用独立 `m2-05-*` 输出目录；恢复时同时校验观测模式和 artifact 版本。新增 `configs/harness/d-seed.json`（`h-7bb56b27490b7ffb`）与 `e-seed.json`（`h-65181666de6f282b`），种子不含额外策略文本，E 仅比 D 多两个公开工具和单决策控制。
  - 模型、采样参数、动作 schema、30 个 `meta-val` 配对口径、M2-03 门限和 M2-04 谱系规则全部沿用，不新增 trade-off 阈值。
- 预期作用：使 D/E 候选的差异只来自公开 harness 内容，并让每次模型调用可追溯到不可变版本与逐决策证据；为后续真实候选生成、配对门控和持久性复测提供可执行入口。
- 控制变量：同一冻结 LLM、`reasoning_effort=xhigh`、`temperature=0.0`、`max_tokens=8192`、JSON 动作协议、角色/难度/最大步数、观测公开性和原始评测统计不变；工具只读已渲染公开文本，禁止读取种子、split、RNG、隐藏抽牌、SpireNet 标签或结果。
- 验收与结果：`tests/test_harness_runtime.py` 8 项通过；全量 `661 passed in 4.70s`，Ruff `All checks passed!`，均退出码 0。E 臂 seed 2000 短烟测：3 个决策、4 次请求、0 error、1 次非法回复经修复、最终 `INCOMPLETE`；决策 JSONL 含 `harness_version` 和公开 `tool_output`，不是完整局或性能样本。D/E 种子可编译且元数据符合预期。
- 决定：保留 ADAPT-006。runner 接入已完成，但真实 D/E RSI 候选、完整 30 种子评测、门控选择与持久性复测尚未产生；M2-05 保持进行中，不把短烟测当晋级或得分证据。详见 [M2-05 报告](M2-05-HARNESS-RUNTIME.md)。

## ADAPT-007 逐决策推理预算与强制动作旁路

- 日期：2026-12-27
- 触发证据：ADAPT-006 的 E 臂 seed 2000 / 3 决策短烟测用了 4 次请求、17,950 tokens、124.892 秒 LLM、126.601 秒墙钟；首个请求在 7,103 completion tokens 处以 `finish_reason=length` 截断后重试。用户指出“3 个决策就耗时这么久，一场对局涉及上百个决策不能忍受”，要求优化每决策开销，并把自优化对象从纯 prompt 扩到工具/控制流（决策树式选择器）。v3 的 30 决策烟测仍有 4 次 COMBAT 首答在 2,048 tokens 截断，说明单纯压低输出预算不够。
- 影响层：推理预算（reasoning effort / max_tokens / timeout）、控制流确定性旁路、逐决策日志；不改变冻结模型、temperature、动作 schema、观测公开性、种子、难度或统计门限。
- 旧行为：每个决策都用 `reasoning_effort=xhigh`、`max_tokens=8192`、`timeout_seconds=180`；即使所有合法动作标签完全一致也调用 LLM；E 的 `control_flow` 只允许 `single_decision`。
- 改动（本轮登记并实现）：
  - `inference` 成为 E 专属 artifact 区段：可配置 `default` 与按公开决策类型的覆盖；支持 `reasoning_effort` = none/low/medium/high/xhigh，`max_tokens` 64–8192，`timeout_seconds` 5–180；未知类型/键/越界值拒绝。D 臂仍拒绝 `inference`。
  - `control_flow.bypass_forced_actions=true` 只在合法动作数恰好为 1，或所有合法动作标签完全相同时生效：选择索引 0，写入 `decision_source=harness_forced`、`finish_reason=harness_forced` 的零 usage 记录；其他情况必须问模型。旁路不使用隐藏信息或策略启发式。
  - `run_llm_episode` 按决策 kind 解析预算并传给 LLM 调用与修复调用；逐决策 JSONL 记录请求的 effort/max_tokens/timeout 和来源，摘要累计 `deterministic_decisions`。未启用 artifact 的 B/C 行为不变。
  - 候选配置：`configs/harness/e-reflex-v1` 到 `e-reflex-v5` 均保留为候选；v5（`h-5d08fb2d4be173f8`）为 default none/512/45、COMBAT low/2048、工具仍为 `combat_budget` 与 `action_inventory`。
- 预期作用：普通非战斗决策不再产生 reasoning token；战斗使用低推理预算；对语义强制的动作完全跳过 LLM；用吞吐与非法率证据决定是否保留，而不是只靠 prompt 文本。
- 控制变量：同一冻结 `deepseek-v4.1-flash` 服务、temperature=0.0、JSON 动作协议、IRONCLAD/Standard/A10、30 个 `meta-val` 种子、观测模式、门控规则与 ADAPT-006 相同；候选只改 E 的推理/控制配置。基线 seed artifact 与 B/C/D 默认路径不变。
- 验收与结果：
  - 运行时/客户端测试与全量回归：`665 passed in 4.07s`，Ruff `All checks passed!`，退出码 0。
  - 取消推理的网关探针：`reasoning_effort="none"` 返回即时答案、0 reasoning tokens；`"minimal"` 在 64-token 探针中耗尽预算并截断。
  - v1（1024 max）3 决策出现 2 次非法回复、1 次 fallback，淘汰；v2（low/4096）3 决策 38.42 秒、6,557 tokens、0 非法；v3（COMBAT medium/2048）30 决策 129.35 秒、34,296 tokens、4 次非法（均修复）、floor 5；v4（COMBAT medium/4096）30 决策 206.36 秒、43,252 tokens、3 次非法、floor 5；v5（COMBAT low/2048）30 决策 76.96 秒、24,503 tokens、0 非法、0 fallback、floor 4。
  - 这些是同一 seed 的短烟测，楼层差异不能归因于策略质量；相对 v4，v5 明显更快且无非法；相对 v3，v5 更快且无非法但短局 floor 更低，需完整配对门控裁决。
- 决定：保留 ADAPT-007 实现。v1–v4 保留为失败/探索记录，不用于后续基线；v5 只作为待完整 30 种子配对的候选，不宣称已晋级或已超过任何 incumbent。下一步另立 ADAPT 候选，把规则树/选择器做成 artifact 可编辑的确定性工具与可学习控制流，并纳入同一门控与谱系流程；本轮不把它假称为已实现。
- 关联：M2-05、`configs/harness/e-reflex-v5.json`、`src/spire_rsi/harness/runtime.py`、`src/spire_rsi/llm/spire_episode.py`；Codex/MiniMax CLI 安装配置见 PROGRESS。

## ADAPT-008 真实外环入口与耐久反馈接线

- 日期：2026-12-27
- 触发证据：M2-00/M2-05 的状态已具备门控、谱系与停滞日志模块，但代码中尚无调用点把“门控结果→谱系→晋级→`record_round()`→评审”串成一条真实外环；用户要求框架必须具备反馈修改机制，并把所有调整记录在案。
- 影响层：外环编排、归档引用与反馈日志；不改变模型输入、动作选择、评分口径、统计门限或候选策略。
- 旧行为：`StagnationTracker`、`AdaptationJournal`、`LineageArchive` 主要由单元测试直接调用；没有统一入口消费门控报告，也没有把晋级后的 incumbent 变化与下一轮基线绑定。
- 改动：
  - 新增 `src/spire_rsi/outer_loop.py`：`OuterLoop.record_gate()` 先校验 stale baseline/待评审阻塞，再调用 `LineageArchive.record_gate()`，只有谱系接受时才 `record_promotion()`，最后调用 `AdaptationJournal.record_round()`；`record_review()` 转发为真实 `record_review()` 调用；`status()` 输出 incumbent、无进展轮数、pending trigger 与停止状态。
  - 新增 `scripts/run_harness_rsi.py` 子命令 `init / register-candidate / record-gate / review / status`；它从真实 artifact 与 30 种子 aggregate 生成配对门控报告并写入统一 run 目录，不把短烟测打包成门控。
  - lineage 作为晋级权威；门控报告的 baseline 必须等于当前 incumbent，错误候选选择会在写 journal 前被拒绝，避免“先记晋级、后发现非法”的伪记录。
- 控制变量：外环本身不进入模型可见内容，不改 ADAPT-004 门限与 ADAPT-005 谱系规则；候选 artifact 仍须满足 parent=incumbent，真实评测种子仍为 `meta-val` 30 个。
- 验收计划：单元测试覆盖无进展 3 轮触发 REVIEW、pending 阻塞、重启后阻塞保留、review 清除阻塞、成功晋级更新 incumbent 并清零连续无进展、非法选择不写 journal；CLI 用合成 30 种子 aggregate 验证全链路；真实 E seed vs v5 的 60 局配对门控作为下一项长任务。
- 实际结果：`tests/test_outer_loop.py` 3 passed；`python -m ruff check src/spire_rsi/outer_loop.py tests/test_outer_loop.py scripts/run_harness_rsi.py` 通过。合成 CLI 烟测：初始化 lineage 2 条事件，`record-gate` 写入 `evt-000003`、incumbent 更新为 `h-5d08fb2d4be173f8`，journal 轮次 1；另验证 `init` 后 `register-candidate` 可注册 parent=incumbent 的 v5；这些是接线烟测，不是实际策略晋级证据。
- 决定：保留 ADAPT-008。真实 E-seed 对 v5 的完整 30 种子评测尚未运行，M2-00/M2-05 不标记完成；下一轮优先启动该配对评测（一个长任务），同时把规则树/选择器候选留给后续 ADAPT。
- 关联：M2-00、M2-03、M2-04、M2-05、`src/spire_rsi/outer_loop.py`、`scripts/run_harness_rsi.py`、`tests/test_outer_loop.py`。

## ADAPT-009 公开状态规则树与确定性动作选择器

- 日期：2026-12-27
- 触发证据：用户指出“3 个决策就耗时这么久，一场对局涉及上百场决策不能忍受”，要求优化每决策开销，并明确要“决策树一样的东西”和自优化出的工具，而不是纯 prompt 优化。ADAPT-007 的 v5 已降低推理预算，但除完全强制动作外仍逐步调用冻结 LLM；v5 完整 30 种子门控正在运行，尚无晋级结论。
- 影响层：E 臂模型输入前的控制流、逐决策日志和摘要；D 臂、B/C 基线、冻结模型、采样参数、观测公开性、动作 schema、种子和统计门限不变。
- 旧行为：除 `bypass_forced_actions` 的单一/同标签动作外，每个决策都调用 LLM；artifact 中没有规则树或确定性动作选择器。
- 改动（本轮实现并登记；后续变更先登记）：
  - 新增 `src/spire_rsi/harness/rules.py`：`control_flow.rules` 支持 `all` / `any` / `not` 组合和 `feature` / `op` / `value` 叶条件；特征只从公开观测文本和合法动作标签提取，包括 `kind`、HP/格挡/能量、手牌与可出牌数、敌人数、来袭伤害/次数、未格挡伤害、致死来袭、攻击/格挡/药水动作数等。未知特征、类型不匹配、重复规则 id、超深/超节点/超条数都在编译时拒绝。
  - 动作选择器按 `verb`（首个词）、`prefix`、`contains` 约束合法标签，取第一个匹配索引；规则按声明顺序匹配，条件或选择器未命中就继续下落，最终由 LLM 决定。规则引擎不读取种子、隐藏抽牌、RNG、SpireNet 标签或未来信息。
  - `HarnessRuntime` 编译规则并在模型调用前查询；`run_llm_episode` 仍先处理完全强制动作，再应用规则。命中时写入 `decision_source=harness_rule`、`rule_id`、零 usage 的占位记录，累加 `deterministic_decisions` 与 `rule_decisions`；未命中保持原有 LLM 路径。artifact 元数据暴露 `rule_count` / `rule_ids` 便于审计。
  - E 专属 `control_flow.rules` 有上限保护（64 条规则、256 个条件节点、16 层深度）；D 臂继续拒绝控制流规则。未配置规则的现有 artifact 行为不变。
  - 候选配置 `configs/harness/e-rule-v6.json`（`h-accb89b91f9fb793`）：沿用 v5 的推理预算、强制动作旁路和公开工具，增加 `lethal-block`（致死来袭且有格挡动作时选第一个 `Gain ... Block` 卡）与 `free-attack`（未格挡伤害为 0 且有攻击动作时选第一个 `[Attack]` 卡）。因 v5 尚待门控，v6 的 parent 仍为已注册种子 `h-65181666de6f282b`；若 v5 晋级，须以 v5 为父创建同内容后继，不能把未晋级 v5 当基线。
- 预期作用：把高频、可公开判定的决策从模型调用改为可审计的确定性规则执行，降低每局延迟和 token；让策略工具本身成为外环可编辑、可门控、可回滚的 artifact 内容，而非提示词文本。
- 控制变量：同一冻结 `deepseek-v4.1-flash`、temperature=0.0、动作协议、观测渲染器、IRONCLAD/Standard/A10、30 个 `meta-val` 种子、ADAPT-004 门限与 ADAPT-005 谱系口径；规则只对 E 生效，v6 未参与当前正在运行的 v5 评测。
- 验收与结果：新增 `tests/test_harness_rules.py` 15 项，覆盖公开特征提取、规则顺序、首匹配索引、未命中回退、选择器未命中、默认无规则、D 臂拒绝、六类畸形规则、重复 id 与 v6 artifact 校验。目标 `tests/test_harness_rules.py + tests/test_harness_runtime.py` 为 `26 passed`，全量 `692 passed in 4.10s`，退出码 0，`ruff check .` 为 `All checks passed!`。本步没有新增模型调用；v6 尚未注册、未评测、未晋级。
- 决定：保留规则引擎实现。v6 是待门控候选，不是策略收益证据；先等当前 E-seed/v5 的 30 种子配对结果与外环门控，再按 parent=incumbent 规则注册并评测。当前长任务 `pwsh-4e358b4fff3642fc` 继续运行，不并行启动第二个长评测。
- 关联：M2-00、M2-05、ADAPT-007、ADAPT-008、`src/spire_rsi/harness/rules.py`、`src/spire_rsi/harness/runtime.py`、`src/spire_rsi/llm/spire_episode.py`、`tests/test_harness_rules.py`、`configs/harness/e-rule-v6.json`。

## ADAPT-010 门控护栏方向修正

- 日期：2026-12-27
- 触发证据：v5 真实 30 种子门控报告显示 `invalid_reply_rate` 由 0.038961 升至 0.085887（delta +0.046926），`fallback_rate` 由 0.003607 升至 0.018285（delta +0.014679），但两项 guardrail 被算作 `passed=true`。ADAPT-004 明文规定这两项“上升不超过 0.02 / 0.01”。
- 影响层：统计门控；不改变模型、runner、候选内容、评测种子、bootstrap/置换种子和阈值。
- 旧行为：`_guardrail_checks` 对 `win_rate`、`invalid_reply_rate`、`fallback_rate` 一律使用 `delta >= -margin`，把“不能下降”的错误方向套用到允许小幅上升的指标，导致 invalid/fallback 的上升也会通过。
- 改动：仅改 `src/spire_rsi/gate.py` 的方向判断：`win_rate` 继续 `delta >= -win_rate_margin`（默认 0），invalid/fallback 改为 `delta <= margin`。新增两个 `tests/test_gate.py` 用例，覆盖增加量超过 0.02/0.01 时被拒绝。阈值、指标定义、配对和输入校验均未改变。
- 预期作用：阻止协议质量或回退率明显变差的候选因主指标或成本改善而误晋级。
- 控制变量：同一 30 个 `meta-val` 种子、同一 bootstrap/sign-flip 种子、同一统计口径。
- 验收与结果：`tests/test_gate.py` 13 passed；全量 `694 passed in 4.51s`，退出码 0；`ruff check src/spire_rsi/gate.py tests/test_gate.py` 通过。用修复后代码复算 v5 真实 aggregate 到 `artifacts/gates/m2-05-v5-corrected-gate.json`：`selected=None`、`eligible=false`，除主指标/CI 原因外新增 `guardrail_failed:invalid_reply_rate,fallback_rate`；两项 delta 分别为 +0.046926 和 +0.014679。原 `lineage:evt-000003` 在修复前生成，其 guardrail 布尔字段沿用旧计算；主结论（不晋级、`selected=None`）未受影响。为保持追加式台账不手改原始事件，以复算文件与本节记录更正依据。
- 决定：保留修复；不调整 ADAPT-004 阈值；今后所有门控使用修复后代码。v5 仍不晋级。若要把旧门控记录本身修正为无历史瑕疵，只能在后续门控轮次追加更正事件，不能删除或重写 `evt-000003`。
- 关联：M2-03、M2-05、ADAPT-004、ADAPT-005、`src/spire_rsi/gate.py`、`tests/test_gate.py`、`artifacts/gates/m2-05-v5-corrected-gate.json`。

## ADAPT-011 按决策类别的推理预算树

- 日期：2026-12-27
- 触发证据：v6（`h-accb89b91f9fb793`）完成 30 个 `meta-val` 种子后门控拒绝：0 胜、平均 `furthest_floor=9.67`（E-seed `14.40`），invalid reply rate `0.085616`（E-seed `0.038961`），配对差值 `-4.7333`、95% CI `[-7.0333,-2.5333]`。核查决策日志发现 169 条 `invalid_attempts>0` 的记录全部是 `kind=2`（COMBAT），且 `first_finish_reason=length`（空文本或被截断到 `{`）；v6 的 COMBAT 为 `low/2048`，修复重试复用同一预算。v5 的 30 种子平均楼层也为 `9.53`，说明统一压低预算已造成质量回退，不能继续只靠同向压缩。
- 影响层：E 臂 artifact 的 `inference.default` / `inference.by_kind`。v6 的规则树、公开工具、强制动作旁路、观测、动作协议、冻结模型、采样、种子和门控阈值均保持不变；D 臂与 B/C 不受影响，本步不改代码。
- 旧行为：v6 的 `inference.default` 为 `none/512/45`，COMBAT 为 `low/2048`（超时沿用全局值），其余决策未单独覆盖；v6 的另一项预测性规则 `free-attack` 仍保留在同一规则树中以便本轮只改变预算分配。
- 改动：新增候选 `configs/harness/e-rule-v7.json`（`h-d20eab620a0c92da`，parent 仍为当前 incumbent seed `h-65181666de6f282b`）。在 v6 内容上仅重排推理预算：
  - `default`: `none/768/45`；
  - COMBAT、CARD_SELECT、EVENT: `medium/4096/120`；
  - CARD_REWARD、SHOP: `low/2048/60`；
  - REST、TREASURE: `low/1024/45`；
  - MAP、REWARD 使用默认预算。
- 预期作用：给输出和推理留出足够 token，减少 v6 的 COMBAT 长度截断与非法回复回退；把中等推理放回高杠杆的选牌/事件节点，恢复早期构筑与路线决策质量，同时仍比 E-seed 的 xhigh/8192 全局配置便宜。
- 控制变量：同一冻结 `deepseek-v4.1-flash`、temperature=0.0、IRONCLAD/Standard/A10、30 个 `meta-val` 种子、公开观测渲染、动作 schema、门控阈值和 ADAPT-005 谱系口径；v7 对 E-seed 做配对门控。v6 是触发本轮适配的证据，不作为 v7 的 parent（v6 未晋级）。
- 验收与结果：`load_harness_artifact` / `compile_harness` 成功；`tests/test_harness_runtime.py` + `tests/test_harness_rules.py` 目标测试通过；真实外环 `register-candidate` 返回 `registered=h-d20eab620a0c92da`、`parent=h-65181666de6f282b`、`lineage_events=6`。30 种子于 2026-12-27 15:16 +08:00 完成：30/30、0 胜、30 负，平均 `furthest_floor=10.3333`（E-seed `14.40`），invalid reply rate `0.099958`（E-seed `0.038961`），fallback rate `0.014762`（E-seed `0.003607`），每局 tokens `130,483`、每局墙钟 `693.9` 秒，batch `2,814.415` 秒。配对门控 `lineage:evt-000007`：均值差 `-4.0667`，95% CI `[-6.4333,-1.6333]`，Holm p `0.0031`；拒绝原因 `primary_difference_not_positive`、`primary_ci_lower_not_positive`、`guardrail_failed:invalid_reply_rate,fallback_rate`。成本较 E-seed 降低，但质量回退且协议护栏两项超限。部分日志的 116 条非法记录仍全部为 `length`，COMBAT/EVENT/CARD_SELECT 的 `medium/4096` 也出现截断。
- 决定：不晋级，候选归档；本轮为连续第 3 个无进展 round，真实 `record-gate` 得到 `trigger=review`、`rounds_without_progress=3`。评审及后续适配方向见 ADAPT-012。
- 关联：M2-00、M2-05、ADAPT-007、ADAPT-009、ADAPT-010、`configs/harness/e-rule-v7.json`、`artifacts/rsi-loop/m2-05-v5-gate/lineage.jsonl`。

## ADAPT-012 三轮停滞评审：停止预算压缩并隔离验证公开规则树

- 日期：2026-12-27
- 触发证据：连续三个真实门控 round 未晋级，且失败成本都集中在推理预算压缩与协议回退。三轮共同基线为 E-seed（`h-65181666de6f282b`，floor `14.40`、invalid `3.90%`、fallback `0.36%`、`297,846` tokens/game）：

  | 候选 | mean `furthest_floor` | invalid rate | fallback rate | paired mean diff | Holm p | tokens/game 变化 |
  | --- | ---: | ---: | ---: | ---: | ---: | ---: |
  | v5 `h-5d08fb2d4be173f8` | 9.53 | 8.59% | 1.83% | -4.87 | 0.0002 | -67.4% |
  | v6 `h-accb89b91f9fb793` | 9.67 | 8.56% | 1.18% | -4.73 | 0.0003 | -71.6% |
  | v7 `h-d20eab620a0c92da` | 10.33 | 10.00% | 1.48% | -4.07 | 0.0031 | -56.2% |

  v5 的 invalid/fallback 护栏超限（修正方向后复算）；v6 的 invalid 超限；v7 的 invalid 和 fallback 同时超限。v7 把 COMBAT/EVENT/CARD_SELECT 提到 `medium/4096` 后，floor 仍比基线低 4.07 层、invalid 仍为 10.00%，部分日志的截断原因仍全部是 `length`。继续沿预算压缩方向迭代没有证据支持。
- 影响层：外环适配策略、下一候选的 E 臂控制流和推理配置；不改门控、评测数据、观测渲染或冻结模型。
- 旧行为：v5/v6/v7 同时改变推理预算与工具/控制流，无法把规则树的作用从预算压缩中隔离；v5/v6 把压低预算当作主要延迟手段，v7 继续沿用该方向。
- 改动：完成停滞评审并记录 `choice=revise_harness`。停止把推理预算压缩作为当前适配主轴；下一候选 v8（`h-18dac7a7ec9d5e32`，parent 仍为 incumbent E-seed）只保留 v6 的两条公开规则 `lethal-block`、`free-attack`。v8 移除 v7 的整个 `inference` 覆盖和 `bypass_forced_actions`，因此相对 E-seed 的唯一差异是新增规则树；实际推理使用基线 `xhigh/8192/180`、temperature `0.0`。延迟优化留作后续独立轮次，避免再次混淆变量。
- 预期作用：先验证确定性规则树本身能否改善质量，同时确认 invalid/fallback 是否回到基线水平。若 floor 仍低于 E-seed，则下一条适配线转向更强的公开工具/决策树，而不是继续改提示词或继续砍预算。
- 控制变量：同一冻结 `deepseek-v4.1-flash`、temperature=0.0、IRONCLAD/Standard/A10、30 个 `meta-val` 种子、动作 schema、公开观测与门控阈值；v8 对 E-seed 做配对门控。v8 的规则树与 v6 相同，但推理预算和强制旁路恢复/移除到与 E-seed 可比的状态。
- 验收与结果：真实评审已写入 `artifacts/rsi-loop/m2-05-v5-gate/reviews.jsonl`，`choice=revise_harness`，评审后 `rounds_without_progress=0`、`pending_trigger=none`。v8 通过 `load_harness_artifact` / `compile_harness` 校验（规则 `lethal-block`、`free-attack`），`register-candidate` 返回 `registered=h-18dac7a7ec9d5e32`、`parent=h-65181666de6f282b`、`lineage_events=8`。30 种子评测 job `pwsh-90bbef4a6e3a405e` 已启动，输出 `artifacts/llm-eval/m2-05-v8-h-18dac7a7ec9d5e32-meta-val`。17:30 完成 30/30，0 胜，平均 floor `12.3333`（E-seed `14.40`），invalid `4.9421%`、fallback `0.3836%`；配对门控 `lineage:evt-000009` 拒绝：均值差 `-2.0667`、95% CI `[-4.5333,0.3667]`、Holm p `0.1232`，护栏全部通过。
- 决定：评审结论已生效；v8 作为受控候选保留，尚不声称晋级。若 v8 仍不晋级，后续评审应检查规则覆盖率和规则选择的动作质量，而不是把预算压缩再次作为默认修复。
- 关联：M2-00、M2-05、ADAPT-007、ADAPT-009、ADAPT-011、`configs/harness/e-rule-v8.json`、`artifacts/rsi-loop/m2-05-v5-gate/reviews.jsonl`、`artifacts/rsi-loop/m2-05-v5-gate/lineage.jsonl`。

## ADAPT-013 v8 门控拒绝：改进规则动作质量而非继续调预算

- 日期：2026-12-27
- 触发证据：v8 的 30 种子评测完成，30/30、0 胜，平均 `furthest_floor=12.3333`（E-seed `14.40`）；详细门控 `artifacts/gates/m2-05-v8-detailed-gate.json` 配对均值差 `-2.0667`、95% CI `[-4.5333,0.3667]`、Holm p `0.1232`，拒绝原因为主指标差不为正、CI 下界不为正、Holm p 超阈值；invalid/fallback/tokens/墙钟/胜场护栏全部通过。真实 `record-gate` 记录 `lineage:evt-000009`、`rounds_without_progress=1`、`pending_trigger=none`。30 局 3,650 决策中规则命中 597（16.36%），其中 `free-attack=492`、`lethal-block=105`；规则命中计数与逐种子 floor 差的 Pearson r=0.209（n=30，仅描述性），不支持把规则命中数当作收益证据。
- 影响层：E 臂公开规则选择器（`src/spire_rsi/harness/rules.py`）与规则候选 artifact；不改推理预算、观测、模型、门控或数据集。
- 旧行为：`ActionSelector` 只支持 `verb/prefix/contains`，返回主机合法动作顺序中的第一个匹配；v8 的 `free-attack` 可选中低伤害攻击，`lethal-block` 可选中低格挡牌，未利用标签中已经公开的伤害/格挡数值。
- 改动：新增 `max_damage`、`max_block` 两个布尔排序约束；从公开合法动作标签解析 `Deal N damage`（支持 `N times` 倍率）和 `Gain N Block`，选择最高分值，同分保留主机顺序；没有正分候选时返回 `None` 回退 LLM。v9 候选 `configs/harness/e-rule-v9.json`（`h-5e34a718f1a5b34d`，parent 仍为 incumbent E-seed `h-65181666de6f282b`）保留 `lethal-block`/`free-attack`，分别用最高格挡/最高总伤害排序，并新增 `end-turn-no-playables`：COMBAT 中无手牌可出、无药水动作且存在 END_TURN 时确定性结束回合。v9 仍使用基线推理 `xhigh/8192/180`，不启用 `bypass_forced_actions`，不改变动作 schema 或隐藏信息边界。
- 预期作用：先修正“规则命中却选到低价值动作”的直接质量缺口，同时以安全结束回合规则降低无决策空间时的延迟；收益仍需 30 种子配对门控验证。
- 运行时观察：v9 日志及 v8 决策记录中，`Twin Strike`、`Dismantle` 等卡牌的动作标签用 `{HitCount:choose(2):twice|2 times}` 表达多段攻击，而当前选择器只解析数字形式的 `N times`，这类动作按首段伤害计分。为保持运行中 v9 的行为一致，本轮不热改选择器；这是 v9 完成后的下一候选修正点。
- 控制变量：冻结同一 `deepseek-v4.1-flash`、temperature=0.0、IRONCLAD/Standard/A10、同一 30 个 `meta-val` 种子、同一基线推理配置与门控阈值；v9 对 E-seed 做配对门控，不与已拒绝的 v8 直接比较晋级。
- 验收与结果：新增选择器排序/回退/非法参数测试与 v9 artifact 加载测试；全量 `700 passed in 4.75s`，Ruff `All checks passed!`。`register-candidate` 返回 `registered=h-5e34a718f1a5b34d`、`parent=h-65181666de6f282b`、`lineage_events=10`。v9 30 种子 job `pwsh-d41ecd23239945fd` 已启动，输出 `artifacts/llm-eval/m2-05-e-h-5e34a718f1a5b34d-meta-val`；17:35 检查仍为 running，尚无终局摘要。
- 决定：v8 不晋级；继续以规则动作质量为当前适配方向，等待 v9 完整门控，不在结果出来前声称改进有效。
- 关联：M2-00、M2-05、ADAPT-007、ADAPT-009、ADAPT-012、`configs/harness/e-rule-v8.json`、`configs/harness/e-rule-v9.json`、`artifacts/gates/m2-05-v8-detailed-gate.json`、`artifacts/rsi-loop/m2-05-v5-gate/lineage.jsonl`。

## ADAPT-014 v9 门控拒绝：修正动态多段伤害解析与过度格挡

- 日期：2026-12-28
- 触发证据：v9 完成 30/30（0 error、0 胜 30 负），平均 `furthest_floor=11.6667`（E-seed `14.40`），invalid `4.0888%`、fallback `0.2171%`，每局 tokens `195,101.13`、每局墙钟 `1,068.53` 秒。详细门控 `artifacts/gates/m2-05-v9-detailed-gate.json` 配对均值差 `-2.7333`、95% CI `[-5.6333,0.3000]`、Holm p `0.0960`，拒绝原因为 `primary_difference_not_positive`、`primary_ci_lower_not_positive`、`holm_adjusted_p_above_alpha`；护栏全部通过。真实 `record-gate` 写入 `lineage:evt-000011`（round `m2-05-v9-e-seed-paired-1`），`selected=None`、`promoted=false`、`rounds_without_progress=2`、`pending_trigger=none`。
- 规则行为证据：v9 的 3,225 个决策中 174 个含动态 `{HitCount:choose(2):twice|2 times}` 标签（232 次），旧解析把 `Twin Strike`、`Dismantle` 等误按首段伤害计分。COMBAT 2,192 决策中 `free-attack=373`、`lethal-block=124`、LLM=1,695；`lethal-block` 的 124 次触发仅 4 次能用单张格挡覆盖 incoming，120 次不足以完全防住，强制格挡会牺牲反击/击杀机会。
- 影响层：E 臂公开规则解析与动作选择（`src/spire_rsi/harness/rules.py`）及规则候选 artifact；不改推理预算、模型、观测、schema、数据或门控。
- 旧行为：`_damage_value` 只识别数字 `N times`，动态 HitCount 被低估；`lethal-block` 一见致死 incoming 就强制出最高格挡牌，即使单张无法防住；没有基于公开伤害的致死攻击规则。
- 改动：新增 `_HITCOUNT_RE` 并在 `Deal N damage` 后遇到 `{HitCount:choose(k):...}` 时把总伤害乘以 k；新增 `_TARGET_RE`、`_is_lethal_attack`、`has_lethal_attack`/`can_full_block` 公开特征和 `lethal` selector（不可与 `max_block` 同用，且必须为布尔值）。v10 候选 `configs/harness/e-rule-v10.json`（`h-3059eb30c6239d53`，parent 仍为 incumbent E-seed `h-65181666de6f282b`）规则顺序为 `lethal-attack-single`（COMBAT、单敌人、公开致死攻击）→ `lethal-block`（COMBAT、incoming 致死、单张牌可完全格挡）→ `free-attack` → `end-turn-no-playables`。保持基线推理 `xhigh/8192/180`，不开强制动作旁路。
- 预期作用：把动态多段攻击计分修正，把强制动作限制在有充分公开证据能立即击杀或完全防住的决策上；其余情况交回 LLM，避免 v9 的规则过度触发。
- v9 日志回放：按 v10 条件在 v9 COMBAT 决策上回放，命中 `lethal-attack-single=134`、`lethal-block=4`、`free-attack=349`、LLM=1,705（规则覆盖 487/2,192=22.2%）；原 `lethal-block` 的 124 次中 106 次回退 LLM、14 次改走致死攻击、4 次保留；24 次原 `free-attack` 升级为致死攻击，96 次原 LLM 决策新增致死攻击。回放仅用于检查规则作用面，不等同于胜率证据。
- 验收与结果：新增动态 HitCount、致死 selector 边界、单张足额格挡与 v9/v10 artifact 加载测试；全量 `706 passed in 4.23s`，Ruff `All checks passed!`。`register-candidate` 返回 `registered=h-3059eb30c6239d53`、`parent=h-65181666de6f282b`、`lineage_events=12`。v10 30 种子 job `pwsh-a75fcaff703447ae` 已启动，输出 `artifacts/llm-eval/m2-05-e-h-3059eb30c6239d53-meta-val`，日志 `artifacts/llm-eval/m2-05-v10.log`；尚未有终局聚合或门控。
- 决定：v9 不晋级；v10 作为受控候选继续评测，不提前声称改进有效。下一步完整 30 种子聚合、真实门控；若 v10 仍不晋级，再检查剩余公开规划缺口与更强的确定性工具。
- 关联：M2-00、M2-05、ADAPT-012、ADAPT-013、`configs/harness/e-rule-v10.json`、`artifacts/gates/m2-05-v9-detailed-gate.json`、`artifacts/rsi-loop/m2-05-v5-gate/lineage.jsonl`。

## ADAPT-015 v10 第三次门控拒绝：停止窄规则迭代，先完成 D/E 控制对照

- 日期：2026-12-28
- 触发证据：v10 完成 30/30、0 error、0 胜 30 负，平均 `furthest_floor=13.1667`（E-seed `14.40`），max floor 29；invalid rate `4.8718%`、fallback rate `0.5330%`，每局 tokens `264,290.43`、每局墙钟 `1,442.26` 秒。详细门控 `artifacts/gates/m2-05-v10-detailed-gate.json` 配对均值差 `-1.2333`、95% CI `[-3.6342,1.2333]`、Holm p `0.3502`，拒绝原因为 `primary_difference_not_positive`、`primary_ci_lower_not_positive`、`holm_adjusted_p_above_alpha`；win/invalid/fallback/token/wall 护栏全部通过。真实 `record-gate` 写入 `lineage:evt-000013`（round `m2-05-v10-e-seed-paired-1`），`selected=None`、`promoted=false`、`rounds_without_progress=3`、`trigger=review`。
- 规则行为证据：30 局共 3,940 个决策，日志中 `decision_source=harness_rule` 580 个（14.72%）：`free-attack=455`、`lethal-attack-single=122`、`lethal-block=3`；其余 3,360 个仍由 LLM 选择。v10 规则命中比 v9 更聚焦，缩小了与 E-seed 的均值差，但没有产生正配对收益或任何胜局。规则命中集中于局部攻击/格挡，未覆盖路径、资源和整套牌组规划。
- 影响层：外环适配策略与 D/E 实验顺序；不改冻结模型、推理预算、公开观测、动作 schema、种子或门控阈值。不新增 E 规则候选 artifact。
- 旧行为：连续沿 `lethal/free-attack` 局部规则迭代，在 3 个无进展轮次后仍缺少 D 臂对照与更广公开规划能力证据。
- 改动：真实 `review` 记录 `choice=revise_harness`，理由为停止继续堆叠局部致死/免费攻击规则，先完成 D-seed（`h-7bb56b27490b7ffb`）30 种子对照以隔离 E 工具/控制流贡献，再设计面向路径、牌组与资源决策的更广公开状态规划工具/决策树。评审证据引用 `artifacts/gates/m2-05-v10-detailed-gate.json`、`artifacts/rsi-loop/m2-05-v5-gate/lineage.jsonl#evt-000013` 与 v10 aggregate；评审后状态 `rounds_without_progress=0`、`pending_trigger=none`。
- 预期作用：建立 D/E 对照的可解释基线，确认 E 臂增益是否来自公开工具而非单纯 LLM 调用；下一候选应减少对局部规则的依赖，改为在公开状态上提供可验证的规划特征和动作排序依据。
- 控制变量：D 臂使用同一冻结 `deepseek-v4.1-flash`、temperature=0.0、IRONCLAD/Standard/A10、30 个 `meta-val` 种子、默认推理 `xhigh/8192/180`、公开观测与动作 schema；D-seed 只含语言侧 harness 区段，不含 E 专属工具和控制流。
- 验收与结果：D 臂评测 job `pwsh-3f28118d99ce422c` 已启动，输出 `artifacts/llm-eval/m2-05-d-h-7bb56b27490b7ffb-meta-val`，日志 `artifacts/llm-eval/m2-05-d-seed-full.log`；启动后尚未有终局摘要或聚合。v10 详细门控、`record-gate` 与 review 均已退出码 0 落盘。
- 决定：v10 不晋级，E-seed 仍为 incumbent；评审已完成并解除 `pending_trigger=review`。等待 D 臂完整 30 局后再做 D/E 对照，不提前声称 D 臂结果或下一候选有效。
- 关联：M2-00、M2-05、ADAPT-012、ADAPT-014、`configs/harness/e-rule-v10.json`、`configs/harness/d-seed.json`、`artifacts/gates/m2-05-v10-detailed-gate.json`、`artifacts/rsi-loop/m2-05-v5-gate/lineage.jsonl`。

## ADAPT-016 先修决策粒度与模型调用延迟：LLM 战略节点 + SpireNet 原子执行

- 日期：2026-12-28
- 状态：方向已撤回（2026-12-28，用户评审）。用户指出让 SpireNet 执行原子动作会使 LLM 成为 SpireNet 的枷锁，违背“LLM 负责战略、低层自动化负责日常执行”的设计理念。本记录保留为历史探索；SpireNet 执行器臂不进入主方案，也不作为旗舰架构。
- 触发证据：用户指出“决策粒度太细，调用太慢”是当前最大问题，要求先修复再做后续策略讨论。原设计每个主机原子决策都调用一次冻结 LLM；E-seed 在 seed 2000 上 299 个决策产生 306 个请求、耗时 3,297.40 秒，其中 `avg_llm_seconds=10.763`。D 臂 23 局日志中 COMBAT 约 2,125/3,126 决策（约 68%），表明绝大部分调用发生在逐张出牌/目标选择层级，而不是牌组、路径、事件和资源规划层级。按 E-seed 30 局 JSONL 统计，`CARD_REWARD,EVENT,SHOP,REST` 四类平均 16.23 次/局、最大 39 次；本次 seed 2000 混合臂的 40 次属于偏高样本。
- 影响层：LLM 评测运行时、动作执行器与评测 CLI；不改冻结模型、temperature、reasoning effort、公开观测、动作 schema、种子或既有门控阈值。新增混合臂必须单独标记，不能与 E-seed 或纯 LLM 臂直接混写。
- 旧行为：`run_llm_episode` 在每个未被 harness 强制/规则接管的决策上调用 LLM。延迟与调用次数随整局原子动作数线性增长；没有可复用 PPO 执行器来承担战斗内与低层动作。
- 改动：
  - 新增 `src.spire_rsi.llm.macro`：`ActionExecutor` 协议、`SpireNetExecutor` 和 `MacroPolicy`。执行器包装 `SpireNetBaseline.create_engine()`，对每步公开帧选择最高概率合法动作；`MacroPolicy.from_csv()` 解析 LLM 决策类型，提供 `should_call_llm()` 与元数据。
  - `run_llm_episode` 增加 `macro` 参数，新增 `macro_llm_decisions`、`executor_proposals`、`executor_decisions`、`executor_seconds` 计数与 `executor_seconds` 计时；混合臂记录 `policy.kind=llm_macro_hybrid`、`decision_source=macro_executor`，不把执行器动作计为 LLM 动作。
  - 为保持 SpireNet `AdvisorEngine` 的逐步历史一致，执行器在每一步生成提案；只有未被 harness 接管且 `MacroPolicy` 选中的决策类型才实际调用 LLM，其余直接执行该提案。`prev_action` 使用实际执行动作回传。
  - `scripts/eval_llm_val.py` 新增 `--macro-executor {none,spirenet}` 和 `--macro-llm-kinds`；每线程懒构造 SpireNet baseline，输出目录、宏观元数据和续跑兼容性检查会区分混合臂与普通 LLM 臂。当前默认 LLM 决策类型为 `CARD_REWARD,EVENT,SHOP,REST`；纯 LLM 评测默认仍为 `--macro-executor none`。
  - 新增 `tests/test_llm_macro.py`，覆盖策略类型过滤、最高概率合法动作选择、非法行校验和元数据。
- 预期作用：把 LLM 调用从“每个原子动作”降到“少数战略选择”。战斗内出牌、地图移动和大部分低层动作由本地 SpireNet 执行器承担；LLM 保留牌组奖励、事件、商店和休息点决策。该混合臂观察到的提速只能归因于执行器与调度，不能归因于语言侧 harness 规则或提示词。
- 控制变量：LLM 仍为同一冻结 `deepseek-v4.1-flash`，温度 0.0、`xhigh/8192/180`；公开观测与动作 schema 不变；seed 2000 与 E-seed 单种子对照只用于验证调度路径与成本，不作为胜率或晋级证据。SpireNet 是额外执行器，因此混合臂是独立架构，不是公平的纯 LLM 对照。
- 验收与结果：全量 pytest `709 passed`（`PYTHONPATH=src`），Ruff `All checks passed!`。seed 2000 混合臂烟测完成：388 决策中 LLM 实际 40 次（另 1 次修复请求，共 41 个请求），执行器提案 388 次、执行 348 次；`avg_llm_seconds=10.602`、`executor_seconds=37.884`、`wall_seconds=477.838`，结果 `LOSS`、floor 25。同 seed E-seed 为 299 决策/306 请求/3,297.403 秒/floor 25；该单种子墙钟约下降 85.5%，请求约下降 86.6%，floor 持平。日志与摘要路径为 `artifacts/llm-eval/m2-06-spirenet-macro-smoke-seed2000/`。
- 决定：该方向因违背层级设计理念被撤回，不作为主方案，也不进入后续旗舰对照；已实现的调度与烟测仅保留为成本基线。新的方向是先明确“LLM 战略层 + 独立低层自动化层”的职责、契约与触发机制，再决定实现。保持自动化暂停，不重启长任务。
- 关联：M2-05、M3-02、M3-04、`src/spire_rsi/llm/macro.py`、`src/spire_rsi/llm/spire_episode.py`、`scripts/eval_llm_val.py`、`tests/test_llm_macro.py`、`artifacts/llm-eval/m2-06-spirenet-macro-smoke-seed2000/`。

## ADAPT-017 实现 H 组：LLM 战略层 + 显式策略网格

- 日期：2026-12-28
- 触发证据：用户否决 ADAPT-016 的 SpireNet 原子执行方向，要求“LLM 负责流派/卡组/路线/资源等关键决策，低层自动化执行日常动作”；随后确认方案并命令“按照这种方式执行”。原 E-seed 30 局平均 143.7 次调用/局、墙钟 1,630 秒/局，说明逐原子调用不可持续。
- 影响层：H 组的战略运行时、低层执行器、评测 CLI 与计划契约；不改变冻结 LLM、temperature=0.0、reasoning effort=xhigh、公开观测和原有运动产物。H 与 E 分开统计。
- 旧行为：E-seed 每个原子动作调用 LLM；ADAPT-016 的 SpireNet 执行器会把 LLM 置于逐动作审批位置；两者都不符合“LLM 战略、自动化执行”的分层目标。计划草案尚未落地。
- 改动：
  - `run_plan.py`：新增 `ArchetypePlan/DeckPlan/RoutePlan/ResourcePlan/CombatStancePlan/ReviewPlan/RunPlan`，schema `run-plan-v1`；严格校验未知字段、角色、风险/姿态/药水/稀有度枚举；`merge_plan` 只在实际可执行字段变化时递增 revision。
  - `policy_grid.py`：新增版本 `policy-grid-v0.1` 的显式规则网格；读取公开帧与卡牌元数据，对战斗、地图、卡牌奖励、商店、事件、休息、宝藏与卡牌选择打分；输出动作、得分差、置信度、网格单元、是否高影响分叉；不读取 SpireNet 任何输出。
  - `strategy.py`：新增 `StrategicPolicy`，只读公开观测；强制触发（run_start/act_transition/plan_infeasible/high_impact_fork）与条件触发（low_confidence/resource_threshold）；每局硬上限 12、强制预留 3；LLM 输出增量 JSON，经校验后合并，失败时保留旧计划并记录 outcome。
  - `spire_episode.py`：接入 `strategic.choose()`；常规动作来源记为 `policy_grid`，日志记录 `plan_revision`、`strategy_call`、网格得分与置信度；摘要增加 strategy 报告；修复 grid-only 无请求时的平均 LLM 计时除零。
  - `eval_llm_val.py`：增加 `--strategy-mode {none,grid,llm}`、`--strategy-max-calls`、`--strategy-fixed-plan`、`--strategy-low-confidence`、`--strategy-reserve`；按策略模式、初始计划哈希和调用上限做续跑兼容性检查。
  - `tests/test_llm_strategy.py`：新增 8 项测试，覆盖计划部分合并/无变化不升版、非法字段/角色、地图偏好、斩杀选择、卡牌奖励角色匹配、战略计划更新与预算上限、grid 模式零 LLM 调用、稳定计划哈希。
- 预期作用：日常战斗与常规奖励由本地网格快速完成；LLM 只在少数战略触发点更新计划；用 `plan_revision`、调用结果、网格置信度与计划遵循情况验证“战略是否真的被执行”，而不是只看最终胜负。
- 控制变量：同一模型 `deepseek-v4.1-flash`、temperature=0.0、reasoning effort=xhigh、max_tokens=8192、timeout=180；H 评测种子、角色、难度与 E/A0 对照一致；SpireNet 不在 H 决策链中，只继续作为 A 组外部上界。
- 验收与结果：
  - 全量 `PYTHONPATH=src python -m pytest --disable-warnings`：`717 passed`，退出码 0；目标文件 Ruff `All checks passed!`。
  - 网格烟测 seed 2000：66 决策、0 LLM 请求、0 token、墙钟 1.927 秒，`LOSS`、floor 5。
  - 首次 H LLM 烟测因网关凭据缺失返回 HTTP 401；通过仓库 wrapper 加载本机 DSH 凭据后，模型实际返回 2,994–3,052 token。首次有效回复因把具体牌名 “bash” 放入 `deck.upgrade_order` 被校验器拒绝，`plan_revision=0`；随后在 system prompt 明确 deck 四个列表只能使用角色词，重跑后 `call_outcomes={"changed": 1}`，计划 `revision 0→1`。
  - 最终 H LLM 烟测 seed 2000（max calls=4、max decisions=120）：66 决策、1 次战略调用、2,994 token、平均 LLM 11.353 秒、墙钟 13.203 秒，`LOSS`、floor 5；`strategy_invalid_calls=0`。该单种子只验证调用链和成本，不作 30 种子质量结论。
- 决定：保留 H v0.1 实现；不启动 30 种子长任务，按下一轮用户指示执行 A0/A1/H 正式对照。反馈层沿用已有 `StagnationTracker`/`AdaptationJournal`（3 轮无进展评审、5 轮强制评审）；H 第一版为显式规则/手工权重，自动调权重和自动策略插件尚未实现，须在后续迭代中接入并记录。
- 关联：M3-04、`docs/STRATEGY-AUTOMATION-PLAN.md`、`src/spire_rsi/llm/run_plan.py`、`src/spire_rsi/llm/policy_grid.py`、`src/spire_rsi/llm/strategy.py`、`src/spire_rsi/llm/spire_episode.py`、`scripts/eval_llm_val.py`、`tests/test_llm_strategy.py`、`artifacts/llm-eval/smoke-h-grid-20261228/`、`artifacts/llm-eval/smoke-h-llm-20261228b/`、`artifacts/llm-eval/smoke-h-llm-20261228c/`。

## ADAPT-018 用 SpireNet 离线教师加速策略网格 v0.2：去泄漏、静态先验与结果

- 日期：2026-12-28
- 触发证据：用户要求“先基于 SpireNet 等其他信息优化 policy-grid-v0.1，不然网格优化的太慢，我需要先看到网格的作用”，同时要求反馈修改机制长期存在、所有调整记录在案。此前 H v0.1 网格在 meta-val30 为 0 胜，且旧 teacher 数据误用 meta-val 种子造成泄漏。
- 影响层：低层策略网格（特征、卡牌/战斗启发式、可选静态模型）、teacher 数据采集/合并/训练脚本、评测口径与文档记录；不改变“LLM 战略层 → RunPlan → 网格 → 原子动作”的层级，不把 SpireNet 放回运行时执行链。
- 旧行为：`policy-grid-v0.1` 只用手工规则；未区分干净/教师辅助口径；旧 teacher 训练数据（`teacher-combat-train5.npz`、`teacher-reward-train5*.npz` 与由此训练的 linear/MLP）使用 meta-val 种子 2000–2004，已经污染，全部标记 invalid。
- 改动：
  - 数据去泄漏：`scripts/collect_teacher_combat.py` 强制只接受 meta-train 种子；`train_combat_mlp.py` 训练/验证种子严格分离且只允许 meta-train；合并前按最大动作宽度零填充，避免不同 shard 宽度导致失败。新采集 meta-train：seeds 1000–1014 训练、1015/1020–1023 验证，共 9,544 个 COMBAT 决策（训练 6,835、验证 2,709）；meta-val、test 不参与训练。
  - 归一化修正：MLP 输入的 mean/std 只统计被 mask 的合法动作，避免补位零值污染；目标测试覆盖。
  - teacher-assisted 模型：新增/保留可选静态 MLP，只用于 COMBAT/CARD_REWARD 的动作打分，可配置 `SPIRE_GRID_COMBAT_MODEL`、`SPIRE_GRID_COMBAT_BLEND`、`SPIRE_GRID_REWARD_MODEL`、`SPIRE_GRID_REWARD_BLEND`；运行时仍不调用 SpireNet、不读取其在线概率/value。
  - 静态先验显式化：网格的启发式评分一直读取 SpireNet 的 `removal-ratings.json`，因此 v0.2 明确将默认网格标为 **teacher-assisted**；新增 `SPIRE_GRID_STATIC_RATINGS=0` 可关闭该表，另需不加载模型才构成 clean A0/H。ADAPT-017 中“完全不读取 SpireNet 任何输出”的表述按此口径修正为“不读取在线输出；v0.2 默认读取静态卡表”。
  - 网格启发式调整：触发型 Enrage 单独识别并计入威胁，Fight Me 给出掉血/给敌方力量惩罚，卡牌奖励按先选牌后药水排序，Neow 选项词边界匹配，移除硬性 deck≥20 跳过改为软压力；通过 meta-train holdout 选出的防御/节奏参数为 `SPIRE_GRID_BLOCK_WEIGHT=1.4`、`SPIRE_GRID_DEFENSIVE_MULT=1.2`、`SPIRE_GRID_TEMPO_BONUS=6`。所有参数可追溯，不依赖隐藏运行时状态。
  - 版本与测试：`GRID_VERSION` 保持 `policy-grid-v0.2`；新增静态卡表开关测试，战略测试 10 项通过；全量 pytest 719 passed。
- 预期作用：用 SpireNet 离线数据提供稳定先手，降低网格对纯权重的盲搜需求；同时让教师辅助结果和干净对照可以分开报告，避免把 teacher 信息当作 clean H 的收益。
- 控制变量：模型/网关、temperature=0.0、reasoning effort=xhigh、max_tokens=8192、timeout=180、角色 IRONCLAD、A10、固定计划 `route-low-avoid-elite.json`（哈希 `38a25ed...7a3e`）保持一致；meta-train seeds1030–1049 仅用于调参选择，meta-val seeds2000–2029 只做确认，test3000–3029 未动。
- 验收与结果（全部 meta-val30，指标为平均 furthest_floor / 胜场）：
  - **A0-teacher-assisted 启发式（当前默认）**：10.6333 / 0 胜，平均墙钟 4.25 秒/局；关闭环境变量、直接使用仓库默认值复测 `grid-v15-default-final-val30` 结果一致。相比上一可比较网格最佳 10.1 提高 +0.5333，相比 v13 默认 9.0667 提高 +1.5666。
  - **A0-clean（关闭静态卡表、无模型）**：10.1333 / 0 胜，平均墙钟 2.80 秒/局；说明静态先验贡献约 +0.5 floor。
  - **Teacher-assisted 干净 MLP（meta-train 训练）**：`combat-mlp-clean-v1` 纯模型 10.1667 / 0 胜（4.38 秒）；`regularized` 纯模型 10.5667 / 0 胜（3.77 秒）；`regularized` blend=1.0 9.9333 / 0 胜（3.68 秒）。均未超过默认启发式 10.6333，因此不作为默认。
  - meta-train holdout seeds1030–1049 的选择结果：启发式 11.55；blend .25=11.15；blend .5=10.95；blend 1.0=11.7（被 holdout 选中后 meta-val 失败）；卡牌效用全量降权 10.9；定向惩罚 11.2；正效用加成 11.2。上述卡牌规则试验均回退，不保留隐藏改动。
  - 系列结果仍为 0 胜；当前与 SpireNet greedy 3/3 胜的差距没有缩小到胜场层面。
- 决定：保留 `policy-grid-v0.2` 的 teacher-assisted 启发式为当前工作默认（带静态 SpireNet 卡表，模型默认关闭）；干净结果必须设置 `SPIRE_GRID_STATIC_RATINGS=0` 且不加载模型后单独报告。拒绝把干净 MLP 或任何 blend 作为默认，不把 teacher 结果混入 clean H/A0。已触发反馈评审（多轮无进展）：下一轮必须改变能力层次（例如更强的状态特征/模型容量、带学习价值函数的低层搜索或自博弈迭代），不再继续盲扫同一组启发式权重；所有后续试验仍按本日志记录。
- 关联：M3-04/R4 策略网格线、`src/spire_rsi/llm/policy_grid.py`、`scripts/collect_teacher_combat.py`、`scripts/merge_teacher_datasets.py`、`scripts/train_combat_mlp.py`、`scripts/eval_llm_val.py`、`tests/test_llm_strategy.py`、`docs/STRATEGY-AUTOMATION-PLAN.md`、`docs/LLM-RSI-Research-Plan.md`、`artifacts/llm-eval/grid-v15-heuristic-val30/`、`grid-v15-default-final-val30/`、`grid-v15-clean-static-off-val30/`、`grid-v15-clean-regularized-pure-val30/`、`tune-cardutil2-mt/`、`tune-cardbonus-mt/`、`teacher-combat-clean*.npz`。

## ADAPT-019 能力升级探索：状态特征、学习价值函数与 DAgger 迭代

- 日期：2026-12-29
- 触发证据：ADAPT-018 的多轮无进展评审要求停止同一组启发式权重盲扫，转向能力层升级；用户明确要求“更强的状态特征或模型容量、带学习价值函数的低层搜索，或基于 meta-train 的自博弈迭代，往这方面探索试试”。
- 影响层：低层策略网格的输入特征、教师数据采集/合并、离线模型训练、离线价值模型与 DAgger 数据采集脚本；不改变“LLM 战略层 → RunPlan → 网格 → 原子动作”的层级，也不在运行时调用 SpireNet。
- 旧行为：v0.2 网格只有动作级特征与组上下文特征；没有状态级战斗特征；没有状态价值模型；没有用当前网格策略状态分布做迭代的数据采集。
- 改动：
  - `policy_grid.py` 新增 40 维状态特征 `_COMBAT_STATE_FEATURES`/`combat_state_features()`，覆盖 HP/格挡/能量/来袭伤害/斩杀、双方关键 Power、敌人数与血线、手牌构成与费用、抽弃消耗牌堆、可用格挡、敌方成长与 Enrage 威胁等。运行时模型布局为 `dense49 + state40 + context57 + card_buckets128 = 274`；仅状态为 217，仅上下文为 234。`train_combat_mlp.py` 增加 `--state-features {none,v1}`，并写入 `state_features` 元数据；`merge_teacher_datasets.py` 开始保留 `value/pwin/state` 数组。
  - 用 meta-train 种子重新采集带状态标签：seeds1000–1014 训练、1015/1020–1023 验证，共 9,544 个 COMBAT 决策；`pwin` 均值 0.9348、`value` 均值 0.9857（教师很强，标签高度偏正）。
  - 训练两个状态模型：`combat-mlp-clean-state-v1.json`（仅状态，h256/128，val_acc .5567）与 `combat-mlp-clean-state-context-v1.json`（状态+上下文，h384/192，val_acc .5600）；对照为上下文模型 .5556、regularized v1 .5489。
  - 新增 `scripts/train_state_value.py`：用 40 维状态预测教师 `pwin`，meta-train 训练/验证；`state-value-clean-v1.json` val_loss .1876、val_mae .0361、val_corr .5580。该价值模型尚未接入低层搜索；当前 host 没有状态 clone/snapshot，直接做 afterstate 搜索需要重放，因此先作为可复用的状态价值头保留。
  - 新增 `scripts/collect_dagger_combat.py`：网格策略执行全部动作，只在 COMBAT 决策处查询教师标签，保存当前策略访问到的状态、教师动作/概率、`pwin/value/state`；可指定固定计划。第一轮 seeds1000–1009 采到 713 个决策（每局 52–148 步，当前策略早期死亡），第二轮 seeds1010–1014 采到 406 个决策；两轮均合并进教师数据重新训练：第一轮模型 `combat-mlp-clean-state-context-dagger-v1.json`（val_acc .5615，meta-train holdout floor 11.75），第二轮模型 `combat-mlp-clean-state-context-dagger2-v1.json`（val_acc .5556，meta-train holdout floor 11.60，低于第一轮，停止继续迭代，未跑 meta-val）。
  - 新增 `scripts/paired_floor_stats.py`：网格臂没有 LLM 请求分母，不能直接走 frozen-LLM gate；该脚本复用同一 bootstrap/sign-flip 参数，报告配对 floor 差值、95% CI、p 值及成本/非法率，明确是网格臂专用统计，不改原 gate 口径。
  - 新增/补充 `tests/test_llm_strategy.py`：状态特征长度、命名与有限性；目标文件 11 passed；全量 pytest 720 项、0 失败/0 错误，退出码 0。
- 预期作用：状态特征与更大模型提供更丰富的局面表达；价值头为后续风险门控/搜索提供可学习信号；DAgger 让训练数据覆盖当前网格策略真正访问到的状态，而不是只覆盖教师轨迹。
- 控制变量：同一 `deepseek-v4.1-flash`、temperature=0.0、xhigh/8192/180；IRONCLAD/Standard/A10；meta-train holdout seeds1030–1049 仅用于选择，meta-val seeds2000–2029 只做最终确认，test3000–3029 未动。教师数据、静态卡表和蒸馏模型均为 teacher-assisted；clean 对照仍要求 `SPIRE_GRID_STATIC_RATINGS=0` 且不加载模型。
- 验收与结果（meta-train holdout 20 种子，平均 furthest_floor / 胜场）：
  - clean 无模型启发式：11.00 / 0 胜。
  - 状态+上下文纯模型：11.00 / 0 胜；blend .5：11.20 / 0 胜；blend 1.0：11.65 / 0 胜。
  - 上下文纯模型：10.65 / 0 胜；宽模型：10.90 / 0 胜（均未超过 clean 启发式）。
  - DAgger 第一轮纯模型：11.75 / 0 胜；blend .5：10.90 / 0 胜。
  - DAgger 第二轮纯模型：11.60 / 0 胜；低于第一轮，未进入 meta-val。
- meta-val30 最终确认（平均 floor / 胜场 / 平均墙钟）：
  - 状态+上下文 blend1.0：10.0667 / 0 胜 / 2.750 秒；低于 clean 启发式 10.1333，拒绝作为默认。
  - DAgger 第一轮纯模型：12.0667 / 0 胜 / 3.014 秒；相对 teacher-assisted 默认启发式 10.6333，配对差值 +1.4333，bootstrap 95% CI [0.2667, 2.7333]，sign-flip p=0.0349；相对 clean 静态关闭启发式 10.1333，差值 +1.9333，CI [0.7000, 3.2667]，p=0.0045。该结果仍是 teacher-assisted 蒸馏，且 0 胜；若把本轮两个 meta-val 候选都计入 Holm 家族，p≈0.0698，不能宣告过正式晋级门槛。
- 决定：保留状态特征、价值模型和 DAgger 采集实现；DAgger 第一轮模型作为“候选”记录，不替换默认 teacher-assisted 启发式，也不混入 clean H/A0。当前仍未达到 SpireNet 的胜场上界；下一步应把状态价值头接入可重放的低层搜索，或继续 DAgger 迭代并在 meta-train holdout 上先筛。所有试验、回退和失败结果均在此记录。
- 关联：M3-04/R4、`src/spire_rsi/llm/policy_grid.py`、`scripts/train_combat_mlp.py`、`scripts/merge_teacher_datasets.py`、`scripts/collect_dagger_combat.py`、`scripts/train_state_value.py`、`scripts/paired_floor_stats.py`、`tests/test_llm_strategy.py`、`artifacts/llm-eval/teacher-combat-state*.npz`、`combat-mlp-clean-state*.json`、`state-value-clean-v1.json`、`dagger-combat-*.npz`、`tune-state-context-*`、`state-context-blend10-val30/`、`state-context-dagger-blend10-val30/`。

## ADAPT-020 学习价值头接入确定性重放浅层搜索

- 日期：2026-12-29
- 触发证据：ADAPT-019 已训练出 `state-value-clean-v1.json`，但价值头尚未接入低层决策；用户要求继续下一步，探索带学习价值函数的低层搜索。
- 影响层：COMBAT 决策的候选重排/重放搜索；LLM 战略层、RunPlan、非战斗网格与运行时 SpireNet 调用均不变。搜索默认关闭，不改变当前默认策略。
- 旧行为：`PolicyGrid.select()` 只返回单个动作和分数；状态价值头不参与动作选择。
- 改动：
  - `GridDecision` 新增 `alternatives`，按分数降序保留 `(动作索引, 分数, 理由)`；默认决策仍取原首选，不改变未启用搜索时的行为。
  - 新增 `src/spire_rsi/llm/value_search.py`：`StateValueModel` 加载 `state-value-v1` 并预测状态胜率；`ReplayValueSearch` 在当前 host 不支持快照的约束下，用确定性重置 + 前缀动作重放候选 afterstate，校验 `step_id`，对 top-k 候选应用动作并可做短 rollout，再用价值头评分；终局直接按胜负返回 0/1，离开战斗用保守的 HP 生存分数。
  - `run_llm_episode` 仅在 `SPIRE_GRID_VALUE_SEARCH=1` 且存在战略计划时启用搜索；可通过 `SPIRE_GRID_VALUE_SEARCH_TOP_K`、`..._MAX_DECISIONS`、`..._MARGIN`、`..._MIN_GAIN`、`..._ROLLOUT` 配置。搜索 trace 写入逐决策日志，汇总写入 episode summary。
  - 增加 `min_value_gain`（默认 0.02）门控：替代动作必须比网格首选高出该价值差才允许改写，避免价值头噪声造成无意义抖动。`scripts/eval_llm_val.py` 新增 `--seeds`，只接受所选非密封 split 内的显式种子。
  - 测试补充：网格 alternatives 排序、价值模型加载/预测、重放搜索 tie 时保留网格动作；`tests/test_llm_strategy.py` 13 passed；全量 pytest 722 passed（`artifacts/llm-eval/pytest-adapt020.log`，退出码 0）。
- 预期作用：只对低 margin 的战斗决策做浅层 lookahead，若价值头能区分 afterstate，则在不调用 LLM/SpireNet 的前提下改善原子动作质量。
- 控制变量：同一 teacher-assisted 默认网格、IRONCLAD/Standard/A10、meta-train holdout seeds1030–1034；价值头只用 meta-train 训练；meta-val/test 未使用；搜索启用时仍不读取 SpireNet 在线概率/value。
- 验收与结果（meta-train holdout 5 种子，平均 furthest_floor / 胜场 / 平均墙钟）：
  - 基线默认网格：12.4 / 0 胜 / 2.1416 秒。
  - 未加价值差门控的搜索（top2、max8、rollout1）：10.2 / 0 胜 / 5.1848 秒；1033 从 12 降到 7、1034 从 12 降到 6，搜索在 5 个决策上改写首选，说明价值头小差异不可靠。
  - 加 `min_value_gain=0.02` 且 rollout2：12.4 / 0 胜 / 5.2792 秒；逐种子 floor 与基线一致，仅 2 个决策改写首选，未产生收益；墙钟约为基线 2.46 倍。
  - 单种子 smoke（seed1000）搜索 4 次、0 replay mismatch/error，验证了前缀重放与 step_id 校验可运行。
- 决定：保留实现和负结果记录，搜索保持默认关闭，不进入 meta-val，不替换默认网格。当前价值头仅用当前状态 pwin 标签训练，缺少 afterstate 标签且预测偏正；下一步应先改价值标签/特征或只在高影响节点（斩杀、致死来袭、关键资源）启用，再重新在 meta-train holdout 筛选。
- 关联：M3-04/R4、`src/spire_rsi/llm/value_search.py`、`src/spire_rsi/llm/policy_grid.py`、`src/spire_rsi/llm/spire_episode.py`、`scripts/eval_llm_val.py`、`tests/test_llm_strategy.py`、`artifacts/llm-eval/value-search-smoke/`、`value-search-holdout1030-1034/`、`value-search-g02-r2-holdout1030-1034/`。

## ADAPT-021 扩大价值头容量仍未改善搜索

- 日期：2026-12-29
- 触发证据：ADAPT-020 的价值头 val_corr 仅 .5580，搜索在 5 种子 holdout 无收益；先验证“容量不足”是否是主因，而不是继续改搜索参数。
- 影响层：状态价值头容量与训练超参数；搜索仍为实验开关，默认关闭，不改 LLM 战略层、网格默认权重或运行时 SpireNet 调用。
- 旧行为：`state-value-clean-v1.json` 为 h128/64、dropout .1、200 epochs，val_loss .1876、val_mae .0361、val_corr .5580。
- 改动：同一 meta-train 数据（9,544 个 COMBAT 决策，训练 1000–1014、验证 1015/1020–1023）训练 `state-value-clean-v2.json`，h256/128、dropout .2、300 epochs、seed7；不改变输入 40 维状态特征和标签 pwin。
- 预期作用：若价值头欠拟合，扩大容量应提高验证相关性，并让搜索候选的价值差更可靠。
- 控制变量：数据、标签、归一化、搜索参数（top2、max8、margin2.0、rollout2、min_value_gain .02）与 holdout seeds1030–1034 均不变；meta-val/test 未使用。
- 验收与结果：v2 val_loss .1864、val_mae .0347、val_corr .5838，较 v1 略有改善；但同一 holdout 搜索仍为 12.4 / 0 胜 / 5.067 秒，逐种子 floor 与基线一致，仅 2 个决策改写首选，且都发生在离开战斗后的 `post_combat` 分数上，未产生收益。
- 决定：保留 v2 产物作为后续候选，不设为搜索默认模型（搜索本身仍默认关闭），不进入 meta-val。容量不是当前瓶颈的主因；下一步应改 afterstate 价值标签/特征或把搜索限制在真正高影响的战斗节点。
- 关联：ADAPT-020、`scripts/train_state_value.py`、`state-value-clean-v2.json`、`train-state-value-v2.log`、`artifacts/llm-eval/value-search-v2-g02-r2-holdout1030-1034/`。

## ADAPT-022 v0.2 四循环 Harness 一次性落地

- 日期：2026-12-29
- 触发证据：用户要求“一次性落地实现”v0.2 架构；此前 ADAPT-019/020/021 已证明仅靠手工网格权重、状态特征或扩大价值头容量不足以形成可复用的自我改进闭环，且用户明确要求框架必须具备反馈修改机制并记录所有调整。
- 影响层：LLM 战略层输入契约、低层策略接口与路由、记忆与技能检索、离线反馈/进化、实体特征编码与离线采集/训练入口；不改变 SpireNet 外部上界角色，不恢复 SpireNet 原子执行器，不改变默认启发式动作选择，也不改变 meta-val/test 种子隔离。
- 旧行为：`StrategicPolicy` 直接调用 `PolicyGrid.select`；`_user_message` 只带当前计划、最近 3 次战略调用和公开观测；没有受限记忆、技能库、`StrategicPacket`、策略路由或离线候选/归因器；网格只支持 177 维基础战斗特征，实体身份只在稀疏卡桶中弱表达。
- 改动：
  - 新增 `src/spire_rsi/llm/policy_contract.py`：`LowLevelPolicy` 协议、`PolicyContext`/`PolicyBudget`/`RouteContext`、`RouteRule`、`PolicyRouter` 与 `HeuristicGrid` 适配器；默认路由仍指向原启发式网格。
  - 新增 `src/spire_rsi/llm/memory.py`：`MemoryStore` 区分 `candidate` 与 `active`，在线只允许 `propose`，离线 `promote` 才可进入检索；支持按 act/archetype/trigger/tag/置信度/时效评分，带字符预算和 `retire`。
  - 新增 `src/spire_rsi/llm/skills.py`：版本化技能卡、前置条件、`apply`、启停与可用性检索；在线只读，注册/晋级归离线。
  - 新增 `src/spire_rsi/llm/strategic_packet.py`：`StrategicPacket`/`StrategicPacketBuilder` 与 `ExecutionReport`；慢循环输入改为压缩包，观测截断、记忆有界，不再传最近 3 次战略调用 transcript。
  - 新增 `src/spire_rsi/llm/evolve.py`：`DemoBank`、`FailureCase`、`HarnessCandidate`、`HarnessEvolver`；失败聚类→归因→候选补丁→接受性评估，`evaluate` 只按外部 gate 结果 promote/reject。
  - 新增 `src/spire_rsi/llm/entity_features.py`：`entity-hash-v1` 64 维确定性实体哈希，覆盖手牌/牌堆/弃牌/遗物/敌人模型/能力/药水，按区域加权并 L2 归一化；`PolicyGrid` 在模型声明该版本时把实体块插在 context 之后、卡牌桶之前。
  - 修改 `src/spire_rsi/llm/strategy.py`：接入 `MemoryStore`、`SkillLibrary`、`PolicyRouter` 与 `StrategicPacketBuilder`；在线响应可带 `memory_candidates`，只写为 candidate；报告增加执行计数、路由、记忆、技能与最后 packet。
  - 修改 `scripts/collect_teacher_combat.py` 与 `scripts/train_combat_mlp.py`：增加 `--entity-features entity-hash-v1` 采集/训练入口；新模型写 `entity_features` 字段，旧模型路径不变。
  - 新增 `scripts/feedback_evolve.py`：把离线失败报告转为带归因的候选 JSON，输出 `gate=not_run`，不自动晋级。
- 预期作用：把“在线慢循环的上下文”和“离线反馈修改”从提示词工程变成可版本化构件；让低层策略可替换、可路由，让记忆/技能必须经过证据门控，让实体身份成为可训练特征，并用失败归因定位下一步应改战略、计划、触发、执行、记忆、技能还是特征。
- 控制变量：默认低层动作仍由 `HeuristicGrid` 选择，默认不启用实体模型、技能、记忆提升或离线候选晋级；默认启发式仍读取 SpireNet 静态 `removal-ratings.json`，因此继续按 teacher-assisted 报告，clean H/A0 仍需 `SPIRE_GRID_STATIC_RATINGS=0` 且不加载蒸馏模型；LLM 慢循环 prompt 结构变化作为本轮行为变化单独记录；训练/选择仍只用 meta-train，meta-val 只做最终筛选，test 保持密封。
- 验收与结果：新增 `tests/test_v02_architecture.py` 与 `tests/test_llm_strategy.py` 集成用例；`python -m pytest -o addopts= -q --disable-warnings` 为 `731 passed in 4.15s`，退出码 0，日志 `artifacts/llm-eval/pytest-adapt022.log`；目标文件 Ruff 为 `All checks passed!`；`scripts/feedback_evolve.py` 用 1 条 LOSS/1 次 fallback 的合成报告烟测退出码 0，输出 `failures=1 clusters=1 candidates=1`，归因 `execution -> low_level_policy`，`gate=not_run`。本轮未启动 30 种子正式评测，未训练新实体模型，未把任何新模块设为默认策略。
- 决定：保留全部实现，作为 v0.2 基础设施；下一步先在 meta-train holdout 做实体特征/路由/记忆消融，再决定是否接入默认；所有后续门控、回退和失败结果继续在此登记。
- 关联：`docs/STRATEGY-AUTOMATION-PLAN.md`、`docs/PROGRESS.md`、`docs/TASKS.md`、`docs/LLM-RSI-Research-Plan.md`、`src/spire_rsi/llm/policy_contract.py`、`memory.py`、`skills.py`、`strategic_packet.py`、`evolve.py`、`entity_features.py`、`strategy.py`、`policy_grid.py`、`scripts/collect_teacher_combat.py`、`scripts/train_combat_mlp.py`、`scripts/feedback_evolve.py`、`tests/test_v02_architecture.py`、`tests/test_llm_strategy.py`。

## ADAPT-023 实体身份特征在 meta-train holdout 的消融

- 日期：2026-12-29
- 触发证据：ADAPT-022 的下一步要求在 meta-train holdout seeds1030–1049 做实体特征/路由/记忆消融；`entity-hash-v1` 此前只通过单元测试，尚未验证是否能改善实际对局。
- 影响层：COMBAT 低层模型的特征输入与离线训练/评测；不改 LLM 战略层、RunPlan、路由默认、记忆默认、运行时 SpireNet 调用或种子隔离。
- 旧行为：`entity-hash-v1` 默认关闭；COMBAT 模型只用基础 177 维特征，可选 state 40/context 57；没有实体特征的 holdout 对局结果。
- 改动：
  - 用 `collect_teacher_combat.py --entity-features entity-hash-v1` 在 meta-train seeds 1000–1014、1015、1020–1023 重新采集 9,544 个 COMBAT 决策（与 ADAPT-019 同种子、同教师；新增 entity 64 维与 state 40 维），产物 `teacher-combat-entity-all.npz`。
  - 用同一训练/验证划分训练四个模型：state（w217, val_acc .5378）、state+entity（w281, .5556）、state+context（w274, .5548）、state+context+entity（w338, .5511）；均为 teacher-assisted 蒸馏，未使用 meta-val/test。
  - 在 seeds1030–1049 上以 `SPIRE_GRID_STATIC_RATINGS=0`、`SPIRE_GRID_COMBAT_BLEND=1.0` 评测五个臂，均为 20 局完成、0 错误、0 胜。
- 预期作用：验证实体身份（遗物/卡牌/敌人等）是否带来超出 state/context 的可泛化收益；若没有，不把 entity 模型设为默认。
- 控制变量：同一 IRONCLAD/Standard/A10、固定计划 `route-low-avoid-elite.json`、同一种子集、同教师数据；clean 臂关闭静态卡表且不加载模型；蒸馏臂只用于 teacher-assisted 对照；meta-val/test 未用。
- 验收与结果：
  - 数据：`teacher-combat-entity-all.npz` 含 9,544 个 COMBAT 决策，entity 64 维、state 40 维。
  - 训练验证 top1：state .5378；state+entity .5556；state+context .5548；state+context+entity .5511。
  - holdout 平均 `furthest_floor` / 胜场：clean 11.00/0；state 11.60/0；state+entity 11.75/0；state+context 11.25/0；state+context+entity 11.60/0。
  - 配对：state → state+entity +0.15，95% CI [-0.40,0.65]，p=.7130；state+context → +entity +0.35，CI [-0.10,0.90]，p=.3224；clean → state+entity +0.75，CI [-0.05,1.80]，p=.1821。
  - 平均墙钟：clean 2.7388s；state 3.0006s；state+entity 2.9248s；state+context 2.8144s；state+context+entity 2.7922s。
- 决定：实体特征保留为可选特征/训练入口，不接入默认；本轮未达到提升门槛（无胜场、CI 跨 0、p>.05）。路由/记忆消融暂未启动：当前低层只有 `HeuristicGrid` 一个可比较实现，在线记忆也没有可复用的 active 记忆来源；需要先补第二策略/记忆注入接口，再跑同种子对照。下一步优先补这两项接口并做消融，再决定是否进入 30 种子 meta-val。
- 关联：ADAPT-022；`src/spire_rsi/llm/entity_features.py`、`policy_grid.py`、`scripts/collect_teacher_combat.py`、`train_combat_mlp.py`、`scripts/paired_floor_stats.py`；`artifacts/llm-eval/teacher-combat-entity-all.npz`、`combat-mlp-clean-state*.json`、`entity-holdout-*`。

## ADAPT-024 全决策类型低层策略与教师一致性诊断（目标 floor>30）

- 日期：2026-12-29
- 触发证据：用户要求把平均 `furthest_floor` 从当前约 11.6 提升到 30 以上，并要求仔细分析实现路径。现有 holdout20 全部在 Act 1 死亡，0 胜、最高 floor 17；需要先判断瓶颈在战略层、路由、战斗还是卡组构建，避免继续盲扫网格权重。
- 影响层：只做诊断与证据采集，不改默认策略、模型、计划、训练数据或种子隔离；诊断脚本为 `scripts/diagnose_grid_vs_teacher.py`，产物为 `artifacts/llm-eval/grid-vs-teacher-holdout5.jsonl` 与同名 `.log`。
- 旧行为：此前只知道整体 0 胜与平均 floor 低，没有按决策类型比较网格与 SpireNet 教师，也没有把死亡房间、卡牌奖励跳过率、战斗动作类型与教师差异量化。
- 诊断结果：
  - 5 个 holdout 种子（1030–1034）的教师对局中，网格与教师 top1 一致率：COMBAT 44.1%、CARD_REWARD 27.8%、SHOP 35.2%、CARD_SELECT 37.7%、MAP 76.7%、REST 87.0%、EVENT 71.0%、REWARD 78.4%、TREASURE 63.8%。瓶颈集中在战斗与卡牌/商店决策，路由与休息不是首要瓶颈。
  - 战斗动作类型：教师 Attack 1173、Skill 654、Power 172、END_TURN 406、Potion 60；网格 Attack 1578、Skill 530、Power 5、END_TURN 323、Potion 34。网格过度出攻击，严重少出 Power 与药水；教师选 Skill 而网格选 Attack 的分歧 351 次，教师选 Power 而网格选 Attack 的分歧 107 次。
  - 卡牌奖励：教师 151 次中跳过 65 次（43%），网格仅跳过 35 次（23%）；网格在教师跳过时仍常拿 Blood Wall、Taunt、Setup Strike、Unrelenting 等牌，而教师更常拿 Inflame、Shrug It Off、Feel No Pain、Havoc+ 等。表现为奖励选择缺少跳过纪律和牌组协同，容易稀释关键牌。
  - 死亡画像：holdout20 全部 Act 1，最终房间为 12 次 Elite、6 次 Monster、2 次 Boss；60% 死于精英，2 次 Boss 均以 3 HP 死亡。固定计划“避免精英”并未消除精英死亡，部分是被路径迫使（如 seed1030 在 floor12 只有弃药或进精英两个合法动作）。
- 预期作用：把“需要更强低层策略”从直觉变成可量化诊断，确定下一轮能力升级应优先覆盖战斗、卡牌奖励、商店和卡牌选择，而不是先做路由/记忆消融或继续手调启发式权重。
- 控制变量：IRONCLAD/Standard/A10；诊断只读取教师对局中的公开状态并比较动作，不把教师动作写入运行时执行链；meta-val/test 未参与训练或选型。教师为 SpireNet greedy，诊断结果只用于归因。
- 决定：下一步先做全决策类型教师轨迹采集与低层策略蒸馏/DAgger（teacher-assisted，单独标注），并以 holdout20 平均 floor 为筛选指标；分阶段目标为稳定过 Act 1（floor≥17）、稳定到 Act 2 后段（floor≥24）、平均>30。达到战斗/卡组瓶颈改善后，再恢复路由与精英取舍策略；clean H 仍需独立的自博弈/RL 路径，不能把教师蒸馏结果混入 clean。本轮未改默认实现。
- 关联：ADAPT-019/020/021/023；`scripts/diagnose_grid_vs_teacher.py`、`artifacts/llm-eval/grid-vs-teacher-holdout5.jsonl`、`entity-holdout-state-model/`、`docs/STRATEGY-AUTOMATION-PLAN.md`。

## ADAPT-025 全决策类型教师采集与低层候选模型落地

- 日期：2026-12-29
- 触发证据：ADAPT-024 诊断显示 COMBAT top1 一致率 44.1%、CARD_REWARD 27.8%、SHOP 35.2%，而现有网格在 holdout20 平均 floor 仅 11.6；用户要求按优先级开始实现，先补齐全决策类型教师数据与专用低层模型。
- 影响层：新增数据特征、采集、训练、运行时适配与测试；默认策略、模型选择门槛、种子隔离与 meta-val/test 未改变。
- 旧行为：教师数据只覆盖 COMBAT/CARD_REWARD；低层策略只有启发式网格；非战斗决策没有可训练的候选评分模型。
- 改动：
  - 新增 `decision-text-v1` 通用候选特征（256 维）：动作动词槽、语义类别、数值、卡牌 ID 桶、确定性文本 token 哈希桶；不读取网格评分或教师概率。
  - 新增 `scripts/collect_teacher_all.py`：按 meta-train 种子采集 COMBAT 使用 `combat-feature-v1`（177 维），其余类型使用 `decision-text-v1`；保存每类 NPZ、状态、可选实体特征、决策日志与元数据。
  - 新增 `scripts/train_low_level_policy.py`：按 kind 训练带掩码 softmax 的 MLP，支持状态/实体拼接、归一化、按验证集选 epoch，并保存模型版本 `low-level-policy-v1`。
  - 新增 `DistilledLowLevelPolicy` 与 `CandidateModel`：加载每类模型，缺模型或特征版本不匹配时回退到启发式网格；通过 `SPIRE_LOW_LEVEL_MODEL_DIR` 显式启用，默认仍为 `heuristic_grid`。
  - 新增 `tests/test_decision_features.py`：覆盖通用特征宽度/确定性/语义与卡牌桶、模型打分及回退行为。
- 预期作用：把低层学习从 COMBAT 单点扩展到全部决策类型，并为后续 DAgger/自博弈提供统一数据与推理接口；先以模型对教师 top1 一致率与 holdout20 floor 筛选，再决定是否替换默认低层策略。
- 控制变量：所有训练种子限定 meta-train；教师蒸馏结果单独标注为 teacher-assisted，不混入 clean H；`meta-val` 2000–2029 与 test 3000–3029 未参与训练或选型。
- 验收与结果：
  - 单种子采集 smoke：seed 1000，714 决策、9 类，终局 floor 49；3 种子 smoke（1001/1002）1009 决策、10 类。
  - COMBAT smoke 训练：1 个训练种子、1 个验证种子，20 epochs，val_acc 0.4837；CARD_REWARD smoke：val_acc 0.3000（仅 10 条验证决策，仅用于打通链路）。
  - 模型加载检查：`CandidateModel` 成功读取 COMBAT 模型，input=281（177+40+64），entity 版本为 `entity-hash-v1`。
  - 归一化兼容修复：`train_low_level_policy.py --normalize` 保存的是拼接后全输入（feature+state+entity）的 mean/std，而适配器原先只接受 feature_dim 长度；现已同时支持全输入归一化与旧版仅特征归一化，并让 `load_model_dir` 跳过不兼容 payload，避免全量训练后加载失败。
  - 运行时烟测暴露并修复奖励循环：`DistilledLowLevelPolicy` 在 `CARD_REWARD` 选 Skip 后，基础网格在 `REWARD` 仍反复选择 Card，导致单局 30000 决策未结束（floor 2）。新增跳过状态记录与 `_reward_after_card_skip`：跳过卡牌奖励后优先领取药水/遗物/金币，否则离开，避免重开同一卡牌奖励；对应测试覆盖 Skip→Potion→Proceed。
  - 修复后运行时烟测：`SPIRE_LOW_LEVEL_MODEL_DIR=artifacts/llm-eval/low-level-smoke-models`，seed 1030，`--strategy-mode grid` → 1 局完成、0 错误、77 决策、floor 8、2.23s（`artifacts/llm-eval/low-level-smoke-runtime-1030-v2/`）；该结果仅验证链路与循环修复，模型仅用 1 个训练种子，不作性能结论。
  - 全量测试：`python -m pytest -o addopts= -q --disable-warnings` → `736 passed in 5.25s`，退出码 0（`artifacts/llm-eval/pytest-adapt025-full-v3.log`）；目标文件 Ruff `All checks passed!`。
  - 全量采集完成：50 个 meta-train 种子（1000–1049）共 37,279 条决策，覆盖 10 类；`entity-hash-v1`，state_dim=40，entity_dim=64；产物 `artifacts/llm-eval/teacher-all-1000-1049/`，日志末行 `saved 37279 decisions across 10 kinds`。
  - 全量模型（200 epochs，hidden 64/32，`--normalize`，训练 1000–1029、验证 1030–1049）验证集 top1：COMBAT 0.5422（best_epoch=7，val_loss=1.5330）；CARD_REWARD 0.6250（best_epoch=8，val_loss=1.1088）；CARD_SELECT 0.4079；SHOP 0.4333；MAP 0.8721；REST 0.8601；EVENT 0.8801；REWARD 0.8034；TREASURE 1.0000；CRYSTAL 0.0000（仅 6 条验证决策）。模型目录 `artifacts/llm-eval/low-level-full-all-models/`。
  - holdout20（种子 1030–1049，`--strategy-mode grid`）实际 floor：基线启发式网格 11.6；仅 COMBAT 模型 11.0；仅 CARD_REWARD 模型 9.5；COMBAT+CARD_REWARD 9.8；全 10 类 10.2；非 COMBAT/CARD_REWARD 8 类 10.15。全部 20 局完成、0 错误。教师 top1 一致率提升没有转化为 floor 提升，行为克隆的复合误差仍压过局部一致率收益。
  - CARD_REWARD skip-bias 校准：全量验证集教师 Skip 226/584（38.7%），模型 189/584（32.4%）；bias 0.2 将模型 Skip 调至 234/584。加入 `--skip-bias` 与 `CandidateModel.skip_bias` 后，仅 CARD_REWARD 的 holdout20 从 9.5 变为 9.4，COMBAT+CARD_REWARD 从 9.8 变为 9.2；skip 比例校准未改善实际 floor。默认 `skip_bias=0.0`，该模型不进入默认策略。
  - 全量测试：`python -m pytest -o addopts= -q --disable-warnings` → `736 passed in 5.25s`（后续新增 skip-bias 测试后目标文件 6 passed；全量测试待复跑）。目标文件 Ruff `All checks passed!`。
- 决定：不提升默认低层策略；按 ADAPT-024 优先级转入 DAgger。已有证据表明继续扩大行为克隆数据或只做 skip 比例校准不足以超过 11.6；下一轮必须采集学生策略访问到的状态，并用教师标签纠偏（见 ADAPT-026）。
- 关联：ADAPT-024、ADAPT-026；`src/spire_rsi/llm/decision_features.py`、`src/spire_rsi/llm/distilled_policy.py`、`scripts/collect_teacher_all.py`、`scripts/train_low_level_policy.py`、`tests/test_decision_features.py`、`docs/STRATEGY-AUTOMATION-PLAN.md`。

## ADAPT-026 DAgger：学生状态采集与教师纠偏

- 日期：2026-12-29
- 触发证据：ADAPT-025 的全量行为克隆模型在 holdout20 上均低于启发式网格基线 11.6（最佳全模型 10.2），但教师 top1 一致率不低（COMBAT 54.2%、CARD_REWARD 62.5%）。说明主要问题是学生状态分布偏移和复合误差，而不是单纯模型容量或标签覆盖。
- 影响层：采集脚本新增学生策略执行入口；下一轮训练使用学生访问状态上的教师标签；默认策略与评测门槛不变。
- 旧行为：`collect_teacher_all.py` 始终由教师 SpireNet 执行动作，只记录教师轨迹；DAgger 数据没有学生状态。
- 改动：
  - `collect_teacher_all.py` 新增 `--model-dir`；设置后由 `DistilledLowLevelPolicy` 选择并执行动作，教师仅提供每个决策的标签、概率与价值，不执行教师动作。
  - 决策日志新增 `student_action`、`student_label`；NPZ 仍以教师标签 `chosen`/`probs` 为监督目标，保持训练接口兼容。
  - 学生仍可对缺失/不兼容模型回退到启发式网格；CARD_REWARD skip 后的 REWARD 防循环逻辑继续生效。
- 预期作用：让学生在自己的状态分布上接受教师纠偏，降低复合误差；先看 COMBAT/CARD_REWARD 的 top1 与 holdout20 floor 是否越过 11.6。
- 控制变量：DAgger 采集仅用 meta-train 种子；教师为 SpireNet，结果继续标注 teacher-assisted；meta-val/test 不参与；学生模型不提升默认策略。
- 验收与结果：
  - 单种子 smoke：seed 1000，127 决策、7 类、floor 8；日志 `artifacts/llm-eval/dagger-smoke-1000.log`。
  - 第一轮 DAgger 采集完成：30 个训练种子（1000–1029）共 4,093 条决策、9 类（无 CRYSTAL）；学生策略平均 floor 11.3、最高 25；学生与教师 top1 一致率 66.1%（COMBAT 59.6%、CARD_REWARD 72.3%、CARD_SELECT 59.2%）。产物 `artifacts/llm-eval/dagger-all-1000-1029/`。
  - 合并教师+DAgger 后训练（1000–1029 训练、1030–1049 验证）：COMBAT val_acc 0.5394（best_epoch=6，val_loss=1.5395）；CARD_REWARD val_acc 0.6062（best_epoch=5，val_loss=1.1169）。均低于纯行为克隆，但学生状态覆盖了原模型会访问的错误状态。
  - holdout20 floor：基线 11.6；仅 DAgger COMBAT 12.55（max 22，0 错误）；仅 DAgger CARD_REWARD 9.2（max 17）；两者 10.75（max 22）；COMBAT+8 个非战斗模型 11.4（max 25）。仅 DAgger COMBAT 首次超过基线，但配对均值差 +0.95、95% CI [-0.951, 3.05]、raw p=0.421，未达统计门槛；墙钟 4.497s/局 vs 基线 3.001s/局。因此只作为候选，不提升默认策略。
- 第二轮采集（仅 COMBAT 学生，其他类型走启发式网格）：30 个训练种子共 4,364 条决策、9 类；学生平均 floor 12.53、最高 17；学生-教师 top1 一致率 67.0%，其中 COMBAT 65.8%（第一轮 59.6%）。产物 `artifacts/llm-eval/dagger2-combat-1000-1029/`。
- CARD_REWARD 混合门控试验：新增 `SPIRE_LOW_LEVEL_CARD_REWARD_MODE=skip_gate`，模型只决定 Skip/取牌，取牌时由网格在非 Skip 动作中排序；`PolicyGrid.select` 增加可选 `allowed_indices`。holdout20：COMBAT DAgger + BC CARD_REWARD 门控 12.15（max 22）；+ DAgger CARD_REWARD 门控 12.1（max 21），均低于纯 COMBAT 的 12.55；默认仍为 `model`，不启用。定向测试 7 passed，`distilled_policy.py`/`strategy.py`/`test_decision_features.py` Ruff 通过。
- 第二轮训练（教师+第一轮+第二轮合并，1000–1029 训练、1030–1049 验证）：COMBAT val_acc 0.5433（best_epoch=11，val_loss=1.5369）。holdout20 floor 12.4（max 17，0 错误）；相对基线 11.6 配对差 +0.8、95% CI [-0.6, 2.25]、raw p=0.339；相对第一轮 12.55 差 -0.15、95% CI [-1.05, 0.8]。第二轮没有放大收益，第一轮仍是当前最佳候选。
- 决定：保留第一轮 DAgger COMBAT 候选（`artifacts/llm-eval/low-level-dagger-combat/`），其他类型继续使用启发式网格；CARD_REWARD 的 DAgger、skip 门控与非战斗模型当前均未超过纯 COMBAT 候选，暂不纳入。第二轮收益未放大，转入容量/数据扩展与模型结构诊断（ADAPT-027）。
- 关联：ADAPT-024、ADAPT-025；`scripts/collect_teacher_all.py`、`scripts/merge_teacher_datasets.py`、`src/spire_rsi/llm/distilled_policy.py`、`scripts/train_low_level_policy.py`。

## ADAPT-027 DAgger 第二轮未放大收益：容量、动作相对特征与数据扩展

- 日期：2026-12-29
- 触发证据：ADAPT-026 第二轮 DAgger 12.4 低于第一轮 12.55，配对差 -0.15；连续一轮没有新增收益。按反馈机制检查是否需要修改适配，而不是继续原样采集。
- 影响层：训练脚本与候选模型加载器；默认策略不变。
- 旧行为：`DistilledLowLevelPolicy` 只能按绝对动作特征打分；训练固定 h64/32；DAgger 只使用 1000–1029 的 30 个训练种子。
- 改动：
  - 训练脚本新增 `--action-context centered`：对每个决策的合法动作做中心化，追加 `feature - mean(feature)`；模型 payload 记录 `action_context`，加载器按相同规则构造输入。默认 `none`，不改变现有模型。
  - 诊断脚本 `scripts/_teacher_banned_diag.py` 检查教师概率在 banned 动作上的质量；seed 1000 的 500 个决策、317 个 COMBAT 决策中 banned 质量恒为 0，排除 banned 掩码假设。
- 结果：
  - 中心化 COMBAT（merged-dagger2，h64/32）：val_acc 0.5443，holdout20 mean floor 10.5（max 17，0 错误）；低于 11.6 基线和 12.55 候选，弃用。
  - 第二轮 DAgger 的教师-学生 top1 一致率 67.0%（COMBAT 65.8%），高于第一轮 COMBAT 59.6%，但 floor 未同步提高，说明 top1 一致率不是充分的筛选指标。
  - 置信度门控试验：新增 `SPIRE_LOW_LEVEL_CONFIDENCE`，模型 top1 置信度低于阈值时回退网格。h128 在 holdout20 上阈值 0.3/0.45/0.6 分别为 11.45/10.5/11.25，均低于 12.95；默认关闭。说明模型置信度与“是否应覆盖网格”并不校准。
  - 更高容量 h128/64（merged-dagger2，非中心化）：val_acc 0.5402（best_epoch=5，val_loss=1.5363），但 holdout20 mean floor 12.95（max 24，0 错误），超过第一轮 12.55 与基线 11.6；相对基线配对差 +1.35、95% CI [-0.7, 3.6]、raw p=0.269；相对第一轮 +0.4、95% CI [-0.25, 1.25]。训练损失 1.26 对验证损失 1.58，明显过拟合，因此暂作候选、不提升默认。产物 `artifacts/llm-eval/low-level-dagger2-h128-holdout20/`。
  - 数据扩展到 1050–1099（merged-dagger3，34,985 条 COMBAT，h128/64）：val_acc 0.5417，holdout20 mean floor 12.7（max 24，0 错误），未超过 12.95；继续增加同分布教师数据没有收益。
  - 模型集成（h64/32 + h128/64，按 logit 平均）：`ensemble-b` holdout20 mean floor 13.2（max 24，0 错误）；相对基线 +1.6、95% CI [-0.15, 3.45]、raw p=0.111；相对 h128 +0.25、95% CI [-0.6, 1.15]。平均墙钟 4.64s/局，比基线 3.00s 高约 55%，超过 25% 护栏，不能晋级。`ensemble-a/c` 分别为 12.4/12.35。
  - 将 `ensemble-b` 的 softmax 目标蒸馏回单个 h128（merged-dagger2 状态）：val_acc 0.8808（对集成目标），但 holdout20 只有 12.25（max 17，0 错误），说明离线单模型蒸馏没有保留集成的排序收益。
  - 硬标签训练 h128（merged-dagger2，`--hard-target`）：val_acc 0.5472，但 holdout20 11.9（max 24，0 错误），低于软标签 h128 12.95，弃用。
- 控制变量：仅 meta-train 种子；1030–1049 为验证/holdout；meta-val/test 未触碰；teacher-assisted 标注不变。
- 决定：保留 h128/64 为当前最佳候选（12.95，单种子最高 24），但训练损失/验证损失差距表明过拟合；下一步扩展 meta-train 教师数据到 1050–1099（仍以 1030–1049 为 holdout），再用同一 h128/64 训练并复评；同时保留第一轮 12.55 作为回退候选。中心化特征不启用。
- 关联：ADAPT-024、ADAPT-025、ADAPT-026；`scripts/train_low_level_policy.py`、`src/spire_rsi/llm/distilled_policy.py`、`scripts/_teacher_banned_diag.py`。

## ADAPT-028 停滞复盘与战斗特征 v2：目标意图、目标状态、卡牌升级

- 日期：2026-12-29
- 触发证据：ADAPT-027 之后连续多轮没有稳定收益（数据扩展 12.7、中心化 10.5、置信度门控 10.5–11.45、skip 门控 12.1–12.15、硬标签 11.9、集成离线蒸馏 12.25）；只有运行期集成到 13.2 但墙钟超护栏。按反馈机制触发强制复盘：继续调 DAgger/阈值/数据量不会突破 13，瓶颈已转向特征表达。
- 影响层：战斗动作特征构造、模型特征版本选择、教师采集脚本；默认策略仍为启发式网格，旧 v1 模型保持可加载。
- 旧行为：战斗动作特征 177 维，只描述动作本身和全局状态；目标敌人的当前意图、目标身上的力量/易伤/虚弱/荆棘/毒、卡牌是否升级都没有进入动作向量。教师 top1 一致率长期约 54%，说明动作可区分信息不足。
- 改动：
  - 新增 `combat_feature_names_v2()` / `PolicyGrid.combat_features_v2()`：在 v1 的 177 维后追加 12 维——`card_upgrade`、`target_intent_attack`、`target_intent_damage`、`target_intent_share`、`target_intent_block`、`target_intent_buff`、`target_intent_debuff`、`target_strength`、`target_vulnerable`、`target_weak`、`target_thorns`、`target_poison`。v2 宽度 189。
  - `_state` 增加 `enemy_intent_type` 与 `enemy_power_by_row`，从公开 INTENTS/POWERS 表按敌人行聚合；不读取隐藏信息。
  - `DistilledLowLevelPolicy` 按模型 `feature_version`/宽度选择 v1 或 v2 构造器；`_supports` 同时接受 v1/v2。旧模型继续按 177 维运行。
  - `collect_teacher_all.py` 增加 `--combat-feature-version {v1,v2}`，默认 v1；v2 采集写入 `combat-feature-v2`。
- 控制变量：同一 SpireNet 教师、同一 meta-train 种子、同一 holdout 1030–1049、同一 h128/64 训练配置；只改变战斗动作特征。meta-val/test 不参与。
- 验收与结果：单种子 v2 冒烟成功（seed 1000，89 决策，COMBAT 宽 189）；全量 50 种子 v2 教师采集完成，5,589 条决策、10 类。v2 COMBAT h128/64 训练 val_acc 0.4929（best_epoch=7），holdout20 mean floor **10.0**（max 21，0 错误，2,047 决策，2.84s/局），低于 v1 h128 12.95 和基线 11.6。单元测试 10 passed，全量 pytest 741 passed；改动文件 Ruff 通过。
- 决定：v2 特征不提升，保留 v1 为默认特征；不提升默认模型。连续多轮（数据扩展、中心化、阈值、硬标签、集成蒸馏、v2 特征）均未超过 12.95，下一步按计划转向动作列表上下文/DeepSets 或自博弈 RL，而不是继续加同分布教师数据。
- 关联：ADAPT-024、ADAPT-025、ADAPT-026、ADAPT-027；`src/spire_rsi/llm/policy_grid.py`、`src/spire_rsi/llm/distilled_policy.py`、`scripts/collect_teacher_all.py`。

## ADAPT-029 运行态价值嵌入与教师成功轨迹（用户假设：先验知识 + 可解释高维状态）

- 日期：2026-12-29
- 触发证据：用户指出连续多轮停在 floor 24 以下的两个原因——（1）缺少卡牌配合、精英准备、战损/药水时机、遗物获取等先验知识，需要从成功对局学习；（2）当前 HP、金币、牌组、遗物、药水、幕数、楼层应内隐式映射为一个可解释的高维价值，关键牌/药水到来时应能看到通关率跃迁，且允许短期下降。ADAPT-027/028 的同分布教师数据、中心化、阈值、硬标签、集成蒸馏、战斗特征 v2 均未稳定超过 12.95，触发本轮适配修改。
- 影响层：新增运行态编码/价值模型与教师执行轨迹采集；低层策略仍由网格执行，SpireNet 只作为离线教师/上界，不进入运行时；默认策略不变。
- 旧行为：`collect_teacher_all.py` 只记录学生执行、教师标注的状态，没有教师成功轨迹；运行态只有分散数值特征，没有统一的高维状态价值；训练/评测只按决策类型做行为克隆。
- 改动：
  - 新增 `src/spire_rsi/llm/run_state.py`：`RunState`/`RunEntity`、`extract_run_state()`（只读公开表）、`encode_run_state()` 输出 128 维（16 数值 + 64 卡牌 hash + 32 遗物 hash + 16 药水 hash），并返回可读 token；`RunStateValueModel` 为线性岭回归价值头，`explain()` 按权重×特征值给出贡献与 token 归因。
  - 新增 `scripts/train_run_state_value.py`：支持 `--target {pwin,value,floor}`、按种子切分、`--kinds` 过滤、`--winning-only`（配合 `--episodes` 只保留胜局种子）。
  - 新增 `scripts/probe_run_state_value.py`：对指定 seed/step 输出预测价值、Top 贡献，以及加/减某张牌或药水的反事实差值。
  - `collect_teacher_all.py` 新增 `--execute-teacher`（离线教师执行成功轨迹）与 `--run-state-log`；每条决策写入 `seed/step/kind/feature_version/vector/tokens/summary/value/pwin/floor/chosen`，回合日志写入 `result` 与 `execute_teacher`；教师执行时跳过学生推理。仅用于离线数据，运行时仍不执行 SpireNet。
  - 新增 `scripts/eval_card_value_rerank.py`：对 CARD_REWARD 候选逐张模拟加入牌组，比较价值头排序与教师选牌。
- 控制变量：只使用 meta-train 种子 1000–1009 采集教师轨迹；不触碰 meta-val 2000–2029 与 test 3000–3029；教师辅助数据与 clean H 分开标注；默认低层策略与模型不变。
- 验收与结果：
  - 教师执行 10 局（1000–1009）：7,167 决策、10 类；9 胜 1 负（seed 1002 在 floor 15 失败），教师样本通关率 90%。产物 `artifacts/llm-eval/teacher-rollouts-1000-1009*`。
  - 运行态价值头（全部决策，训练 1000/1001/1003/1004/1005，验证 1002/1006–1009）：7,167 行，训练 3,817、验证 3,350，验证 MSE 0.0152、Pearson r **0.1924**；仅胜局种子：6,943 行，验证 MSE 0.0135、r **0.2124**；仅战略类（MAP/CARD_REWARD/SHOP/REST/EVENT/TREASURE）：1,271 行，r **0.1829**。方向为正但解释力有限，且标签是教师 `pwin` 估计而非真实结局，不能当作已证明的通关率模型。
  - 用教师执行轨迹单独训练 COMBAT h128/64（训练 1000/1001/1003/1004/1005，验证 1006–1009）：val_acc 0.4936（best_epoch=12）；holdout20 mean floor **10.5**（max 21，0 错误，2,322 决策，2.90s/局），低于基线 11.6 与现有候选 12.95。
  - 将教师执行轨迹与 teacher-all 合并（29,327 条 COMBAT，训练 1000–1029、验证 1030–1049）：val_acc 0.5418（best_epoch=5）；holdout20 mean floor **10.65**（max 17，0 错误，2,408 决策，3.02s/局），仍低于 12.95。说明“教师成功轨迹”本身不是可直接蒸馏的低层动作数据，状态分布与动作标签存在偏移。
  - 探测示例：seed 1000 终局（floor 49，HP 88/112，30 张牌）预测 pwin 0.986；seed 1002 失败前（floor 15，HP 12/80，19 张牌）预测 pwin 0.869。价值头能区分部分状态，但对失败局仍偏乐观，需更多真实结局或更强交互特征。
  - CARD_REWARD 反事实重排诊断（`scripts/eval_card_value_rerank.py`，255 条教师选牌决策）：对每个候选牌模拟加入牌组并重编码，价值头 Top1 与教师一致率仅 **23.9%**，被选牌的预测价值平均变化 **-0.0009**（略负）。说明当前线性 hash 价值头不能直接做选牌重排，只能作为战略状态的粗粒度摘要；需要显式卡牌词表/交互特征或真实结局标签。
  - 单元测试 `tests/test_run_state.py` 3 项通过；全量 pytest **744 passed**（退出码 0，`artifacts/llm-eval/pytest-adapt029.log`）；改动文件 Ruff 通过。
- 决定：保留运行态编码/价值头作为诊断与后续战略层输入的基础设施；教师执行轨迹的 COMBAT BC 不晋级、不替代现有候选。下一步优先把价值头接到“关键牌/药水到来”的反事实评估与战略层 `RunPlan` 决策上，并扩充真实结局种子；低层策略仍需解决动作列表上下文/DeepSets 或自博弈 RL，不能继续只加同分布教师数据。
- 关联：ADAPT-024、ADAPT-025、ADAPT-027、ADAPT-028；`src/spire_rsi/llm/run_state.py`、`scripts/train_run_state_value.py`、`scripts/probe_run_state_value.py`、`scripts/collect_teacher_all.py`、`tests/test_run_state.py`。

## ADAPT-030 可解释性研究立项：线性 hash 退役为基线

- 日期：2026-12-29
- 触发证据：用户明确指出“线性 hash 肯定是不行的，把这个项目做好，还需要充分研究可解释性相关的工作”。ADAPT-029 的实测也支持该判断：验证 Pearson r 0.19–0.21、CARD_REWARD 反事实重排仅 23.9%、被选牌平均预测变化 -0.0009；hash 碰撞、纯加性、教师 `pwin` 标签偏置和缺少忠实性评估是结构性问题。
- 影响层：研究计划、价值模型路线、数据采集与评估协议；默认策略不变。
- 旧行为：`run-state-hash-v1` 线性岭回归被当作运行态价值头候选，只有相关系数和单点 probe，没有解释忠实性/稳定性/校准/反事实一致性评估。
- 改动：
  - 新增 `docs/INTERPRETABILITY-RESEARCH.md`：系统梳理内在可解释模型（显式词表线性、GAM/EBM、GA2M、FM、概念瓶颈、规则/树、单调约束）与事后解释（SHAP、LIME、IG、TCAV、SAE、反事实），并给出评估指标、数据计划、实验矩阵、分阶段路线和风险。
  - 推荐主线改为“公开概念抽取 → 概念瓶颈/显式词表主效应 → 稀疏成对交互/因子分解机 → 校准价值头 → 紧凑解释接口 → LLM 战略层”。
  - 明确 `run-state-hash-v1` 只保留为失败对照基线，不再扩展；真实结局标签、候选卡牌/遗物/药水记录和解释评估协议成为下一阶段前置条件。
- 预期作用：把“可解释”从单点权重展示提升为可验证的模型性质；避免继续用 hash/线性模型做无效迭代。
- 控制变量：研究文档与计划不改变运行时；仍只使用 meta-train；teacher-assisted 与 clean 分列。
- 验收与结果：文档已落地；未训练新模型、未改变默认策略、未进入 meta-val。下一步按文档第 11 节实现 `run_concepts.py`、真实结局采集、可解释价值模型和解释评估脚本。
- 决定：保留 ADAPT-029 的采集/诊断基础设施；线性 hash 退役为基线；以可解释性研究计划作为 M3-05 的主线。
- 关联：ADAPT-029、M3-04、M3-05；`docs/INTERPRETABILITY-RESEARCH.md`、`src/spire_rsi/llm/run_state.py`、`scripts/eval_card_value_rerank.py`。

## ADAPT-031 可解释性主线第一步：显式词表、公开概念与结果标签

- 日期：2026-12-29
- 触发证据：ADAPT-030 将线性 hash 退役为失败基线；用户要求“按照推荐的主线来”。本轮先落地公开概念抽取、显式实体词表、真实结果标签桥接和可解释价值模型第一版。
- 影响层：运行态表示、离线数据、价值模型与解释评估；默认策略不变。
- 旧行为：`run-state-hash-v1` 只有 hash 桶与数值特征；没有公开概念、显式卡牌/遗物/药水词表、结果标签数据集和解释忠实性脚本。
- 改动：
  - 新增 `src/spire_rsi/llm/run_concepts.py`：30 个公开概念（HP、资源、牌型、机制、交互概念）；`card_concepts`/`extract_concepts`/`encode_concepts`/`concept_sources`；`ExplicitRunVocabulary` 为每张卡/遗物/药水分配独立列，无 hash 碰撞。
  - `run_state.py` 新增 `run_state_from_summary`，可从采集日志重建 `RunState`。
  - 新增 `scripts/collect_run_outcomes.py`：把 run-state/decisions/episodes 连接成带真实 `result`/`win`、候选标签和最终楼层的 JSONL。
  - 新增 `scripts/train_interpretable_value.py`：支持 `explicit`、`concepts`、`concept_explicit` 三种可解释模型，目标可选真实 `win` 或教师 `pwin`；含逻辑回归、标准化、AUC/Brier/ECE 或回归指标。
  - 新增 `scripts/evaluate_explanations.py`：输出全局系数、Top 贡献、deletion/random-deletion 曲线和逐行解释示例。
- 控制变量：仅 meta-train 种子 1000–1009；训练 1000–1004、验证 1005–1009；同一 split 对比 hash/显式/概念；默认策略不变；未触碰 meta-val/test。
- 验收与结果：
  - 结果标签数据：10 局、7,167 行、9 胜 1 负；`artifacts/llm-eval/run-outcomes-1000-1009.jsonl`。
  - 同一 split、同一教师 `pwin` 目标：hash 线性验证 Pearson r **0.2132**；显式词表 r **0.1739**；概念模型 r **0.4350**（MSE 0.00503，30 个特征）；概念+显式 r **0.1687**。概念模型明显优于 hash 和显式词表，说明“公开机制概念”比裸卡牌 ID 更有效；显式词表在样本少时过拟合。
  - 概念成对交互（GA2M 风格，30+435 特征）：默认 L2 验证 r 0.0569，L2 0.1 为 0.0489，L2 0.5 为 0.2035，均低于纯概念模型 0.4350。当前 10 局/7,167 行不足以支撑 465 维交互，成对交互需要先做特征选择或换因子分解机/更强正则；本轮不晋级。
  - 分箱概念 GAM（3/5/8 箱）：验证 r 分别为 0.3119/0.3575/0.3377，均低于纯概念线性 0.4350；分箱增加方差但未带来泛化收益，暂不晋级。当前数据量下，最简单的概念加性模型仍是最好基线。
  - 真实 `win` 目标：训练集包含唯一失败局 1002，验证 1005–1009 全胜，验证 AUC 无定义、准确率 1.0；当前 10 局样本不足以评估真实通关率，只验证数据链路。
  - 解释忠实性（概念 pwin 模型，3,847 行）：Top-1 删除平均预测变化 0.0249，随机删除 0.0033；Top-3 0.0278 vs 0.0075；Top-10 0.0342 vs 0.0169。方向正确，但这是加性模型的自洽性检查，不能替代黑盒模型的忠实性评估。
  - 单元测试 `tests/test_run_concepts.py` 4 passed；全量 pytest **748 passed**（退出码 0，`artifacts/llm-eval/pytest-adapt031.log`）；改动文件 Ruff 通过。
- 决定：保留概念模型作为下一轮候选；显式词表和 hash 作为对照基线；真实 `win` 模型暂不晋级（样本不足）。下一步按主线扩充真实结局数据，并加入 GAM/EBM、GA2M/FM、概念瓶颈与稳定性/反事实评估。
- 关联：ADAPT-029、ADAPT-030、M3-05；`src/spire_rsi/llm/run_concepts.py`、`src/spire_rsi/llm/run_state.py`、`scripts/collect_run_outcomes.py`、`scripts/train_interpretable_value.py`、`scripts/evaluate_explanations.py`、`tests/test_run_concepts.py`。

## ADAPT-032 真实结局数据扩充：100 局教师轨迹与胜负分布

- 日期：2026-12-29
- 触发证据：用户要求“真实的结局数据得是那种通关的，不通关的都有的那种”。ADAPT-031 只有 10 局、9 胜 1 负，无法评估真实通关率；本轮扩充到 100 局并保留候选标签、最终楼层和真实胜负。
- 影响层：离线结果数据集、可解释价值模型；默认策略不变。
- 改动：
  - 新增 `scripts/merge_run_outcomes.py`、`scripts/summarize_run_outcomes.py`，支持多批 outcome JSONL 去重合并与胜负统计。
  - `collect_run_outcomes.py` 对 `(seed, step)` 去重，避免重复采集行污染训练。
  - `collect_teacher_all.py` 新增 `--action-noise`：仅在 `--execute-teacher` 下以概率执行随机合法动作，用于生成更多失败结局；episode 记录 `action_noise`，不改变教师标签与运行时。
- 数据结果：
  - 100 局 meta-train 种子（1000–1099）、76,399 行、**93 胜 7 负**；失败种子：1002（floor 15）、1010（17）、1033（49）、1052（49）、1074（33）、1079（49）、1080（49）。平均最终楼层 48.22，最高 51。
  - 产物 `artifacts/llm-eval/run-outcomes-all.jsonl`、`run-outcomes-100games-summary.json`。
- 真实 `win` 模型（训练 1000–1049，验证 1050–1099；训练含 3 负、验证含 4 负）：
  - 概念模型：验证 AUC 0.4966、Brier 0.0718、ECE 0.0346。
  - 显式词表：验证 AUC 0.4714、Brier 0.0807、ECE 0.0754。
  - 概念+显式：验证 AUC 0.4686、Brier 0.0807、ECE 0.0753。
  - 分箱概念 GAM（5 箱）：验证 AUC 0.4563、Brier 0.0723、ECE 0.0370。
  - 训练集 AUC 0.88–0.999，验证集 AUC 接近随机，说明 93:7 的结局分布和 7 个失败局仍不足以训练可靠通关率模型；当前只能验证链路，不能晋级。
- 下一步：用 `--action-noise` 采集更平衡的教师探索轨迹（单独标注 policy/noise，不与纯教师数据混为同一口径），并继续扩充失败样本；同时保留概念模型作为当前可解释基线。
- 关联：ADAPT-031、M3-05；`scripts/collect_teacher_all.py`、`scripts/collect_run_outcomes.py`、`scripts/merge_run_outcomes.py`、`scripts/summarize_run_outcomes.py`、`artifacts/llm-eval/run-outcomes-all.jsonl`。

## ADAPT-033 行动噪声校准：2% 噪声提供可用的胜负混合数据

- 日期：2026-12-29
- 触发证据：ADAPT-032 的纯教师 100 局为 93 胜 7 负，真实 `win` 模型验证 AUC 0.46–0.50，说明失败样本仍太少。需要在不改默认策略的前提下采集更平衡的真实结局。
- 影响层：离线数据采集与可解释价值模型；默认策略不变。
- 旧行为：教师执行模式只能按最高概率动作走，结局高度偏向胜利；`--action-noise` 已能注入随机合法动作，但噪声强度未校准。
- 改动：使用 `collect_teacher_all.py --execute-teacher --action-noise` 在 meta-train 种子上做噪声校准；`collect_run_outcomes.py`/`merge_run_outcomes.py` 把 `action_noise` 写入数据并按 `(seed, step, action_noise)` 去重，不同策略数据不混淆。
- 噪声校准（每档 10 局，种子 1000–1009 或 1010–1019）：
  - noise 0.01：7 胜 3 负；
  - noise 0.02（6 批共 58 局）：**47 胜 11 负**、42,778 行；
  - noise 0.03：9 胜 1 负（10 局）；
  - noise 0.04：首 10 局 **4 胜 6 负**，是最接近平衡的档位，继续扩到 50 局；
  - noise 0.05：0 胜 10 负；
  - noise 0.1/0.2：全负，噪声过强，弃用。
- 真实 `win` 模型（noise 0.02 数据；训练 1010–1039、验证 1040–1069；训练 6 负、验证 5 负）：
  - 概念模型：验证 AUC **0.5824**、Brier 0.1304、ECE 0.0718。
  - 显式词表：验证 AUC 0.5783、Brier 0.1553、ECE 0.1192。
  - 概念+显式：验证 AUC 0.5762、Brier 0.1562、ECE 0.1201。
  - 分箱概念 GAM（5 箱）：验证 AUC 0.5936、Brier 0.1365、ECE 0.0951。
  - 训练集 AUC 0.806–0.999，验证仍明显低于训练；2% 噪声比纯教师有更多失败样本，但 47:11 仍不平衡，当前模型只能作候选，不能晋级。
- 决定：保留 noise 0.02 数据集和模型作为“有胜负两类的真实结局”第一版；后续优先补 noise 0.03–0.04 的混合样本，并单独报告 policy/noise。默认策略不变；meta-val/test 未触碰。
- 关联：ADAPT-032、M3-05；`artifacts/llm-eval/run-outcomes-noise002.jsonl`、`interpretable-*-win-noise002.json`。

## ADAPT-034 4% 行动噪声：50 局平衡真实结局数据

- 日期：2026-12-29
- 触发证据：ADAPT-033 的 2% 噪声仍为 47 胜 11 负；校准发现 4% 噪声首 10 局为 4 胜 6 负，最接近平衡。需要一套胜负两类都足够的真实结局数据来验证可解释价值模型。
- 影响层：离线结果数据集与可解释价值模型；默认策略不变。
- 改动：按 noise 0.04 采集 meta-train 种子 1000–1049，共 50 局；`collect_run_outcomes.py`/`merge_run_outcomes.py` 保留 `action_noise` 并按 `(seed, step, action_noise)` 去重；数据单独存放，不与纯教师或 2% 噪声混合。
- 数据结果：50 局、**28 胜 22 负**、30,721 行；训练 1000–1029（30 局，14 负），验证 1030–1049（20 局，8 负）。产物 `artifacts/llm-eval/run-outcomes-noise004.jsonl`。
- 真实 `win` 模型（同一 split）：
  - 概念模型：验证 AUC **0.5901**、Brier 0.2141、ECE 0.0704。
  - 显式词表：验证 AUC 0.4257、Brier 0.3490、ECE 0.3095（明显过拟合）。
  - 概念+显式：验证 AUC 0.4235、Brier 0.3496、ECE 0.3099。
  - 5 箱概念 GAM：验证 AUC **0.6059**、Brier 0.2187、ECE 0.1026。
  - 训练集 AUC：概念 0.8047、GAM 0.8163、显式 0.9997；验证仍低于训练，但已从 100 局纯教师的“接近随机”提升到 0.59–0.61。
  - 解释忠实性（概念模型，13,044 验证行）：Top-1 删除 0.2422 vs 随机 0.0330；Top-3 0.1751 vs 0.0665；Top-5 0.1544 vs 0.0884；Top-10 0.1454 vs 0.1261。
- 决定：保留 noise 0.04 的 50 局平衡数据集和概念/GAM 候选；显式词表在该样本上不晋级。默认策略不变；meta-val/test 未触碰。下一步继续补 4% 噪声到 100 局以上，并做稳定性、反事实一致性、校准和 LLM 可用性评估。
- 关联：ADAPT-032、ADAPT-033、M3-05；`artifacts/llm-eval/run-outcomes-noise004.jsonl`、`interpretable-*-win-noise004.json`、`explanation-eval-concepts-win-noise004.json`。

## ADAPT-035 试跑 LLM 逐步控制整回合：成本过高，转入整回合计划

- 日期：2026-12-30
- 触发证据：用户要求先试 CharTyr/STS2-Agent 的“LLM 逐步控制整回合”方法，再决定是否以及如何利用。该 Mod 的核心是逐动作 LLM 控制 + 可选整回合 `then` 计划（一次请求最多 9 步后续动作，每步重新校验状态）。
- 影响层：实验基线；默认策略不变。
- 旧行为：H 默认是 LLM 战略节点 + 本地策略网格；纯 LLM 逐步模式已有入口，但没有在相同种子/决策数下记录成本与 floor 对照。
- 改动：无代码改动。用现有 `eval_llm_val.py --strategy-mode none`（无 macro，LLM 对每个决策负责）在 meta-train seed 1030 跑 5 决策和 40 决策 smoke；同一 seed/40 决策再跑 `--strategy-mode grid` 作对照。
- 结果：
  - 5 决策：5 请求、6,757 tokens、35.6s LLM、37.8s wall、floor 2、0 错误。
  - 40 决策：40 决策、42 请求、70,608 tokens（其中 reasoning 50,604）、423.0s LLM、425.4s wall、floor 5、0 错误。
  - 同 seed/40 决策 grid：0 请求、0 token、2.255s wall、floor 6、0 错误。
  - 纯 LLM 逐步模式约为 grid 的 188 倍墙钟，40 决策时 floor 还低 1；平均约 10.6s/决策、1,765 tokens/决策。按整局约 700 决策外推约 2 小时、约 1.2M tokens/局。
- 控制变量：仅 meta-train seed 1030；只跑到 40 决策，不是完整对局，不能据此判断长期胜率；meta-val/test 未触碰；默认策略不变。
- 决定：**逐动作一请求的纯 LLM 控制不作为默认路线**，当前成本不可接受。下一步试 CharTyr 方法中真正可能降低请求数的部分：整回合计划（一次请求返回最多 9 个后续战斗动作、逐步校验/分歧停止）、紧凑状态和前缀缓存；如果整回合计划仍无法把成本压到可接受范围，再把 STS2-Agent 仅作为游戏适配/数据采集/悬浮窗使用，而不是让 LLM 接管原子动作。
- 关联：CharTyr/STS2-Agent v0.20.3、`docs/decision-benchmark.md`、`mcp_server/README.md`；`artifacts/llm-eval/llm-step-smoke-1030*`、`grid-smoke-1030-40*`。

## ADAPT-036 4% 噪声扩到 100 局：概念/GAM/GA2M 复评与解释评估

- 日期：2026-12-30
- 触发证据：按主线把 4% 噪声数据从 50 局扩到 100 局，并复评概念模型、GAM、GA2M；补充稳定性、反事实一致性、校准和 LLM 可用性。
- 影响层：离线结果数据、可解释模型和评估脚本；默认策略不变。
- 改动：
  - 新增 4% 噪声 1050–1099 的 50 局，合并为 100 局（1000–1099）；`run-outcomes-noise004-100games.jsonl` 共 62,038 行，**56 胜 44 负**；训练 1000–1049 与验证 1050–1099 各 28 胜 22 负。
  - 新增 `scripts/evaluate_counterfactuals.py`（CARD_REWARD 加牌反事实、HP 单调性）、`scripts/evaluate_stability.py`（多模型 Top-k/权重/预测稳定性）、`scripts/evaluate_calibration.py`（可靠性曲线、分幕校准）、`scripts/evaluate_llm_usability.py`（LLM 有无概念信号的胜负判断代理）。
- 100 局真实 `win` 模型（训练 1000–1049，验证 1050–1099）：
  - 概念模型：AUC **0.5832**、Brier 0.2268、ECE 0.0700。
  - 5 箱概念 GAM：AUC 0.5638、Brier 0.2328、ECE 0.0994。
  - 3 箱概念 GAM：AUC 0.5657、Brier **0.2265**、ECE **0.0612**。
  - 8 箱概念 GAM：AUC 0.5847、Brier 0.2368、ECE 0.0995。
  - GA2M 风格成对概念（L2 0.01/0.1/0.5）：AUC 0.5696/**0.5961**/0.5750；Brier 0.2432/0.2640/0.2790；ECE 0.1055/0.1802/0.2221。L2 0.1 排序最好但校准差。
  - 结论：概念模型仍是综合最稳的基线；GA2M 有排序收益但校准代价大；GAM 3 箱 ECE 最好但 AUC 低。无模型达到晋级门槛。
- 校准：概念模型可靠性曲线显示低分段明显欠自信（0.2–0.3 预测均值 0.270，实际 0.745；0.3–0.4 预测 0.358，实际 0.568），高分段过度自信（0.9–1.0 预测 0.930，实际 0.679）；分幕 AUC：Act 0 0.537、Act 1 0.535、Act 2 0.578。
- 反事实：概念模型在 2,397 条 CARD_REWARD 上，与教师选牌 Top1 一致率 **26.5%**，实际执行选牌一致率 26.2%，被选牌平均预测变化 -0.0055；HP +10 的单调率 100%。选牌反事实仍弱，不能用于选牌排序。
- 稳定性：三个重叠训练切分（1000–1049、1010–1059、1020–1069，共同验证 1070–1099）的概念模型，Top-10 系数 Jaccard 0.43–0.54、权重 Pearson 0.42–0.84、预测 Pearson 0.78–0.88；解释稳定性中等，尚不足以单独作为可靠策略依据。
- 解释忠实性（100 局概念模型，31,317 验证行）：Top-1 删除 0.1779 vs 随机 0.0241；Top-3 0.1641 vs 0.0496；Top-5 0.1529 vs 0.0672；Top-10 0.1413 vs 0.0973。
- LLM 可用性代理：8 对胜负状态，带概念信号 8/8 选对；无概念信号 7 个有效回答中 6 个选对（1 个空回复）；这是小样本代理，不是完整战略规划质量评估。
- 控制变量：仅 meta-train 种子；meta-val/test 未触碰；默认策略不变；未接入 `StrategicPacket`。
- 决定：保留 100 局 4% 噪声数据、概念模型和 GAM/GA2M 对照；不晋级、不接入默认。下一步优先做校准（Platt/温度/等渗）和更可靠的反事实/稳定性评估，再考虑是否接入战略层。
- 关联：ADAPT-034、M3-05；`artifacts/llm-eval/run-outcomes-noise004-100games.jsonl`、`interpretable-*-win-noise004-100games.json`、`calibration-*`、`counterfactual-*`、`stability-*`、`llm-usability-*`。

## ADAPT-037 概率校准与独立切分稳定性

- 日期：2026-12-30
- 触发证据：ADAPT-036 的概念模型 ECE 0.0700，可靠性曲线低分段欠自信、高分段过度自信；稳定性只用重叠训练切分。需要做真正的 held-out 校准，并用更独立切分复评解释稳定性。
- 影响层：概率校准与解释稳定性；默认策略不变。
- 改动：
  - 新增 `scripts/calibrate_interpretable_model.py`：Platt scaling、temperature scaling、isotonic regression；在 fit-seeds 上拟合，在独立 eval-seeds 上评估 Brier/log loss/ECE/AUC。
  - 训练基础模型 1000–1024，校准集 1025–1049，评估集 1050–1099，避免校准泄漏。
  - 另训三个独立概念模型（1000–1029、1030–1059、1060–1089），共同验证 1090–1099，比较 Top-10 系数与预测稳定性。
- 校准结果（概念模型，31,317 验证行）：
  - 原始：Brier 0.2300、log loss 0.6675、ECE 0.0940、AUC 0.5892。
  - Platt：Brier 0.2229、log loss **0.6441**、ECE 0.0625、AUC 0.5892。
  - Temperature（T=1.05）：Brier 0.2295、log loss 0.6641、ECE 0.0933、AUC 0.5892。
  - Isotonic：Brier **0.2218**、log loss 0.6906、ECE **0.0454**、AUC 0.5927。
  - 结论：Platt 在 log loss 与 ECE 上最均衡；isotonic Brier/ECE 最好但 log loss 变差；temperature 几乎无改善。校准能改善概率质量，但基础模型区分度仍弱。
- 独立切分稳定性：Top-10 系数 Jaccard **0.11–0.33**、权重 Pearson **-0.18–-0.05**、预测 Pearson **0.29–0.37**。比 ADAPT-036 的重叠切分（0.43–0.54 / 0.42–0.84 / 0.78–0.88）差很多，说明 100 局仍不足以让单卡/单概念解释跨独立样本稳定。
- 决定：校准层可作为候选保留（Platt 优先），但概念解释稳定性不达标，仍不接入 `StrategicPacket`、不改默认策略。下一步优先增加数据/更强正则/简化概念，再复评；同时继续做选牌反事实的改进。
- 关联：ADAPT-036、M3-05；`artifacts/llm-eval/calibration-fit-noise004-concepts.json`、`stability-indep-noise004.json`、`stability-indep-a/b/c.json`。

## ADAPT-038 概念正则/特征选择与独立卡牌排序模型

- 日期：2026-12-30
- 触发证据：ADAPT-036/037 表明概念模型区分度约 0.59、独立稳定性差、选牌反事实 Top1 仅 26.5%。需要减少弱概念/冗余交互，并为 CARD_REWARD 单独做排序模型。
- 影响层：概念模型正则与特征选择、CARD_REWARD 排序模型；默认策略不变。
- 改动：
  - `train_interpretable_value.py` 新增 `--concept-subset`，支持按概念名选择子集；实验 L2 0.1/0.5/1/2/5/10 和 top 5/8/10/15/20/25 概念子集。
  - 合并 100 局 4% 噪声的 CARD_REWARD NPZ（2,397 决策、平均 5 候选），训练独立 h128/64 CARD_REWARD 排序模型。
- 正则结果（100 局，训练 1000–1049、验证 1050–1099）：
  - 全 30 概念：L2 0.01 基线 AUC 0.5832/Brier 0.2268/ECE 0.0700；L2 0.5 AUC 0.5881/Brier 0.2178/log loss 0.6265/ECE 0.0126；L2 1.0 AUC 0.5892/ECE 0.0110；L2 10 ECE 0.0099 但 Brier 0.2213。强 L2 显著改善校准。
  - 特征选择（L2 0.5）：top5 AUC 0.5985/Brier 0.2168/ECE 0.0076；top8 AUC **0.6021**/Brier **0.2163**/log loss **0.6227**/ECE 0.0099；top10 AUC 0.5992/Brier 0.2167/ECE 0.0100；top15–25 回落到 AUC 0.594–0.599。当前最佳为 **top8 + L2 0.5**。
  - top8 特征：`relic_count`、`act_index`、`total_floor`、`hp_fraction`、`deck_size`、`upgrade_fraction`、`potion_count`、`self_damage_count`。最优子集主要是资源/进度和少量牌组统计，卡牌机制交互贡献仍弱。
  - top8 独立切分稳定性（1000–1029、1030–1059、1060–1089 训练，共同验证 1090–1099）：Top-5 Jaccard 0.667、权重 Pearson 0.04–0.30、预测 Pearson 0.92–0.96。特征选择后预测更稳，但单个权重仍不稳定；Top-10 因只有 8 个特征而无意义（恒为 1.0）。
- 独立 CARD_REWARD 排序模型（teacher 标签，h128/64）：验证集 teacher top1 **63.67%**（val_loss 1.0907，best_epoch=6），明显高于概念模型反事实的 26.5%。说明选牌应由专门的候选排序模型处理，不应让运行态价值头直接给单卡打分。
- 控制变量：仅 meta-train；默认策略不变；meta-val/test 未触碰；CARD_REWARD 模型为 teacher-assisted，单独标注。
- 决定：保留 top8 + L2 0.5 概念模型作为当前最佳概念基线；CARD_REWARD 使用独立排序模型；仍不接入默认策略/StrategicPacket。下一步把 4% 噪声扩到 200 局，复评 top8 稳定性和卡牌排序模型。
- 关联：ADAPT-036、ADAPT-037、M3-05；`artifacts/llm-eval/interpretable-concepts-top8-l20.5-win-noise004-100games.json`、`low-level-CARD_REWARD-noise004-h128.json`、`card-reward-noise004-100games.npz`。

## ADAPT-039 4% 噪声扩到 200 局：独立稳定性复评

- 日期：2026-12-30
- 触发证据：用户要求继续扩数据，优先把 4% 噪声从 100 局扩到 200 局以上，观察独立稳定性是否上升。
- 影响层：离线数据与概念模型稳定性；默认策略不变。
- 改动：
  - `collect_teacher_all.py` 新增 `--action-noise-seed`，同一游戏种子可用不同噪声 RNG 轨迹；episode 记录 `action_noise_seed`。
  - `collect_run_outcomes.py`/`merge_run_outcomes.py` 保留 `action_noise_seed` 并纳入去重键 `(seed, step, action_noise, action_noise_seed)`。
  - 由于 meta-train 只有 1000–1099 共 100 个种子，新增 100 局是同一批种子的第二条 4% 噪声轨迹（`action_noise_seed=1`），不是 100 个新种子；数据共 200 条轨迹、123,987 行、**118 胜 82 负**；训练 1000–1049 为 60 胜 40 负，验证 1050–1099 为 58 胜 42 负。
- 200 局真实 `win` 模型（训练 1000–1049、验证 1050–1099）：
  - 概念 top8 + L2 0.5：AUC **0.6154**、Brier **0.2027**、log loss **0.5938**、ECE 0.0216。
  - 全 30 概念 + L2 0.5：AUC 0.6108、Brier 0.2032、log loss 0.5951、ECE 0.0236。
  - 3 箱 GAM：AUC 0.5545、Brier 0.2179、ECE 0.0882。
  - GA2M 成对概念 L2 0.1：AUC 0.6029、Brier 0.2380、ECE 0.1492。
  - 相比 100 局 top8（AUC 0.6021/Brier 0.2163/log loss 0.6227），200 局有提升，但提升幅度不大。
- 独立稳定性（三个 30 种子切分 1000–1029、1030–1059、1060–1089 训练，共同验证 1090–1099）：
  - Top-5 Jaccard 0.43–0.67；
  - 权重 Pearson 0.48/0.21/-0.12；
  - 预测 Pearson 0.93–0.98。
  - 相比 100 局（Top-5 Jaccard 0.67、权重 0.04–0.30、预测 0.92–0.96），预测稳定性略升，权重稳定性仍差；同一批种子加第二条噪声轨迹没有带来质变。
- 决定：200 条轨迹数据保留；top8 + L2 0.5 仍是当前最佳概念基线；仍不接入默认策略/StrategicPacket。下一步若要真正提升独立稳定性，需要更多独立种子（超出当前 meta-train 100 个种子）或更强先验/结构约束，而不是只加同一批种子的噪声轨迹。
- 关联：ADAPT-038、M3-05；`artifacts/llm-eval/run-outcomes-noise004-200games.jsonl`、`interpretable-concepts-top8-win-noise004-200games.json`、`stability-top8-200.json`。

## ADAPT-040 纠正目标：AIow | STS2 AI Assistant 的公开 benchmark

- 日期：2026-12-30
- 触发证据：用户指出之前检索错了对象，正确 Mod 是 [AIow | STS2 AI Assistant](https://workshop.apricityx.top/mod/2868840/3856723951)，创意工坊 ID 3856723951；它不是 CharTyr/STS2-Agent，也不是 lithegreat 的 Sts2AiAutoPlay（3858623880）。
- AIow 本体：纯托管 C# 游戏内神经网络助手，全部 6 角色，BaseLib v3.4.10+、游戏 v0.115.0+；F4 Top-1 提示、F5 单机自动游玩、顶栏实时胜率、游戏内工具栏；匿名 run summary 默认上传，可关闭。它没有外部 HTTP/MCP 控制 API，默认没有可直接调用的策略权重接口。
- 公开 benchmark：`sts2bench.com` 的 leaderboard 中有 `AIow v6 unified`（提交 ID `sts2research_regent_v550_unified_v115_greedy`）：
  - 14,286,646 参数、364,929,262 训练步、policy-only、v0.115.0、standard_a10、REGENT；
  - 5000 runs、4873 wins、**97.46% A10 胜率**、95% CI 96.99–97.86%、平均楼层 48.48；
  - Act 1/2/3 存活率 98.86% / 98.28% / 97.46%；
  - 127 负局：Boss 85、Elite 36、Monster 6；
  - 卡牌表含 564 张卡的 offered/picked/pick_rate/win_rate_lift/deck_win_rate 等统计；例如 FLASH_OF_STEEL +12.5pp、PANACHE +8.47pp、OMNISLICE +3.7pp。
- 结论：AIow 的 Workshop 页面没有直接列胜率，但 benchmark 站点公开了模型级的 5000 局结果；它是专用策略模型上界，不是 LLM 战略层。Mod 本体没有给外部 H 架构提供可调用的策略 API；可作为外部上界、评估口径模板、面向玩家的展示层和公开数据源，不能直接当作运行时执行器。
- 新增 `docs/AIOW-BENCHMARK.md`，记录 Mod 信息、benchmark 数据、卡牌统计和对我们项目的启示。
- 决定：不把 AIow 内部模型接入默认策略；下一轮用 AIow 的公开 card/relic 统计做外部先验/验证，先解决角色和卡牌 ID 对齐，不能直接把 Regent 的 lift 加到 Ironclad 模型里。
- 关联：M3-05、`docs/AIOW-BENCHMARK.md`；`https://sts2bench.com/api/v1/models/sts2research_regent_v550_unified_v115_greedy`。

## ADAPT-041 AIow 卡牌映射、相关性与 AIow 风格报告

- 日期：2026-12-30
- 触发证据：用户要求把 AIow 卡牌 ID 与我们的 ID 映射，用 AIow 的 `win_rate_lift`/`pick_rate` 与 CARD_REWARD 排序模型做共享卡相关性分析，并采用 AIow 的评估报告格式。
- 影响层：离线分析与报告脚本；默认策略不变。
- 改动：
  - 归一化卡名并映射：245 张候选卡中 **243 张匹配** AIow `card_id`，未匹配 `COOLANT`、`FLAK_CANNON`；映射存 `artifacts/llm-eval/aiow-card-id-map.json`。
  - 新增 `scripts/compute_card_reward_scores.py`：对 CARD_REWARD 模型逐卡计算平均 logit、平均候选概率、teacher pick rate；模型输入按 `decision-text-v1 + state40 + entity64` 拼接。
  - 新增 `scripts/benchmark_report.py`：生成 AIow 风格的 win rate/CI、avg floor、act survival、deaths by act/floor、card offered/picked/pick_rate/win-rate lift 报告。
- 相关性（共享卡 n=243）：
  - AIow `win_rate_lift` vs 我们模型平均 logit：Pearson 0.030、Spearman -0.031（基本无关）。
  - AIow `pick_rate` vs 我们模型平均 logit：Pearson 0.304、Spearman 0.365（中等正相关）。
  - AIow `pick_rate` vs 我们 teacher pick rate：Pearson 0.588。
  - offered≥20/50 过滤后结论不变：pick 约 0.34–0.37，lift 约 0.03–0.05。
- 解释：我们的 CARD_REWARD 模型更像在模仿教师选牌偏好，能对齐 AIow 的 pick rate，但不能对齐“这张牌提高胜率”的 win_rate_lift；选牌质量模型仍需独立训练。
- 报告试跑（200 条 4% 噪声轨迹）：runs 200、wins 118、win rate 0.5900、95% Wilson CI [0.5208,0.6558]、avg_floor 41.94、Act1 clear 0.85、Act2 clear 0.75；card stats 已按 AIow 字段输出。deaths by room/top_killers 为 null，因为 episode log 未记录 room type/killer encounter。
- 决定：保留映射、相关性、报告脚本；不把 AIow 直接接入默认策略。下一步在 collector 中补 terminal room/encounter 字段，再补齐 death causes。
- 关联：ADAPT-040、M3-05；`docs/AIOW-BENCHMARK.md`、`artifacts/llm-eval/aiow-card-id-map.json`、`artifacts/llm-eval/aiow-card-correlation.json`、`artifacts/llm-eval/aiow-style-report-noise004-200games.json`。

## ADAPT-042 Regent A10 双数据与同角色 AIow 相关性

- 日期：2026-12-30
- 触发证据：AIow v6 unified 是 Regent A10，而此前我们的 CARD_REWARD 模型是 Ironclad；跨角色相关性只能作探索。用户要求跑 Regent A10 pure teacher 与 4% 噪声各 100 局，并训练新的 Regent CARD_REWARD 排序模型，与 AIow 的 Regent card stats 做同角色相关性。
- 数据：
  - Pure teacher REGENT A10，种子 1000–1099，100 局、91,116 行、**95 胜 5 负**；AIow 风格报告：win rate 0.95，95% CI [0.8882,0.9785]，avg floor 48.57，Act1 clear 0.99，Act2 clear 0.98。
  - 4% 噪声 REGENT A10，100 局、72,607 行、**57 胜 43 负**；报告：win rate 0.57，95% CI [0.4722,0.6627]，avg floor 41.19，Act1 clear 0.84，Act2 clear 0.72。
  - 输出 `run-outcomes-regent-100games.jsonl`、`run-outcomes-regent-noise004-100games.jsonl`。
- 模型：
  - Pure teacher CARD_REWARD：2,801 决策，h128/64，val_acc **58.99%**（val_loss 1.1161，best_epoch=5）。
  - 4% 噪声 CARD_REWARD：2,223 决策，h128/64，val_acc **59.93%**（val_loss 1.0528，best_epoch=6）。
- 同角色 AIow 相关性（Regent，pure teacher 模型，共享卡 236）：
  - 全部：AIow `win_rate_lift` vs 我们 logit Pearson **0.012**、Spearman **-0.188**；AIow `pick_rate` vs 我们 logit Pearson **0.377**、Spearman **0.374**；AIow pick vs 我们 teacher pick Pearson **0.635**。
  - AIow offered≥20（n=151）：pick vs logit Pearson 0.521、Spearman 0.535；lift vs logit Pearson 0.071、Spearman -0.215。
  - AIow offered≥50（n=109）：pick vs logit Pearson **0.678**、Spearman **0.719**；lift vs logit Pearson 0.111、Spearman **-0.200**；pick vs teacher pick Pearson 0.728。
- 结论：同角色下，我们的 CARD_REWARD 模型与 AIow 的 **pick rate** 高度一致（样本多时约 0.68–0.72），但与 **win_rate_lift** 没有正相关，Spearman 甚至为负。它确实主要是在模仿强策略的选牌偏好，不是判断卡牌质量/胜率贡献。
- 决定：Regent A10 作为 AIow 对比的正式第二角色轨道；保留两套 100 局数据和两个 CARD_REWARD 模型。AIow `win_rate_lift` 不能直接当作我们的监督标签或先验；下一步需要单独的 card-quality / outcome-lift 模型。
- 关联：ADAPT-040、ADAPT-041、M3-05；`artifacts/llm-eval/run-outcomes-regent-100games.jsonl`、`run-outcomes-regent-noise004-100games.jsonl`、`low-level-CARD_REWARD-regent-h128.json`、`aiow-regent-card-correlation.json`。

## ADAPT-043 Regent 概念模型复评

- 日期：2026-12-30
- 触发证据：ADAPT-042 已完成 Regent A10 两套数据；需要检查原先 Ironclad 的 top8 概念是否迁移到 Regent，并比较 GAM/GA2M。
- 数据：Regent A10 4% 噪声，100 局、72,607 行、57 胜 43 负；训练 1000–1049、验证 1050–1099。
- 结果（真实 `win`）：
  - 全 30 概念 + L2 0.5：AUC 0.6466、Brier 0.1997、log loss 0.5852、ECE 0.0472。
  - Ironclad top8 子集 + L2 0.5：AUC **0.6677**、Brier **0.1979**、log loss **0.5813**、ECE **0.0343**。
  - 3 箱概念 GAM：AUC 0.5627、Brier 0.2281、ECE 0.1358。
  - GA2M 成对概念 L2 0.1：AUC 0.6399、Brier 0.2127、ECE 0.0759。
- 结论：Ironclad 选出的 top8 宏观概念在 Regent 上仍然有效，且 top8 比全 30 概念更好；概念模型有跨角色可迁移性。GAM/GA2M 仍不如 top8 概念线性模型。
- 决定：Regent 也保留 top8 + L2 0.5 作为概念基线；下一步对 Regent 做独立稳定性、校准和 card-quality / outcome-lift 模型。
- 关联：ADAPT-042、M3-05；`artifacts/llm-eval/interpretable-concepts-top8-regent-noise004-100games.json`、`interpretable-concepts-regent-noise004-200games.json`、`interpretable-concept-bins3-regent-noise004-100games.json`、`interpretable-concept-pairs-regent-noise004-100games.json`。

## ADAPT-044 Regent card-quality / outcome-lift 初版

- 日期：2026-12-30
- 触发证据：ADAPT-042/043 已确认 Regent CARD_REWARD 模型对齐 AIow 的 pick rate，但对齐不了 `win_rate_lift`。需要尝试独立的 card-quality / outcome-lift 模型。
- 改动：新增 `scripts/train_card_outcome_model.py`；在 Regent 4% 噪声 100 局的 CARD_REWARD 候选上，以整局 `win` 为标签训练 360 维逻辑回归（`decision-text-v1` + state40 + entity64），并输出验证集每卡平均预测胜率。
- 结果：
  - train_rows 4,367、val_rows 4,602；
  - 候选级验证 AUC **0.6786**、Brier 0.2088、ECE 0.0325；
  - 每卡平均分数与 AIow v6 unified 同角色相关性：n=145，`win_rate_lift` vs 分数 Pearson **-0.059**、Spearman 0.034；`pick_rate` vs 分数 Pearson 0.037、Spearman 0.048；offered≥20（n=61）lift Pearson -0.037、Spearman 0.084；offered≥50（n=21）lift Pearson -0.226、Spearman -0.251。
- 解释：候选级 AUC 0.679 说明模型能利用上下文/状态区分候选，但每卡平均分数与 AIow 的 win-rate lift 基本无关，说明它主要学到了局面/出现频率，而不是“这张牌本身提高胜率”的卡牌质量。当前 100 局 Regent 数据仍不足以做每卡因果/质量估计。
- 决定：不把该模型当 card-quality ranker，也不把 AIow lift 当标签；下一步需要更多 Regent 数据、卡牌显式主效应/上下文对比、propensity/配对设计，或只在卡池内做受控对比。
- 关联：ADAPT-042、ADAPT-043、M3-05；`scripts/train_card_outcome_model.py`、`artifacts/llm-eval/card-outcome-regent-noise004.json`、`artifacts/llm-eval/aiow-regent-outcome-card-correlation.json`。

## ADAPT-045 Regent 200 轨迹与更严格 card-quality 设计

- 日期：2026-12-30
- 触发证据：用户要求继续扩 Regent 数据，并用显式卡牌主效应+强正则、匹配比较、propensity/选择偏差控制，检查 win_rate_lift 是否能在更多数据上复现。
- 数据：Regent A10 4% 噪声扩展到 **200 条轨迹**（1000–1099 种子 × noise_seed 0/1），150,036 行、**116 胜 84 负**。
- 方法：
  - 新增 `scripts/card_quality_analysis.py`：显式卡牌 one-hot + 8 个 context 特征的 L2 逻辑回归（卡牌 L2 5.0）；同 act/floor/HP/deck bucket 的 picked vs not-picked 匹配比较；用 card+context 的 propensity 做 IPW。
  - 新增 `scripts/train_card_outcome_model.py`：候选级 outcome-lift 逻辑回归（Regent 4% 噪声，整局 win 标签）。
- 结果：
  - 我们自己的 100 局 vs 200 局卡牌估计（offered≥50）：raw lift Pearson 0.684、matched lift 0.725、IPW lift 0.685、显式 card logit 0.757。即样本扩大后，**我们自己的 lift 估计内部可复现**。
  - 但 200 局 raw lift vs AIow `win_rate_lift`（offered≥50，n=66）：Pearson -0.169、Spearman 0.001；raw lift vs AIow `pick_rate`：Pearson 0.064、Spearman -0.072。
  - 显式/匹配/IPW（offered≥50）与 AIow lift：explicit Pearson 0.012/Spearman 0.137；matched -0.295/0.092；IPW -0.160/-0.026。均没有正相关。
  - 候选级 outcome-lift 模型验证 AUC 0.679，但每卡分数与 AIow lift 仍无相关（n=145，Pearson -0.059、Spearman 0.034）。
- 解释：AIow 的 lift 是在 97.46% A10 的强策略下统计的；我们的 Regent 4% 噪声策略只有 57% 胜率。卡牌 lift 是**策略依赖**的，AIow 的 lift 不能直接迁移到我们的弱策略数据，也不能作为监督标签。我们自己的 lift 估计稳定，但与 AIow 不一致。
- 决定：保留 200 轨迹和三种 card-quality 诊断；AIow `win_rate_lift` 仅作外部 benchmark，不作训练标签。下一步要么把 Regent 策略训练到接近 AIow 的强度再比较，要么只在策略强度相近的样本内做受控对比。
- 关联：ADAPT-042、ADAPT-043、ADAPT-044、M3-05；`artifacts/llm-eval/run-outcomes-regent-noise004-200games.jsonl`、`card-quality-regent-noise004-200games.json`、`aiow-regent-card-quality-200games.json`。

## ADAPT-046 把低层策略与概念模型接回 H 运行路径

- 日期：2026-12-30
- 触发证据：用户要求“把已经验证的低层策略/概念模型真正接回 H”。此前 `StrategicPolicy` 只通过环境变量读取低层模型，概念模型停留在离线分析，未进入 H 的运行时 packet/触发逻辑。
- 影响层：H 战略运行时、策略配置、评测 CLI、概念价值适配器；不改变默认启发式策略，不把 teacher-assisted 混入 clean H，不触碰 meta-val/test。
- 改动：
  - 新增 `src/spire_rsi/llm/concept_value.py`：加载离线 concept 模型，按 `extract_run_state` + `extract_concepts` 计算 P(win)。
  - `StrategyConfig` 新增 `low_level_model_dir`、`concept_model_path`、`concept_low_win_threshold`。
  - `StrategicPolicy` 支持显式低层模型目录；概念模型 P(win) 写入战略 packet 的 `budget.concept_value`；低于阈值时增加 `concept_low_win` 战略触发；报告记录 `low_level_policy`、概念模型路径、最后 P(win) 和触发次数。
  - `eval_llm_val.py` 新增 `--low-level-model-dir`、`--concept-model`、`--concept-low-win`。
- 烟测（seed 2000、IRONCLAD、A10、max_decisions=30、strategy max calls=1）：
  - `low_level_policy=distilled_low_level`（低层模型 `low-level-dagger2-h128`）；
  - 概念模型 `interpretable-concepts-top8-win-noise004-200games.json`，记录 `concept_last_win_probability=0.6043`；
  - 战略调用 1 次，`outcomes={"changed": 1}`，`strategy_invalid_calls=0`；
  - 30 决策截断时 floor 3，仅验证链路，不作质量结论。
- 说明：第一次烟测因 LLM 生成 `review.open_questions` 超过 80 字符被计划校验拒绝；第二次重跑通过，说明概念 value 注入后 H 计划链路可用。
- 决定：保留显式 teacher-assisted 开关，不自动把该模型设为 clean H 默认；默认仍为启发式网格。下一步用 meta-val 30 种子做 H + low-level + concept 的配对评测，再决定是否晋级。
- 关联：ADAPT-017、ADAPT-025、ADAPT-045；`src/spire_rsi/llm/concept_value.py`、`src/spire_rsi/llm/strategy.py`、`scripts/eval_llm_val.py`、`tests/test_concept_value.py`。

## ADAPT-047 H + low-level + concept 的 meta-val 30 配对评测

- 日期：2026-12-30
- 触发证据：ADAPT-046 已把低层模型与概念模型接入 H；需要验证它是否真的优于当前 H 默认（LLM 战略 + 启发式网格）。
- 对照口径：IRONCLAD / A10 / meta-val seeds 2000–2029，30 局，同一冻结 LLM、同一 `RunPlan` 初始计划、`strategy-mode=llm`、`strategy-max-calls=12`。
- Baseline（H LLM + 启发式网格）：
  - 30/30 完成、0 error、0 胜 30 负；
  - mean furthest_floor **10.5667**、max **22**；
  - requests 153、tokens/game 17,529.17、wall 68.12 s/game。
- Candidate（H LLM + `low-level-dagger2-h128` + `interpretable-concepts-top8-win-noise004-200games.json`，`concept-low-win=0.35`）：
  - 30/30 完成、0 error、0 胜 30 负；
  - mean furthest_floor **12.5667**、max **17**；
  - requests 172、tokens/game 21,273.10、wall 83.38 s/game。
- 配对统计（`paired_floor_stats.py`）：
  - paired mean diff **+2.0000**；
  - 95% CI **[0.8333, 3.2667]**；
  - raw/Holm p **0.0039**。
- 门控（`evaluate_gate.py`，baseline=`h-llm-grid`）：
  - candidate decision **eligible**，`selected_candidate=h-low-level-concept`；
  - guardrails 全部通过：win_rate 差 0、invalid 0、fallback 0、tokens +21.36%、wall +22.41%（均在 25% 阈值内）。
- 注意：候选的平均楼层提升 2 层，但**最高楼层从 22 降到 17**，且仍然 **0 胜**；它是 teacher-assisted 候选，不等于 clean H 已通关。门控 `primary_is_diagnostic=true`，因此记录为可晋级候选而非宣称已通关。
- 决定：保留 candidate 作为 teacher-assisted H 候选；不自动替换 clean H 默认，下一步分析最高层下降原因，并考虑只启用低层模型、概念模型作为触发/信号的消融。
- 关联：ADAPT-046、M3-04；`artifacts/llm-eval/h-llm-grid-val30/`、`h-low-level-concept-val30/`、`h-low-level-concept-vs-h-llm-grid-paired.json`、`h-low-level-concept-vs-h-llm-grid-gate.json`。

## 模板

```markdown
## ADAPT-NNN <标题>

- 日期：
- 触发证据：
- 影响层：
- 旧行为：
- 改动：
- 预期作用：
- 控制变量：
- 验收与结果：
- 决定：保留 / 回退 / 待定
- 关联：任务 ID、commit、产物、评审记录
```
