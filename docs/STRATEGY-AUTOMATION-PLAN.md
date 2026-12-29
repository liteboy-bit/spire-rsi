# 战略层—自动化层分层方案（v0.2 已实现）

- 日期：2026-12-29
- 状态：v0.2 已按“一次性落地实现”完成：四循环架构、可插拔低层策略契约、受限记忆、技能库、离线反馈进化器、实体哈希特征与数据采集/训练入口均已接入；全量单元测试通过，尚未启动 30 种子正式评测；ADAPT-023 实体特征 holdout 消融未达晋级门槛，默认仍为启发式网格。v0.3 进行中：全决策类型教师采集、COMBAT/CARD_REWARD 专用模型、DAgger 三轮、容量/特征/集成实验已完成；最佳候选 h128 COMBAT holdout20 12.95（max 24，CI 跨 0），运行期集成 13.2 但墙钟超 25% 护栏，均未晋级；ADAPT-028 已新增 189 维战斗特征 v2 并保留 v1 兼容；v2 采集完成，h128 holdout20 仅 10.0，弃用，下一步转向动作列表上下文/DeepSets 或自博弈 RL。
- 关系：撤回 ADAPT-016 的 SpireNet 原子执行器方向；本文是当前 H 组主架构
- 研究边界：SpireNet 仍是 A 组外部上界与快速模拟器，不进入本文的 H 组决策链；H 组是新增的层级系统，不并入原 E 组“纯 LLM”对照

## 1. 核心判断

上一版的方向反了：LLM 在每个原子动作前等 SpireNet 生成提案，实际玩家是 SpireNet，LLM 变成逐步审批者。这既违背“LLM 负责战略、自动化负责日常”的设计理念，也不足以回答“LLM 的战略判断本身有没有价值”。

新方案把控制权倒过来：

> LLM 是战略指挥官，低层策略网格是受约束的执行器。

LLM 决定目标、流派、卡组成型、跨幕路线和资源边界；低层策略网格在边界内完成大部分日常动作，并在遇到偏离计划、低置信度或计划冲突时向上回报。

## 2. 四层循环

```text
在线快循环（每个原子决策）
  公开游戏状态 + RunPlan + 策略上下文 -> PolicyRouter -> 低层策略 -> 合法原子动作

在线慢循环（少量战略触发点）
  StrategicPacket（触发、计划、执行报告、受限记忆、可用更新）
      -> LLM 战略层
      -> RunPlan 增量 + memory_candidates（仅候选）

离线策略学习（每轮评测后）
  对局记录 + 演示库 + 失败状态 -> 特征/策略模型/价值头/搜索
      -> meta-train 内部训练/验证 -> 候选模型 -> 评测门控

离线 Harness 进化（反馈闭环）
  失败聚类 -> 归因（战略/计划/触发/执行/记忆/技能/特征）
      -> 候选补丁（代码/技能/契约/检索）
      -> 单元测试 + meta-train holdout + 门控 -> 晋级或回滚
```

四层频率不同：快循环每步运行，慢循环每局少量运行，离线策略学习与 Harness 进化每轮离线运行。RSI 修改的是后两层以及快循环的策略实现，不是让 LLM 逐张牌审批。`HarnessEvolver` 只允许离线运行；在线 LLM 只提交 `RunPlan` 增量和 `memory_candidates`，不能直接改代码、提升记忆或注册技能。

## 3. 职责边界

| 层 | 输入 | 输出 | 权限 | 调用频率 |
|---|---|---|---|---|
| LLM 战略层 | 战略快照、当前计划、上一段结果、异常 | `RunPlan` 增量或只读复盘 | 定目标、流派、资源边界、路线方向、重构计划 | 每局约 8 次，硬上限 12 |
| 低层策略 | 公开状态、`RunPlan`、合法动作、`PolicyContext` | 原子动作、置信度、异常 | 在计划内求最优合法动作 | 每个原子决策 |
| 离线策略学习 | 对局数据、演示、失败状态 | 特征编码器、策略模型、价值头、搜索参数 | 离线训练与选择 | 每轮评测后 |
| 离线反馈/进化 | 对局日志、门控结果、失败聚类 | 触发规则、策略插件、技能卡、记忆提升、契约补丁 | 离线修改工具和配置 | 每轮评测后 |

