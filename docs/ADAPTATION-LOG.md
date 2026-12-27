# 适配与调整台账

最后更新：2026-12-28 06:05 +08:00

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