权限边界必须清楚：

- LLM 不逐张出牌、不逐目标点击，也不被要求批准每个原子动作。
- 策略网格不改变流派目标、不突破资源边界、不擅自改路线方向。
- 网格执行不了计划时上报 `infeasible/conflict`，不静默改计划。
- 所有层级只读公开观测和合法动作；不读取隐藏抽牌顺序、RNG 或评测 seed。

## 4. 哪些节点交给 LLM

### 4.1 必须调用

1. **开局建局**：确定初始流派候选、卡组角色和第一幕风险偏好。
2. **幕间转换**：上一幕结束、下一幕开始前，根据实际牌组、遗物、血量、金币和路线重做计划。
3. **计划失效**：网格连续报告同一约束不可执行，或实际结果明显偏离计划。
4. **高影响分叉**：出现足以改变长期流派的稀有卡、遗物或事件选项。

### 4.2 条件调用

- 商店/事件出现“改流派”选项，而非普通买卖。
- 地图风险或首领准备超出当前资源边界。
- 低血、药水、金币或卡组规模触发阈值。
- 网格置信度低于阈值，或候选动作的得分接近。
- 计划已经预测到的情况无需再问；同一触发在一局内合并处理。

### 4.3 不调用 LLM

- 战斗中逐张出牌、目标选择、能量分配。
- 普通地图移动、普通奖励跳过、普通商店购买、普通休息点选择。
- 低风险且与计划一致的卡牌奖励：网格按角色权重选择，只有稀有/冲突/低置信度才上报。
- 任何已经由 `RunPlan` 明确授权的重复动作。

这里不把“卡牌奖励”整体等同于战略：奖励是高频动作，卡组成型是低频目标。网格按卡组角色和流派权重选牌，LLM 在幕间、稀有卡或明显冲突时修改卡组角色和优先级。

## 5. `RunPlan` 契约

`RunPlan` 是跨幕持续的结构化状态，不是聊天记录，也不是提示词里的长段计划。第一版只保留执行必需字段：

```text
RunPlan {
  revision
  archetype: {
    primary
    confidence
    pivot_condition
  }
  deck: {
    role_targets        // 需要补哪些角色
    keep_roles
    remove_roles
    upgrade_order
    rare_card_policy
  }
  route: {
    act_goal
    risk_level
    preferred_nodes
    avoid_nodes
  }
  resources: {
    hp_floor
    gold_reserve
    potion_policy
  }
  combat_stance: {
    normal
    elite
    boss
  }
  review: {
    next_triggers
    open_questions
  }
}
```

约定：

- LLM 输出的是增量修改，不是每局重写整份计划。
- 每个字段必须能被执行器消费；纯解释性文字只保留一句简短理由。
- 字段只能表达目标和约束，不包含“如果抽到某张具体牌就打某张牌”的原子动作。
- `PlanValidator` 拦截未知字段、互相矛盾的边界和超出公开信息的条件。
- 计划有 `revision`，执行器日志必须带 `plan_revision`，便于复盘“计划变了没有”和“执行器是否按计划做了”。
- 跨幕时保留旧版本和变更原因；流派改变是一次显式计划事件，不是隐式漂移。

## 6. 战略快照

触发战略调用时，传给 LLM 的是压缩快照，不是全量对局回放：

- 当前 `RunPlan` 及版本；
- 牌组摘要：角色、费用、升级、数量；
- 遗物、血量、金币、药水；
- 幕、楼层、地图候选、已知首领；
- 网格最近的低置信度、冲突和执行失败；
- 上一段计划实际结果与未解决问题；
- 可选战略动作及其公开后果。

快照使用公开信息。LLM 不需要看到每一张已打出的牌，也不需要看到隐藏的抽牌顺序。

## 7. 低层策略网格

低层不是 SpireNet，也不是另一个有长期目标的完整代理。它是一个受计划约束的策略网格：

- 把局部状态离散成网格单元：阶段、威胁、资源余量、计划姿态；
- 每个单元格存动作偏好或特征权重；
- 对合法动作打分，过滤不合法和违反硬约束的动作，选最高分；
- 输出的不只是动作，还包括得分差、置信度、是否触发升级；
- 目标函数来自 `RunPlan`，自身没有长远目标。

例如：

- 战斗网格负责出牌、目标、防御与资源消耗，计划只给“正常/精英/首领”的姿态和资源底线；
- 奖励网格按卡组角色、费用曲线、流派匹配和稀有度打分；
- 路线网格按幕目标、风险预算和节点偏好选择；
- 商店/休息/事件网格按资源规则和计划可选性处理。

第一版可以先使用显式规则和手工权重，之后再用我们自己的评测数据学习权重或升级成小型策略模型；权重和接口版本化。它不读取 SpireNet 的 checkpoint、动作概率或价值输出。v0.2 的默认启发式读取 SpireNet 发布的静态 `removal-ratings.json` 卡牌表，因此按 teacher-assisted 口径报告；设置 `SPIRE_GRID_STATIC_RATINGS=0` 且不加载蒸馏模型才是 clean 口径。它也不以“自己成为完整玩家”为目标，而是以“把 LLM 的计划执行好”为目标。

## 8. 触发与预算

第一版采用可审计的触发规则，而不是按 host 决策类型逐项计费：

- 强制触发占住预算下限：开局、幕间、计划失效、高影响分叉；
- 条件触发有优先级，同一类问题合并；
- 普通动作永远走网格，不进入 LLM 调用队列；
- 每局硬上限 12 次，目标中位数不超过 8 次；到上限后保留强制触发，其余合并到下一次复盘；
- 记录每次调用是“改变了计划”“只确认计划”还是“没有产生可执行增量”。

按目前约 10.6 秒/次的 LLM 延迟，8 次约 85 秒，12 次约 127 秒。调用预算先作为架构约束，不靠降低模型质量或频繁改采样参数来掩盖延迟。

## 9. 反馈与自优化

反馈层不是继续改提示词，而是修改可执行构件。允许修改的层级：

1. **触发与预算**：哪些节点进入战略层、何时合并、阈值多少；
2. **策略网格**：特征、权重、候选动作评分、低置信度阈值；
3. **计划契约**：字段、验证器、执行器的读取方式；
4. **策略插件**：当失败聚类指向缺失能力时，生成新的评分器、路线器、资源器或分析工具。

建议的工具化路径：

- 第一版：显式规则网格 + 结构化 `RunPlan`；
- 第二版：从对局记录中做失败归因，自动调网格权重和触发阈值；
- 第三版：让 LLM 在离线工具生成阶段写受限的策略插件，先在 `meta-train` 上验证，再走 `meta-val` 门控；
- 第四版：用 LLM 的战略决策日志训练专用战略模型，替换慢循环中的 LLM，触发器和执行器保持不变。

所有自动修改都必须保留证据：触发原因、改了什么、在哪些种子上验证、门控结果、是否晋级。连续 3 轮没有进展时，按已有机制强制评审，并区分是网格执行能力不足、战略层判断无效、触发覆盖不足，还是契约不可执行。

v0.2 已实现的反馈闭环：

- 在线慢循环只接收 `StrategicPacket`，不再传“最近 3 次战略调用”的聊天式 transcript；包内包含触发、计划、执行报告、受限记忆、可用更新、预算与压缩观测；
- 在线 LLM 可以提交 `memory_candidates`，但 `MemoryStore` 只把它们记为 `candidate`；必须由离线反馈提供证据、版本和置信度后 `promote`，并支持 `retire` 与按 act/archetype/trigger/tag 检索；
- `SkillLibrary` 支持带版本、前置条件、可执行 `apply`、测试与证据的技能卡；在线阶段只检索可用技能，注册/启停/晋级属于离线或人工流程；
- `HarnessEvolver` 做失败聚类、归因、候选补丁提议和门控记录；`scripts/feedback_evolve.py` 把离线失败报告转成候选 JSON；
- 每轮修改仍写入 `docs/ADAPTATION-LOG.md`；连续 3 轮无进展触发评审、5 轮强制评审。

## 10. 实验分组

新增 H 组作为层级系统，SpireNet 保持 A 组外部上界，原 E 组保留为“纯 LLM”历史对照：

| 组 | 战略层 | 低层执行器 | 用途 |
|---|---|---|---|
| A | 无 | SpireNet v2.2 自身策略 | 专用 RL 上界，只作外部参照 |
| A0 | 无 | 本文策略网格 | 自动化单独能力 |
| A1 | 固定计划 | 本文策略网格 | 给计划但不让 LLM 决策 |
| H | 冻结 LLM + 战略触发器 | 本文策略网格 | 主候选：LLM 战略 + 自动化 |
| E | 冻结 LLM 逐步决策 | 无/确定性工具 | 原纯 LLM 对照，保留历史结果 |

H-clean 组不使用 SpireNet 动作、概率、value 或任何 SpireNet 衍生静态先验（因此必须关闭 `removal-ratings.json` 和蒸馏模型）；A 组只作为最终成绩比较。用户随后批准用 SpireNet 等离线信息加速低层网格优化，因此另设 **teacher-assisted 变体**：只用 `meta-train` 上的教师决策训练静态先验，运行时仍由本地网格执行，不调用 SpireNet、不读取其动作概率或 value。teacher-assisted 结果必须与 clean H/A0 分列，不能混为同一组证据。

必须同时报告：

- 胜率和楼层：看战略层是否带来质量提升；
- LLM 调用/局、墙钟、tokens：看成本是否过关；
- 计划遵循率、触发命中率、无效指令率、计划版本变化：看战略是否真的被执行；
- 自动化单独成绩：看低层网格是否足够强；
- H 的消融：去掉跨幕重规划、去掉卡组计划、去掉路线计划，分别影响什么。

如果 A0 太弱，LLM 战略再正确也落不了地；如果 A0 太强，LLM 又可能变成装饰。这个张力本身就是需要测量的对象，而不是靠一个强外挂执行器绕过。

## 11. 与原研究方案的关系

原方案的底线保持不变：主实验（clean H）不使用 SpireNet 的策略动作，也不让 PPO 权重进入 LLM 决策。新增的 H 组是独立的层级架构，不混入原 E 组；原 E 组的结果仍可用于回答“纯 LLM 执行”的上限和成本问题。teacher-assisted 变体是用户批准的网格加速实验，单独标记为静态先验，不作为 clean H 的上界或替代。

需要同步修订研究方案中的分组表、工具审计和结论口径：

- A 组仍为 SpireNet 外部上界；
- H-clean 组是“LLM 战略 + 本地显式策略网格”的新增层级系统，SpireNet（含其静态卡表）不进入其动作链；
- H-teacher-assisted/A0-teacher-assisted 使用仅在 `meta-train` 上离线蒸馏的静态先验，运行时不调用 SpireNet；其结果与 clean 组分开报告；
- 专用战略模型属于后续独立阶段，不在第一轮直接改权重。

## 12. 已确认的第一版决定

- 低层策略网格采用显式规则 + 手工权重，当前版本 `policy-grid-v0.2`；不读取 SpireNet checkpoint、动作概率或 value；默认启发式读取 SpireNet 静态卡表（teacher-assisted），clean 口径需关闭该表；蒸馏模型是可选、默认关闭，且样本只能来自 `meta-train`；2026-12-29 的 ADAPT-019 已加入 40 维状态特征、状态价值头，ADAPT-020 已把价值头接入确定性重放浅层搜索，但 5 种子 holdout 无收益且成本约 2.46 倍，搜索默认关闭；ADAPT-021 扩容价值头到 h256/128 后验证相关性升到 .5838，搜索仍无收益，默认权重与默认模型选择未变；
- 战略最小触发集合采用“开局 + 幕间 + 计划失效 + 高影响分叉”，另有低置信度与资源阈值的条件触发；
- 每局硬上限 12 次、目标中位数 8 次；预算紧张时保留强制触发，条件触发延后或跳过；
- H 作为新的层级候选，E 保留为历史纯 LLM 对照，A0/A1 用于拆分网格与战略层贡献；
- 计划使用部分合并（partial merge），只有可执行字段发生变化才递增 `revision`；未知字段与非法角色被拒绝。

## 13. 第一版实现与验证（2026-12-28）

实现文件：

- `src/spire_rsi/llm/run_plan.py`：`RunPlan` 六个分区、校验器、默认计划、部分合并与 revision；
- `src/spire_rsi/llm/policy_grid.py`：显式规则网格，覆盖战斗、地图、卡牌奖励、商店、事件、休息、宝藏与卡牌选择；
- `src/spire_rsi/llm/strategy.py`：战略触发、预算保留、LLM JSON 解析、计划应用、失败降级与完整报告；
- `src/spire_rsi/llm/spire_episode.py`：接入 H 调用链，记录 `policy_grid` 决策来源、`plan_revision`、战略触发与调用结果；
- `scripts/eval_llm_val.py`：新增 `--strategy-mode {none,grid,llm}`、`--strategy-max-calls`、`--strategy-fixed-plan`、`--strategy-low-confidence`、`--strategy-reserve`；
- `tests/test_llm_strategy.py`：覆盖计划合并/校验、网格战斗与选牌、战略更新、预算上限和无 LLM 模式。

反馈机制现状：已有 `StagnationTracker`/`AdaptationJournal` 负责每轮门控结果与评审记录，连续 3 轮无进展触发评审、5 轮强制评审；H 第一版的触发阈值、网格权重与契约修改以代码/配置差异进入版本记录，并在 `docs/ADAPTATION-LOG.md` 登记触发证据、控制变量和验证结果。自动权重搜索和自动生成策略插件尚未接入，属于下一阶段，不在第一版声称已完成。

验证记录：

- `PYTHONPATH=src python -m pytest --disable-warnings`：`717 passed`，退出码 0；
- 目标文件 Ruff：`All checks passed!`；
- 纯网格烟测 seed 2000：66 决策、0 LLM 请求、0 token、墙钟 1.927 秒，`LOSS`、floor 5；
- H LLM 烟测 seed 2000（`--strategy-max-calls 4 --max-decisions 120`）：66 决策、1 次战略调用、2,994 token、平均 LLM 11.353 秒、墙钟 13.203 秒，`LOSS`、floor 5；`plan_revision` 0→1，`call_outcomes={"changed": 1}`，无无效调用；
- 首次 LLM 烟测曾因模型把具体牌名写进 `deck.upgrade_order` 被校验器拒绝；随后在提示契约中明确“deck 列表必须是角色词，不是牌名”，重跑后计划成功更新。该调整及前后烟测记录在 ADAPT-017。

边界：以上仅验证 H 调用链可运行、计划可生效及成本路径；单种子结果不构成质量结论。下一步先做 30 个 `meta-val` 种子的 A0/A1/H 对照，再依据门控结果决定触发阈值、网格权重和计划契约的下一轮修改。

## 14. v0.2 实现与验证（2026-12-29）

v0.2 按“一次性落地实现”完成，核心变化是把在线快/慢循环、离线策略学习和离线 Harness 进化分开，并把可修改对象从提示词文本变成带版本的代码/契约/技能/记忆/特征。

实现文件：

- `src/spire_rsi/llm/policy_contract.py`：`LowLevelPolicy` 协议、`PolicyContext`、`PolicyBudget`、`PolicyRouter`、`RouteRule`、`HeuristicGrid`；
- `src/spire_rsi/llm/memory.py`：`MemoryItem`、`MemoryQuery`、`MemoryStore`（candidate/active/retire、检索评分、字符预算）；
- `src/spire_rsi/llm/skills.py`：`Skill`、`SkillLibrary`（版本、前置条件、`apply`、启停、可用性检索）；
- `src/spire_rsi/llm/strategic_packet.py`：`ExecutionReport`、`StrategicPacket`、`StrategicPacketBuilder`（有界观测/记忆/预算/最近调用）；
- `src/spire_rsi/llm/evolve.py`：`DemoBank`、`FailureCase`、`HarnessCandidate`、`HarnessEvolver`（聚类、归因、候选、接受性评估）；
- `src/spire_rsi/llm/entity_features.py`：`entity-hash-v1` 64 维实体身份特征；
- `src/spire_rsi/llm/strategy.py`：接入路由器、记忆、技能、packet builder、执行报告与 `memory_candidates` 解析；
- `src/spire_rsi/llm/policy_grid.py`：支持 `PolicyContext` 与可选实体特征块；
- `scripts/collect_teacher_combat.py`、`scripts/train_combat_mlp.py`：增加 `--entity-features entity-hash-v1` 采集/训练入口；
- `scripts/feedback_evolve.py`：离线失败报告 → 归因候选 JSON（不自动晋级）。

验证记录：

- `PYTHONPATH=src python -m pytest -o addopts= -q --disable-warnings`：`731 passed in 4.15s`，退出码 0，日志 `artifacts/llm-eval/pytest-adapt022.log`；
- 目标文件 Ruff：`All checks passed!`；
- `scripts/feedback_evolve.py` 合成报告烟测：`failures=1 clusters=1 candidates=1`，退出码 0，`gate=not_run`；
- 本轮未启动 30 种子正式评测，未把任何新模块设为默认策略；默认低层动作仍是启发式网格，默认 LLM 慢循环输入已从最近 3 次调用 transcript 改为 `StrategicPacket`。
- ADAPT-023 实体特征消融（meta-train holdout seeds1030–1049，20 局全 0 胜）：clean 11.00；state 11.60；state+entity 11.75；state+context 11.25；state+context+entity 11.60；state→state+entity +0.15（CI [-0.40,0.65]，p=.7130），state+context→+entity +0.35（CI [-0.10,0.90]，p=.3224），未达晋级门槛，实体特征保持可选。

下一步（按优先级）：

1. 补第二低层策略与可复用 active 记忆注入接口，在 `meta-train` holdout seeds 1030–1049 做路由/记忆同种子消融；
2. 为 `memory_candidates` 建立离线证据提升流程，并用 `feedback_evolve.py` 把失败聚类接到候选补丁；
3. 把已验证的特征/策略候选与 clean 启发式、teacher-assisted 启发式分别比较；
4. 只有在 meta-train holdout 稳定后才进入 30 种子 `meta-val` 门控；连续 3 轮无进展触发评审，5 轮强制评审。

## 15. v0.3 低层策略升级（2026-12-29，进行中）

目标：把平均 `furthest_floor` 从约 11.6 提升到 30 以上。ADAPT-024 已确认瓶颈在 COMBAT、CARD_REWARD、SHOP、CARD_SELECT，而不是路由/休息；因此本轮先补低层数据与模型，不继续手调网格权重。

已落地：

- `decision-text-v1` 通用候选特征（256 维，teacher-free，不读取网格分数或教师概率）；
- `scripts/collect_teacher_all.py`：覆盖全部 12 类决策，按 kind 保存 NPZ、状态、实体特征、决策日志与元数据；只接受 meta-train 种子；
- `scripts/train_low_level_policy.py`：每 kind 一个 masked-softmax MLP，支持 state/entity、归一化、验证集选 epoch；
- `DistilledLowLevelPolicy`/`CandidateModel`：显式通过 `SPIRE_LOW_LEVEL_MODEL_DIR` 启用，缺模型或版本不匹配回退启发式网格；默认仍是 `heuristic_grid`；
- 单元测试 `tests/test_decision_features.py` 覆盖特征、模型打分、回退、CARD_REWARD Skip 后的 REWARD 循环防护与 skip-bias（6 passed）。
- 运行时烟测修复：模型在 CARD_REWARD 选 Skip 时，基础网格的 REWARD 会反复重开 Card；已加入跳过状态，跳过卡牌后优先领取药水/遗物/金币，否则离开。seed1030 烟测 1 局完成、77 决策、floor 8、2.23s；仅验证链路，不作性能结论。

执行顺序：

1. 完成 50 个 meta-train 种子（1000–1049）全类型采集；训练 1000–1029，选择用 1030–1049。
2. 先训练 COMBAT 与 CARD_REWARD 专用模型；比较教师 top1 一致率，并在 holdout20 评估 floor。未明显超过 11.6 不晋级。
3. 达到 Act 1 稳定（floor≥17）后，再训练 SHOP/REST/MAP/EVENT/CARD_SELECT；目标 floor≥24。
4. 对瓶颈决策类型做 DAgger：用当前低层策略跑对局，教师标注访问状态，再混合训练；每轮记录数据版本与 floor。
5. 低层接近教师后，再上 whole-turn 搜索/RL/自博弈，目标 floor≥30；clean H 与 teacher-assisted 分列报告。
6. 所有调整写入 `docs/ADAPTATION-LOG.md`；连续 3 轮无进展触发评审，5 轮强制评审。

当前证据：全量采集 50 种子、37,279 决策、10 类；全量模型验证集 top1：COMBAT 0.5422、CARD_REWARD 0.6250、CARD_SELECT 0.4079、SHOP 0.4333、MAP 0.8721、REST 0.8601、EVENT 0.8801、REWARD 0.8034、TREASURE 1.0000、CRYSTAL 0.0000（仅 6 条验证决策）。holdout20 floor：基线 11.6；仅 COMBAT 11.0、仅 CARD_REWARD 9.5、两者 9.8、全 10 类 10.2、非 COMBAT/CARD_REWARD 10.15；全部 0 错误。CARD_REWARD skip-bias 0.2 将模型 skip 从 189/584 调至 234/584（教师 226/584），floor 仅 9.5→9.4（两者 9.8→9.2），未改善。ADAPT-026 第一轮 DAgger 采集 30 种子、4,093 决策、9 类，学生-教师 top1 一致率 66.1%；合并训练后仅 COMBAT 模型 holdout20 **12.55**（max 22），首次超过基线 11.6，但配对差 +0.95、95% CI [-0.951,3.05]、p=0.421，未达统计门槛；CARD_REWARD 9.2、两者 10.75、COMBAT+8 非战斗模型 11.4。默认仍为启发式网格，第二轮仅 COMBAT 学生的 DAgger 正在运行。

## 16. 运行态价值与教师成功轨迹（2026-12-29，ADAPT-029）

用户反馈：需要从成功对局学习卡牌配合、精英准备、战损/药水时机等先验；同时把 HP、金币、牌组、遗物、药水、幕数、楼层映射成可解释的高维价值，观察关键牌/药水到来时通关率的变化（允许非单调）。

本轮落地：

- `src/spire_rsi/llm/run_state.py`：`RunState`/`RunEntity` 从公开表抽取；`encode_run_state` 输出 128 维（16 数值 + 64 卡牌 hash + 32 遗物 hash + 16 药水 hash）并返回 token；`RunStateValueModel` 线性岭回归，`explain` 输出权重×特征贡献和 token 归因。
- `scripts/train_run_state_value.py`：`--target {pwin,value,floor}`、按种子切分、`--kinds`、`--winning-only`。
- `scripts/probe_run_state_value.py`：单条状态价值、Top 贡献、加/减卡牌或药水的反事实差值。
- `scripts/collect_teacher_all.py`：`--execute-teacher` 离线采集教师成功轨迹；`--run-state-log` 每条决策写 128 维向量与可读 token。运行时仍不执行 SpireNet。

结果：

- 教师执行 10 局（1000–1009）：7,167 决策、10 类、9 胜 1 负；产物 `artifacts/llm-eval/teacher-rollouts-1000-1009*`。
- 运行态价值头验证 Pearson r：全部决策 0.1924、仅胜局种子 0.2124、仅战略类 0.1829；标签是教师 `pwin`，不是真实结局。
- CARD_REWARD 反事实重排（255 条）：价值头 Top1 与教师一致率仅 23.9%，被选牌平均预测变化 -0.0009；当前线性 hash 价值头不能直接做选牌排序，只能作为粗粒度战略状态摘要。
- 教师轨迹单独训练 COMBAT h128 holdout20 10.5（max 21）；与 teacher-all 合并后 10.65（max 17）；均低于基线 11.6 与现有候选 12.95，不晋级。
- 全量 pytest 744 passed（退出码 0）；`tests/test_run_state.py` 3 passed；改动文件 Ruff 通过。仅 meta-train，meta-val/test 未触碰。

下一步：

1. 把价值头接入关键牌/药水的反事实评估与战略层 `RunPlan`，先离线验证排序，再考虑在线慢循环。
2. 扩充真实结局种子（不只教师 `pwin` 标签），并加入卡牌配合/遗物/药水的交互特征或显式词表权重，提高解释力。
3. 低层策略仍优先动作列表上下文/DeepSets 或自博弈 RL；不再继续堆同分布教师数据。
