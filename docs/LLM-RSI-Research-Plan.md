# LLM + RSI 逼近 SpireNet PPO：研究方案与实施计划

- 版本：v0.6（H 组升级到 v0.2 四循环 Harness；新增可插拔低层策略、受限记忆、技能库、离线反馈进化与实体特征；clean H 不使用 SpireNet，教师蒸馏先验另设为 teacher-assisted 变体；v0.3 低层候选模型已完成首轮评估，DAgger 第一轮 COMBAT 候选首次超过基线）
- 日期：2026-12-29
- 状态：M0 端到端基线已跑通；E-seed 30 局结果、门控与成本基线已归档；H 组 v0.2（LLM 战略层 + 可插拔低层策略 + 受限记忆/技能 + 离线进化）已实现并通过 737 项单元测试；ADAPT-023 实体特征 holdout 消融未达晋级门槛，尚未做 30 局正式评测；ADAPT-024 完成全决策类型教师一致性诊断；ADAPT-025 完成全类型教师采集（50 种子、37,279 决策、10 类）、`decision-text-v1` 通用特征、按 kind 的低层候选模型训练与 `DistilledLowLevelPolicy` 适配，并修复 CARD_REWARD Skip 后的 REWARD 循环；首轮全量模型 holdout20 floor 未超过基线 11.6，默认策略未改变；ADAPT-026 第一轮 DAgger 采集 4,093 决策、9 类，仅 COMBAT 候选 holdout20 **12.55**（max 22），首次超过基线 11.6，但配对差 +0.95、CI [-0.951,3.05]、p=0.421，未达统计门槛，默认策略未改变；第二轮仅 COMBAT 学生的 DAgger 正在运行。
- 目标环境：STS2 v0.114.0 + SpireAdvisor v1.7.4 / SpireNet v2.2
- 主实验对象：冻结 LLM + Harness-RSI
- 对照上界：SpireNet v2.2（专用 RL 系统）

---

## 0. 摘要

本研究要回答的核心问题不是“LLM 能否超过 SpireNet”，而是：

> 在把 SpireNet 视为强上界的前提下，冻结的通用 LLM 能否通过语言层的递归自我改进（RSI），在可接受的评测成本内缩小与专用 RL 系统的差距，并把这种改进迁移到未见角色、卡牌、遗物、事件和规则变化上？

为此，主实验采用：

```text
冻结基础 LLM
+ 可编辑 Harness（提示词 / 技能 / 记忆 / 工具策略 / 控制流）
+ 快速环境评测器
+ 外层 RSI 编排器（失败挖掘、候选生成、统计门控、谱系归档）
```

SpireNet 在本研究中承担三个角色：

1. **强基线**：专用 RL 系统的性能上界；
2. **快速模拟器**：复用其 Rust 规则引擎与批量接口；
3. **可选特权裁判**：在单独实验组中使用其 value / critic 提供密集信号。

主实验组不使用 SpireNet 的策略动作，也不让 PPO 权重参与 LLM 的决策；否则测到的是混合系统，不是“通用 LLM + RSI”的能力。

---

## 1. 研究边界

### 1.1 研究范围

- 游戏：Slay the Spire 2（STS2）当前可用版本与 SpireAdvisor 兼容版本。
- 模型观测：SpireNet v2.2 发布说明确认使用 `Calc6r4` 结构化观测，`reset_flags=134216475`（不是 Calc6r6 的 `268434203`）。
- 模型：SpireNet v2.2 作为专用 RL 上界。
- LLM：火山网关 `deepseek-v4.1-flash`（`reasoning_effort=xhigh`，temperature 0），第一阶段冻结权重。
- 改进对象：语言层 harness，不修改游戏规则、不修改模拟器、不修改 LLM 权重。
- 评测：公开观测、合法动作、固定预算、配对种子、三份数据隔离。

### 1.2 明确不作为主实验的内容

- 用 SpireNet 的策略/价值直接替 LLM 选择动作；
- 在 LLM 主臂中混入 PPO 训练出的动作概率；
- 直接微调 LLM 权重（作为后续独立阶段，不在第一阶段）；
- 跨游戏泛化结论（第一阶段只研究 STS2 内的角色/内容/规则泛化）；
- 用真机 UI 操作替代快速模拟器完成大规模评测。

### 1.3 预期与贡献

短期内，LLM + RSI 在绝对胜率上大概率低于 SpireNet。研究的价值在于：

1. 量化“通用语言系统 + RSI”与专用 RL 系统的差距；
2. 测量差距在不同角色、内容、规则切片上的变化；
3. 测量 RSI 的收益、成本、持久性和失败模式；
4. 验证 SpireNet 的快速模拟器/价值信号能在多大程度上降低 RSI 的评测成本，以及引入什么偏差。

---

## 2. RSI 调研结论与设计依据

本地 RSI 调研覆盖了近期 RSI 相关工作（见 `rsi-survey/`）。与本研究直接相关的结论如下：

### 2.1 主要路线

| 路线 | 代表工作 | 对本案的启示 |
|---|---|---|
| 冻结模型 + 可编辑 harness | HGM-Dual、MGM、Guard、Meta-Harness 等 | 优先做语言层 RSI，成本低、可复现、适合隔离变量 |
| 统计门控与持久性验证 | TRUST、Third Eye、GUARD | 游戏胜负噪声大，必须用置信区间和更新后复测 |
| 双环快慢系统 | System-One RSI、JevRSI | 高频执行与低频改进分离，适合交互任务 |
| 权重级 RSI | BaseRSI | 成熟后再做，第一阶段不把权重更新引入主实验 |
| RSI 成本核算 | RSI Tax | 验证成本通常占主导，必须报告总成本与简单基线 |

### 2.2 关键证据

- **验证成本占主导**：RSI Tax 发现验证成本可占 RSI 总成本的 74.8%–93.6%；受上限约束的经验笔记（bounded notes）经常能匹配复杂 RSI。因此实验必须保留 bounded notes 基线。
- **即时增益会衰退**：Third Eye 发现按即时效用选出的更新，在继续更新后可能失效；因此需要更新后复测。
- **统计门控有效**：TRUST 用多重检验把劣质更新接受率从约 45.59% 压到 2.78%。游戏对局噪声更高，更需要配对种子和门控。
- **错误条件化编辑优于随机编辑**：失败类型聚类、定向补丁、祖先谱系能减少无效更新。
- **双环合理**：高频快速执行 + 低频推理改进，避免每步调用大模型。

### 2.3 设计决定

1. 主实验采用 **冻结 LLM + 双环 Harness-RSI**。
2. 外环只修改 harness，权重与环境保持固定。
3. 每次只做一个原子编辑，保留父版本和失败原因。
4. 使用 `meta-train` / `meta-val` / `test` 三份数据隔离。
5. 至少保留零样本、bounded notes、best-of-N、SpireNet 四类对照。
6. 所有候选都要记录 RSI 成本，包括失败候选。
7. PPO 价值/critic 只进入独立的“加速 RSI”实验组。
8. 外环必须有停滞反馈：连续 3 轮没有候选晋级就触发评审，连续 5 轮升级为必须修改或停止；每次适配修改先写入 [ADAPTATION-LOG.md](ADAPTATION-LOG.md)，不静默改框架。

---

## 3. 研究问题与假设

### RQ1：差距有多大？

在相同角色、相同 Ascension、相同测试集下，冻结 LLM + harness RSI 与 SpireNet v2.2 的胜率差距是多少？

- H1a：RSI 候选在 `meta-val` 上稳定超过零样本。
- H1b：RSI 候选在 `meta-val` 上稳定超过 bounded notes。
- H1c：主实验组在 `test` 上保留提升，但仍低于 SpireNet。

### RQ2：泛化是否成立？

RSI 带来的提升能否迁移到未见角色、未见卡牌/遗物/事件、更高 Ascension 或版本变化？

- H2a：过程性改进（合法动作检查、数值计算、资源守恒）在未见内容上保留。
- H2b：依赖特定卡牌名称或 seed 的提示词规则在 OOD 上退化。
- H2c：RSI 的 OOD 收益与 in-distribution 收益并不一致，需要分开报告。

### RQ3：PPO 的快速模拟器与价值信号能否加速 RSI？

- H3a：Rust 批量运行时可以显著降低环境评测成本。
- H3b：SpireNet 的 value/critic 可以作为密集预筛信号，减少完整对局评测次数。
- H3c：这种教师信号会在未见内容上引入偏差，需要单独审计。

### RQ4：RSI 的成本是否值得？

- H4a：RSI 的总成本（生成 + 验证 + 失败候选）高于简单 baseline 的成本。
- H4b：只有当 RSI 的持久收益超过同等成本的 best-of-N 或 bounded notes 时，RSI 的复杂度才成立。

---

## 4. 总体架构：双环 Harness-RSI

```text
┌──────────────────────── 内环：执行与采样 ────────────────────────┐
│                                                                  │
│  Public Frame ──► State Serializer ──► 冻结 LLM + Harness        │
│                                          │                       │
│                       skills / memory / tools / control flow      │
│                                          ▼                       │
│                                    JSON action                   │
│                                          │                       │
│                               Legal Action 校验                   │
│                                          │                       │
│                              NativeBatchEnv / Game                │
│                                                                  │
└──────────────────────────────┬───────────────────────────────────┘
                               │ rollout
                               ▼
┌──────────────────────── 外环：RSI 改进 ──────────────────────────┐
│  Trajectory Store ──► Failure Mining ──► Diagnosis               │
│         ▲                                      │                 │
│         │                                      ▼                 │
│  Archive / Lineage ◄── Gate ◄── Evaluator ◄── Candidate Harness  │
│         │                         ▲                              │
│         └───────── next round ────┘                              │
│                                                                  │
│  可选分支：PPO Value / Critic ──► 预筛或密集评分（单独实验组）     │
└──────────────────────────────────────────────────────────────────┘
```

### 4.1 内环：执行器

#### 输入

- 公开状态：角色、血量、能量、手牌、牌堆、遗物、敌人意图、楼层、节点类型、可选奖励等；
- 合法动作列表；
- 当前 harness 版本；
- 可选的历史经验 / 技能检索结果。

#### 模型接口

- 冻结 LLM；
- 输入使用统一的文本序列化格式；
- 输出使用严格 JSON schema；
- 动作必须映射到合法动作 ID；
- 解析失败、超时、未知动作都记录为 `invalid_action`，并执行固定回退策略；
- base 模型阶段加入 few-shot 与 grammar-constrained decoding，避免 RSI 被格式问题主导。

#### Harness 组成

| 组件 | 内容 | 是否允许 RSI 修改 |
|---|---|---|
| 系统提示 | 身份、目标、输出格式、通用原则 | 是 |
| 技能库 | 可检索的策略、检查清单、战斗/路线原则 | 是 |
| 记忆 | 受上限约束的失败经验、规则摘要 | 是 |
| 工具策略 | 何时调用计算器、击杀线检查、有限搜索 | 是 |
| 控制流 | 先检查致命、再检查防御、再选牌的决策顺序 | 是 |
| 状态摘要模板 | 将公开状态压缩成文本的格式 | 是，但需版本化审计 |
| 采样参数 | temperature/top_p 等 | 第一阶段固定 |
| 模型权重 | 冻结 | 否 |
| 模拟器/游戏规则 | 固定 | 否 |
| PPO 权重/动作 | 主实验不使用 | 否 |

#### 工具

工具只使用规则和公开信息：

- 合法动作枚举；
- 伤害、格挡、击杀线计算；
- 牌堆/弃牌堆/抽牌概率计算；
- 有限深度搜索（若纳入某一实验组）；
- 文本规则解析与卡牌文本检索。

工具审计：

- 不读取隐藏抽牌顺序、RNG 内部状态、评测 seed；
- 不调用 SpireNet 策略网络；
- 不硬编码 `if seed == ...` 或评测集特定规则；
- 所有工具版本与 harness 版本绑定。

### 4.2 外环：RSI 编排器

#### 执行步骤

1. **Rollout**：用当前 harness 在环境上采集轨迹；
2. **Failure Mining**：按失败类型聚类；
3. **Diagnosis**：定位是格式、数值、目标选择、资源管理、路线、长线规划还是知识缺失；
4. **Propose**：生成候选编辑；
5. **Atomic Edit**：一次改一个组件，生成可审计 diff；
6. **Multi-fidelity Eval**：先少量种子筛选，再对候选扩大样本；
7. **Statistical Gate**：置信区间、关键切片、非回归；
8. **Archive**：记录父版本、修改、评测、成本、失败原因；
9. **Promote / Reject**：晋级或淘汰；
10. **Persistent Check**：晋级后继续更新若干轮，确认收益是否保留。

#### 停滞反馈与适配修改（M2-00）

“进展”只由 M2-03 的统计门控判定：在 `meta-val` 的配对种子上，至少一个候选按预注册主指标改善且未触碰护栏指标，才能晋级为下一轮 incumbent。候选“看起来更好”但未通过门控，仍记为一轮无进展。

- 连续 3 轮无进展：触发 `REVIEW`，停止生成下一轮，完成一次适配评审并记录到 [ADAPTATION-LOG.md](ADAPTATION-LOG.md)。
- 连续 5 轮无进展：触发 `MANDATORY_REVIEW`；不允许选择原样继续，必须修改 harness/观测、修改评测方法、升级到独立模型或 PPO 教师实验臂，或停止。
- 若所有候选胜率都为 0、胜率区间无法区分，可在阶段开始前登记平均 `furthest_floor` 为临时诊断主指标；任何主指标切换也要先写入台账，禁止事后挑指标。
- 泄漏、test 种子访问、评测协议退化不等阈值，立即评审。严重问题触发时，该候选不得晋级。
- 选择“修改 harness”后无进展计数清零；选择“原样继续”保留计数；选择“停止”终止该流程。每次评审记录触发类型、依据、选择、改动的 ADAPT 编号和验证计划。
- 适配顺序是**观测与动作接口 → 技能/失败挖掘 → 评测吞吐 → 基座或 PPO 教师实验臂**；每次只改变一个变量，保留未改动的对照臂。修改基座或样本参数不得伪装成同一条 `frozen LLM` 曲线。

#### 失败类型

建议至少区分：

- 格式/解析失败；
- 非法动作；
- 数值计算错误（伤害、格挡、能量）；
- 目标选择错误；
- 资源管理错误（药水、金币、遗物选择）；
- 路线/节点选择错误；
- 卡牌奖励选择错误；
- 长线构筑错误；
- 对规则文本理解错误；
- 随机性管理错误；
- 超时/预算耗尽。

#### 候选编辑类型

- `prompt`：系统提示、任务提示、输出约束；
- `skill`：新增/修改/删除一条可检索技能；
- `memory`：追加/压缩/淘汰经验笔记；
- `tool_policy`：增加/修改工具调用规则；
- `control_flow`：调整决策顺序；
- `serializer`：调整公开状态摘要；
- `retrieval`：调整技能检索和记忆召回策略。

禁止候选引用：

- 评测 seed 或评测集 ID；
- 隐藏抽牌顺序、未来随机事件；
- 未公开的 SpireNet 动作标签；
- 评测结果中的未来信息。

### 4.3 数据划分

| 数据划分 | 用途 | RSI 可访问 | LLM 可访问 |
|---|---|---|---|
| `meta-train` | 采集失败轨迹、生成候选 | 是 | 执行时使用 |
| `meta-val` | 候选筛选、门控 | 是（只读结果） | 执行时使用 |
| `test` | 最终报告 | 否 | 只在最终评测时使用 |
| `OOD-test` | 角色/内容/规则泛化报告 | 否 | 最终评测 |

同一 seed 不得跨划分复用。测试集在 RSI 阶段保持封存。

---

## 5. 环境与 SpireNet 使用方式

### 5.1 三层区分

| 层 | 是否通用 | 说明 |
|---|---|---|
| RSI 外环 | 通用方法与任务逻辑 | 候选生成、评测、门控、归档可迁移 |
| 环境适配器 | 任务相关 | 状态、动作、奖励、终局定义 |
| 环境 host | STS2 专用 | 公开路径是 C# `SpireHost`（驱动未修改的 `sts2.dll`）；私有 `fast_native_runtime` 是可选加速路径，不是公开仓库的依赖 |
| SpireNet 模型/权重 | STS2 专用 | 观测 schema、tokenizer、动作空间、1207 模块、隐藏信息 critic 都与 STS2 绑定 |

结论：RSI 方法是环境无关的；实验实例是 STS2 专用的；SpireNet 是专用 RL 系统，不是通用环境。

### 5.2 SpireNet 快的来源

从本地代码可以确认：

1. **无渲染 host**：公开 C# `SpireHost` 驱动未修改的 `sts2.dll`（TestMode），去掉渲染/UI 等待；私有 `fast_native_runtime` 另提供 ABI v2 的批量 reset / step / release。公开仓库不含该 DLL；旧本地测试包装器见 [test_calc6r6_model.py](../../spire-advisor/server/tests/test_calc6r6_model.py)。
2. **紧凑观测**：结构化二进制 `Frame`，没有渲染、场景树和 UI 等待。
3. **GPU 批量前向**：[model.py](https://github.com/YuuLuo/spirenet/blob/v2.2/py/spire/model.py) 中的 `GraphRunner` 使用 CUDA Graph、bf16、批量化；注释提到最多 256 的 batch 以及 CUDA Graph 对 CPU launch 开销的消除。
4. **训练期特权 critic**：[critic.py](https://github.com/YuuLuo/spirenet/blob/v2.2/py/spire/critic.py) 说明 critic 可以看到隐藏抽牌顺序，而 policy 的 `Sample` 不可以看到；这是训练期不对称 critic。
5. **可能的搜索/专家迭代**：[model.py](https://github.com/YuuLuo/spirenet/blob/v2.2/py/spire/model.py) 中存在 `include_pwin` / `pwin_logit` 路径，说明训练可能不只是 vanilla PPO；具体组成要看 `spire.train`。

一句话：SpireNet 快在“无渲染游戏 host + 多进程/批量环境 + GPU 批量前向”，不是每一局游戏都在现场训练策略。

### 5.3 运行时的必要组件

公开路径需要的不是 Rust 编译器本身，而是：

- STS2 v0.114.0 游戏文件与 C# `SpireHost`（`SpireHost.exe --serve`）；
- 匹配的 `vocab` / `catalog`；
- 匹配的 `reset_flags`（Calc6r4：`134216475`）；
- Python 侧 `HostConfig` / `RealHostSpec`、`Frame` 解析、状态序列化、动作解码；
- 批量 host 包装器；
- 奖励/终局/角色/模式配置。

可选的私有原生路径还需要：

- 匹配版本的 `fast_native_runtime` 二进制；
- ABI v2 接口：`ft_create_v2`、`ft_batch_run_v2` 等；
- 基于 `_NativeCaptureBatch` 的 `NativeBatchEnv`。

训练还需要：

- `spire.train` 或等价训练代码；
- PPO 配置；
- PyTorch / CUDA；
- 模型权重与优化器状态；
- 训练与评测的版本锁定。

SpireAdvisor v1.7.4 发布包提供与 v2.2 权重匹配的推理包（`infer.py` / `spire/` / `AdvisorEngine`），公开 SpireNet v2.2 源码提供 `py/spire/train.py` 与 C# `SpireHost`。本机已将 v0.114.0 游戏文件、Calc5/Calc6 观测编码和 reset flags 补丁组合起来，真实 SpireHost 已能加载六个 v2.2 checkpoint 并完成 A10 对局；`fast_native_runtime` 仍是可选私有加速路径，不阻塞公开 `SpireHost` 路径。LLM 侧的“公开帧 → 文本 → 选合法动作 → host step”闭环已实现（`src/spire_rsi/llm/spire_obs.py`、`spire_episode.py`、CLI `llm-eval`），只读取公开表与合法动作行，不加载 SpireNet 策略输出；已完成 10 决策烟测，整局结果与成本仍在测量。

### 5.4 RSI 可利用的部分

#### 直接利用

- 批量模拟器：批量 reset / step，返回观测与结果；
- 快速评测器：候选 harness 的大量对局；
- 困难局面/课程生成：稀有节点、高难度战斗、长线构筑；
- 匹配 PPO 基线的重训环境（若需要严格 OOD 对照）。

#### 可选利用（独立实验组）

- SpireNet value/critic 作为密集预筛信号；
- SpireNet 动作作为蒸馏标签（属于蒸馏组，不属于 RSI 主组）；
- PPO 训练出的策略作为“教师”生成课程；
- 用 value 估计 regret，减少完整对局评测。

#### 瓶颈

- LLM 调用是秒级，PPO 前向是毫秒级；
- 模拟器快不会自动让 LLM 变快；
- RSI 的评测吞吐取决于“跨对局批量推理 + 工具化 + 调用频率”；
- 若 LLM 每步调用，端到端 RSI 的成本会显著高于 PPO；
- 进入端到端实验前，先测 **单局 LLM 调用次数** 和 **模拟器吞吐**。

### 5.5 当前产物与提供方式（2026-12-26）

| 产物 | 当前状态 | 位置 / 提供方式 |
|---|---|---|
| SpireNet v2.2 源代码 | 已获取 | `vendor/spirenet/`；`py/spire/train.py` 为训练入口 |
| v2.2 `vocab.json` / `catalog.json` | 已获取并校验 | `runtime/vocab/spirenet-v2.2/` |
| SpireNet v2.2 checkpoint | 已获取并校验 | 六个 `.pt` 在 `runtime/models/spirenet-v2.2/`；也可用 `SPIRE_MODELS_DIR` |
| 匹配 v2.2 的推理包 | 已获取 | `vendor/spire-advisor-server/`，来自 SpireAdvisor v1.7.4 release `server/` |
| Calc5/Calc6 SpireHost | 已构建并验证 | `vendor/spirenet/host/dist/20261226-145511-rsi-v22-calc6b/` |
| `fast_native_runtime.dll` | 可选，非必需 | 公开源码/发布包不含；有则放到 `runtime/bin/fast_native_runtime.dll` 或设置 `SPIRE_FAST_RUNTIME`，没有则走 `SpireHost` |
| STS2 v0.114.0 游戏文件 | 已准备 | `vendor/spirenet/host/game/`；来自本机 `artifacts/incoming/sts2-v0.114.0` |
| LLM | 已配置并烟测通过 | `configs/dsh-volcano-gateway.yaml`；key 由 `scripts/with_dsh_gateway.ps1` 从 DSH 凭据映射 |

已确认的 v2.2 观测与权重元数据：

- `Calc6r4`，`reset_flags = 134216475`，ABI v2；
- 六个角色各一个 EMA `.pt`；`SpireAdvisor` v1.7.2+（推荐 v1.7.4）；
- 官方发布：<https://github.com/YuuLuo/spirenet/releases/tag/v2.2>，整包 `STS2-v0.114.0-A10-six-roles-1207ctrl-20261203.zip`（520,072,036 bytes）。

Checkpoint 文件名与 SHA-256（来自 v2.2 release notes）：

| 角色 | 文件 | SHA-256 |
|---|---|---|
| Ironclad | `IRONCLAD-s49r4-h18-v97070-ema.pt` | `c79ee4cafc1fa5939378eabb4855670184c4fb885fea640bbd6e367475a60222` |
| Silent | `SILENT-s59r4-h18-v244774-ema.pt` | `a9637cc156e593df3516bb838cb0419f587d638efc31b201f68efeeb9175c96c` |
| Regent | `REGENT-s58r4-h15-v64618-ema.pt` | `d8a02d6ed8370731739ac248924414367459fa8af1c27417aafcd4839eafd2b7` |
| Necrobinder | `NECROBINDER-s50r4-h12-v107696-ema.pt` | `db5b4ef330d0ef63f8ec53ec2eb7ad482ee8f5698b85a9b84c4bf5827fd02b6b` |
| Defect | `DEFECT-s48d12-h15-v104813-ema.pt` | `7ccd0b179b1835032d69410c169a5781e6501cc06481e1cb747172b28cf1225f` |
| Fool | `FOOL-s44fr4-h15-v255133-ema.pt` | `579f2cad5bc2076ba39a35d7050fe924ad33d67e2e74370f56037322ac9d52c0` |

默认路径不需要 `fast_native_runtime.dll`：公开 SpireNet v2.2 的训练/评测通过 C# `SpireHost` 驱动未修改的 `sts2.dll`，需要 STS2 v0.114.0 游戏安装目录、.NET 9 SDK，并按 `vendor/spirenet/host/README.md` 构建。本次已从 SpireAdvisor v1.7.4 移植 Calc5/Calc6 观测编码，并在 `ProtocolServer.cs` 中允许 reset flags bit 25/26，从而让 SpireHost 真正加载 v2.2 权重。该 DLL 只是另一条私有加速路径；若手上有生成 v2.2 权重的原始 Windows 目录，可复制与 `v0.114.0-rc11b-calc6r4` 对应的 `fast_native_runtime.dll` 做吞吐对比。公开 `SpireHost` 与私有 runtime 的接口和批量能力不同，需分别测吞吐；当前未测私有路径。

---

## 6. 实验分组

| 组别 | 执行器 | 评测信号 | 说明 |
|---|---|---|---|
| A | SpireNet v2.2 | 自身策略 | 专用 RL 性能上界；只作外部参照 |
| A0 | 无战略层 + 本地策略网格 | 游戏结果 | 低层自动化单独能力 |
| A1 | 固定 RunPlan + 本地策略网格 | 游戏结果 | 有计划但不让 LLM 在线决策 |
| H | 冻结 LLM 战略触发 + 本地策略网格 | 游戏结果 | 新增层级候选：LLM 负责流派/卡组/路线/资源，网格负责原子动作 |
| B | 冻结 LLM，零样本 | 游戏结果 | 性能下限 |
| C | 冻结 LLM + bounded notes | 游戏结果 | 经验记忆基线 |
| D | 冻结 LLM + prompt/skill RSI | 游戏结果 | 主实验：只演化语言 harness |
| E | 冻结 LLM + 完整 harness RSI + 确定性工具 | 游戏结果 | 原纯 LLM 增强版；H 不并入此组 |
| F | E + PPO value/critic 作为评测信号 | 游戏结果 + `V(s)` | PPO 辅助 RSI，单独报告 |
| G | 冻结 LLM + PPO 动作蒸馏 | 游戏结果 | 蒸馏上界/诊断，不属于 RSI 主实验 |
| P | 现成 Agent harness 产品（DSH / Codex / MiniMax） | 游戏结果 + 工具轨迹 | 外部效度对照，单独报告，不并入 A–G/H 主表 |

H-clean 组的控制链是 `公开战略快照 -> 冻结 LLM -> RunPlan 增量 -> 本地策略网格 -> 合法原子动作`。网格是显式规则/手工权重，不读取 SpireNet 的 checkpoint、动作概率或 value；SpireNet 不在 H-clean 的动作链中。注意 v0.2 默认启发式读取 SpireNet 发布的静态 `removal-ratings.json` 卡表，因此默认口径是 teacher-assisted；H-clean 必须设置 `SPIRE_GRID_STATIC_RATINGS=0` 且不加载蒸馏模型。2026-12-29 的能力层试验（状态特征、状态价值头、DAgger）均为 teacher-assisted，记录在 ADAPT-019；其中 DAgger 模型 meta-val30 平均 floor 12.0667、0 胜，尚不满足正式晋级与 0 胜问题。ADAPT-020 进一步把价值头接入确定性重放浅层搜索，meta-train holdout5 上无收益、墙钟约 2.46 倍，搜索默认关闭，未进入 meta-val；ADAPT-021 将价值头容量扩至 h256/128，验证相关性升至 .5838，但搜索 holdout 仍无收益。ADAPT-022 将 H 升级为四循环 v0.2：在线慢循环只读 `StrategicPacket`，低层由 `PolicyRouter` 选择可插拔策略，在线记忆只写 candidate，技能与代码补丁只离线晋级，并新增 `entity-hash-v1` 64 维实体特征采集/训练入口；这些新模块默认均未接入，需先在 meta-train holdout 消融。ADAPT-023 在 meta-train holdout seeds1030–1049 完成实体特征消融：clean 11.00、state 11.60、state+entity 11.75、state+context 11.25、state+context+entity 11.60，全部 0 胜；state→state+entity +0.15（CI [-0.40,0.65]，p=.7130），state+context→+entity +0.35（CI [-0.10,0.90]，p=.3224），未达晋级门槛，实体特征保持可选。路由/记忆消融尚未具备第二低层策略与可复用 active 记忆来源。ADAPT-024 进一步在 holdout5 上量化教师一致性：COMBAT 44.1%、CARD_REWARD 27.8%、SHOP 35.2%、CARD_SELECT 37.7%，瓶颈集中在战斗与卡牌/商店决策；holdout20 全部 Act 1，12 次死于精英，平均 floor 11.6。ADAPT-025 据此先补全决策类型教师轨迹与低层候选模型：新增 256 维 `decision-text-v1`（不读网格分数/教师概率）、`collect_teacher_all.py`、`train_low_level_policy.py` 与显式启用的 `DistilledLowLevelPolicy`；50 个 meta-train 种子采集完成，共 37,279 条决策、10 类。全量模型验证集 top1：COMBAT 0.5422、CARD_REWARD 0.6250、CARD_SELECT 0.4079、SHOP 0.4333、MAP 0.8721、REST 0.8601、EVENT 0.8801、REWARD 0.8034、TREASURE 1.0000、CRYSTAL 0.0000（仅 6 条验证决策）。holdout20 floor：基线 11.6；仅 COMBAT 11.0、仅 CARD_REWARD 9.5、两者 9.8、全 10 类 10.2、非 COMBAT/CARD_REWARD 10.15；全部 0 错误。CARD_REWARD skip-bias 0.2 将模型 skip 从 189/584 调至 234/584（教师 226/584），但 floor 仅 9.5→9.4（COMBAT+CARD_REWARD 9.8→9.2），未改善。结论：行为克隆的局部一致率未转化为实际 floor，需转向学生状态上的 DAgger；ADAPT-026 已给 `collect_teacher_all.py` 增加 `--model-dir`，学生执行、教师标注，并启动 30 个训练种子的采集。A 与 H-clean 的差距用于量化“层级架构 + 通用 LLM 战略”相对专用 RL 的差距，不能被解释为 H 借用了上界模型。

用户批准用 SpireNet 等离线信息加速低层网格优化，另设 `H-teacher-assisted` / `A0-teacher-assisted` 消融：只使用 `meta-train` 种子上的 SpireNet 教师决策训练静态 MLP/线性先验，或读取 SpireNet 静态卡表，运行时不调用 SpireNet，也不读取其动作概率或 value。该变体的数据来源、种子范围与门控结果必须单列；clean 组必须关闭静态卡表和任何教师先验。此前误用 `meta-val` 种子 2000–2004 训练的模型已标记为污染样本并废弃，不能进入任何证据表。

ADAPT-029 的运行态价值实验显示线性 hash 的验证相关性仅 0.19–0.21、CARD_REWARD 反事实重排仅 23.9%，不足以承担“可解释高维价值”的目标。ADAPT-030 因此新增 [`INTERPRETABILITY-RESEARCH.md`](INTERPRETABILITY-RESEARCH.md)：系统研究显式词表、GAM/EBM、GA2M、因子分解机、概念瓶颈、规则/树、单调约束、SHAP/LIME/IG/TCAV/SAE 与反事实解释，并规定预测性、忠实性、稳定性、可操作性、校准和因果谨慎六类验收标准。下一阶段以真实结局标签和公开概念抽取为前提，先做可解释模型 bake-off，未过门槛不进入默认策略或 meta-val。

### 6.1 必做对照

- **B 零样本**：固定 prompt，无记忆、无 RSI；
- **C bounded notes**：只允许追加/压缩经验笔记，不复复杂技能、工具和控制流；
- **D/E RSI**：同预算下比较不同 harness 复杂度；
- **best-of-N**：相同推理预算下多采样，防止“RSI 只是多花了推理”；
- **A SpireNet**：专用系统上界；
- **H 分层系统**：与 A0（仅网格）、A1（固定计划 + 网格）、E-seed（历史纯 LLM）分开报告；验证战略层是否带来增益，以及成本是否落在 8/12 次调用预算内；
- **P 组现成 Agent harness**：DSH、Codex、MiniMax 作为外部效度对照，单独报告。

### 6.2 推荐消融

- prompt-only vs prompt+skill；
- 无工具 vs 有确定性工具；
- 无门控 vs 统计门控；
- 无持久性复测 vs 有持久性复测；
- base LLM vs instruct LLM（作为独立模型组，不混在同一主表）；
- 纯结果评测 vs PPO value 预筛（F 组）；
- 完整 harness RSI vs 简单 bounded notes；
- H：去掉跨幕重规划、去掉卡组计划、去掉路线计划，分别比较；A0/固定计划 A1 作为下界；
- v0.2 新增消融：实体哈希特征开关、策略路由（纯启发式/按阶段路由/按置信度路由）、记忆（关闭/只读/允许在线候选）、技能库（关闭/只读）、离线反馈候选（不晋级/晋级前门控），以及 plan follow rate、trigger precision、invalid instruction rate、memory hit/precision、candidate skill pass/regression rate；

### 6.3 现成 Agent harness 产品对照（P 组）

主表 A–G 使用仓库内可版本化的 harness；为了让结果能回答“现成 Agent 产品在 STS2 上表现如何”，增加 P 组作为外部效度对照。P 组独立统计，不并入 A–G 主表。

| 子组 | harness（固定版本） | 模型选择 | 对照目的 |
|---|---|---|---|
| P-DSH | DSH Desktop Beta | 产品默认模型；支持时追加同一 `deepseek-v4.1-flash` 子臂 | 与开发代理同源的通用 Agent harness |
| P-Codex | Codex Agent/CLI | 产品默认模型；支持时追加同一模型子臂 | 代码 Agent 产品对照 |
| P-MiniMax | MiniMax Agent | 产品默认模型；支持时追加同一模型子臂 | 另一家 Agent 产品对照 |

统一协议：

1. 固定产品版本、模型 ID、系统提示、工具 schema、上下文/超时/重试配置，并把快照写入 manifest；升级版本必须新建批次。
2. 只通过一个受限适配器（MCP/CLI）暴露 SpireHost 的公开状态、合法动作和 `step`；不提供 shell、文件读取、网络、评测种子编号、`meta-train`/`meta-val`/`test` 标签、SpireNet 动作概率或 value。
3. 使用同一 STS2 版本、SpireHost dist、`reset_flags`、角色和难度；先做单局烟测和泄漏检查，再在 `meta-val` 的配对种子上正式运行。`test` 保持封存。
4. 每个子组记录胜率、Wilson 95% CI、非法动作、工具调用/失败次数、token 或费用、墙钟延迟和模型/产品版本。产品使用默认模型时标记为“整产品系统”，不能把产品差异归因于 harness；只有同模型子臂才作为较干净的 harness 对照。
5. P 组结果与 A（SpireNet）、B–E（自写 harness）分表报告；P 组轨迹不作为 RSI 候选的训练或验证材料。

---

---

## 7. 评测协议

### 7.1 主指标

- **held-out test 胜率**；
- 平均到达层数；
- Boss 胜率；
- 平均血量损失；
- 非法动作率；
- 单局平均 LLM 调用次数；
- 单局 token 数；
- 单局平均实际耗时。

### 7.2 三种预算曲线

1. **相同环境交互量**：每方消耗相同模拟对局数；
2. **相同实际耗时**：同一硬件、同一模型服务下比较；
3. **相同总成本**：LLM token、RSI 验证、GPU/CPU 时间合并计算。

三条曲线分别回答样本效率、部署可行性和经济性。

### 7.3 泛化评测

- **留一角色**：五个角色上做 RSI，第六个角色作为未见测试；
- **未见内容**：留出部分卡牌、遗物、事件或组合；
- **Ascension 提升**：测试更高难度；
- **版本/Mod**：测试规则和内容分布变化（在版本兼容前提下）。

如果继续使用 v2.2 权重作为固定上界，需要说明它可能已经见过全部角色和内容；严格 OOD 对照需要用同一快速环境按相同训练集重训 PPO。

### 7.4 统计方法

- 配对种子；
- 胜率置信区间（bootstrap）；
- 预先登记主指标和最小有效差异；
- 多候选比较时使用校正（例如 Holm 或 Benjamini-Hochberg，按实验设计固定）；
- 门控规则：主指标提升且关键切片无显著回退；
- 测试集只在最终阶段使用；
- 报告淘汰率、接受后回退率、持久性保留率。

### 7.5 RSI 成本（RSI Tax）

每个候选记录：

- 失败轨迹数量；
- 生成 token；
- 验证 token；
- 完整评测对局数；
- 失败候选成本；
- 墙钟时间；
- 最终每提升 1 个百分点胜率的成本。

主表必须同时报告“胜率”和“总成本”，只报胜率的结果不作为结论。

### 7.6 公平性与防泄漏

- LLM 只看到公开观测和合法动作；
- 不向 LLM 提供隐藏抽牌顺序、RNG seed、未来事件；
- 主实验不使用 SpireNet 动作概率；
- 同一份测试集不参与候选生成；
- 候选 harness 经过静态检查，禁止引用 seed/test ID/隐藏字段。
- 所有实验使用同一版本、同一角色/难度配置；
- PPO 对照注明是否使用特权 critic、是否使用搜索/ExIt；
- 将 SpireNet 描述为“专用 RL 系统”，避免把它等同于“纯 PPO 算法”。

---

## 8. 实施计划

### 8.1 目录建议

```text
work/spire-advisor/
  docs/
    LLM-RSI-Research-Plan.md       # 本文档
  experiments/
    llm_rsi/
      README.md
      configs/
      adapters/
        native_batch_env.py
        public_state.py
      harness/
        zero_shot/
        bounded_notes/
        rsi/
      evaluators/
      runners/
      analysis/
      logs/
```

### 8.2 里程碑

#### M0：环境与吞吐基线（部分完成）

已完成：游戏文件准备、Calc5/Calc6 SpireHost 构建、v2.2 权重加载、真实整局基线（六角色 seed 11 / A10，全部 WIN）、`spirenet-eval` 封装与结果落盘；LLM 公开帧文本化、合法动作解码与 `llm-eval` 单局循环已实现，并通过 10 决策烟测。

待完成：LLM 整局结果与耗时/成本统计、批量 reset/step 包装器、环境 decisions/秒与内存基准。

任务：

- 取得 STS2 v0.114.0 游戏文件并构建公开 C# `SpireHost`；`fast_native_runtime` 仅作为可选加速路径；
- 确认 `spire.train`（已在 `vendor/spirenet/py/spire/train.py`）；
- 实现 `SpireHost` 适配器；若另有私有运行时，再基于 `_NativeCaptureBatch` 实现 `NativeBatchEnv`；
- 对齐 `vocab` / `catalog` / `reset_flags`（v2.2 已对齐）；
- 用 `SpireHost` 做观察帧与 `vocab` / 动作解码的 parity 测试；
- 测环境 decisions/秒、games/小时、单局 LLM 调用次数。

验收：

- 批量 reset / step / release 可运行；
- 与现有 Frame 解析一致；
- 无非法动作泄漏；
- 输出基准报告（环境吞吐、延迟、内存）。

#### M1：LLM 协议与基线

任务：

- 实现公开状态序列化；
- 实现 JSON 动作 schema 与合法性校验；
- 实现日志 schema；
- 跑零样本和 bounded notes；
- 测量 invalid rate、token、延迟；
- 实现 P 组现成 Agent harness 适配器，至少完成 DSH、Codex、MiniMax 中可用产品的 `meta-val` 对照；不可用产品单列阻塞原因。

验收：

- 连续跑通一批对局；
- 日志字段完整；
- 基线结果有置信区间；
- 能估算 RSI 每轮成本；
- P 组与 A–G 主表分开报告，明确产品版本、模型、工具轨迹和泄漏边界。

#### M2：最小 RSI 闭环

任务：

- 失败挖掘；
- 原子编辑；
- 候选评测；
- 统计门控；
- 谱系归档；
- 三份数据隔离。

验收：

- 某个 RSI 候选在 `meta-val` 上超过 bounded notes；
- 在 `test` 上保留收益；
- 报告完整 RSI Tax；
- 更新后复测，记录持久性。

#### M3：PPO 辅助与严格对照

任务：

- 接入 SpireNet value/critic；
- 标记 F 组为 PPO-assisted；
- 做教师偏差审计；
- 条件允许时，用同环境重训匹配 PPO 基线；
- 比较纯 RSI 与 PPO-assisted RSI 的评测成本。

验收：

- 评测成本下降幅度可量化；
- 未见内容上的偏差有报告；
- 主表与辅助表分开。

#### M4：OOD 与规模扩展

任务：

- 留一角色；
- 未见卡牌/遗物/事件；
- Ascension 与版本切片；
- 若后续扩展到多游戏，为每个环境实现独立适配器。

验收：

- 报告 in-distribution 与 OOD 的差距；
- 明确哪些能力迁移、哪些依赖特定内容；
- 给出最终研究结论。

### 8.3 预计节奏

| 阶段 | 预计工作量 | 前置条件 |
|---|---|---|
| M0 | 3–5 个工作日 | 运行时与训练接口可用 |
| M1 | 3–5 个工作日 | M0 完成 |
| M2 | 1–2 周 | M1 完成 |
| M3 | 1–2 周 | SpireNet value/critic 可用 |
| M4 | 2–4 周 | M2/M3 稳定 |

时间按实验复杂度估计，不作为交付承诺。

---

## 9. 风险与应对

| 风险 | 影响 | 应对 |
|---|---|---|
| STS2 游戏文件或 Calc5/6 host 版本不匹配 | 默认快速评测启动受阻 | 已准备 v0.114.0 与本地补丁 dist（`20261226-145511-rsi-v22-calc6b`）；换版本时重新构建并校验哈希 |
| 私有 `fast_native_runtime` 缺失或版本不匹配 | 只影响可选加速路径 | 不阻塞公开 `SpireHost` 路径；有 DLL 再单独验证 ABI v2 与吞吐 |
| LLM 单局调用次数过高 | RSI 成本过高、样本量不足 | 跨对局批量推理、工具化、宏观决策、技能编译 |
| 奖励稀疏、胜负噪声大 | RSI 选错候选 | 配对种子、置信区间、多保真评测、持久性复测 |
| RSI 过拟合测试集 | 结论失真 | 三份划分、封存 test、候选静态审计 |
| PLM 教师偏差 | PPO-assisted 组虚高 | 单独报告、真实结果复验、OOD 审计 |
| 工具或提示词泄漏隐藏信息 | 比较不公平 | 工具审计、字段白名单、隐藏信息检查 |
| base 模型格式能力弱 | RSI 被格式修复占据 | few-shot、grammar-constrained decoding、独立 instruct 组 |
| 测试分布与 PPO 训练分布不一致 | 泛化结论不成立 | 重训匹配 PPO baseline；或明确标注为专用上界 |
| 运行环境版本漂移 | 复现困难 | 版本锁定、配置哈希、每轮记录 git/模型/运行时摘要 |

---

## 10. 待确认事项（2026-12-26 更新）

已确认：STS2 v0.114.0 与公开 `SpireHost` 已就绪（含 Calc5/6 补丁）；六个 v2.2 checkpoint 已校验；主实验 LLM 为火山网关 `deepseek-v4.1-flash`（`reasoning_effort=xhigh`）并已烟测；本机无 CUDA，基线走 CPU。

仍需确认：

1. 若要用私有 `fast_native_runtime` 做吞吐对比，其路径、版本与 ABI；不用则保持公开 `SpireHost`；
2. `spire.train` 已取得，训练配置与可用算力是否投入；
3. 六个 checkpoint 的 value/critic 头是否直接可用于 F 组，以及是否愿意额外重训匹配 PPO 基线；
4. LLM 预算、并发上限与超时策略；
5. 主实验的角色、Ascension、模式集合；
6. 首批 `meta-train` / `meta-val` / `test` 的种子范围。

---

## 11. 参考与本地证据

### 本地代码

- [SpireAdvisor README](../../spire-advisor/README.md)
- [Calc6r6 原生运行时测试包装器](../../spire-advisor/server/tests/test_calc6r6_model.py)
- [训练期 critic 与隐藏抽牌顺序说明](https://github.com/YuuLuo/spirenet/blob/v2.2/py/spire/critic.py)
- [模型与 GraphRunner / 搜索相关代码](https://github.com/YuuLuo/spirenet/blob/v2.2/py/spire/model.py)
- SpireNet v2.2 训练入口：`vendor/spirenet/py/spire/train.py`
- SpireNet v2.2 公开 Host 构建说明：`vendor/spirenet/host/README.md`

### RSI 调研

- `rsi-survey/rsi.txt`
- `rsi-survey/batch1.txt` – `rsi-survey/batch4.txt`

### 论文线索

- Third Eye：持久性 RSI 评估
- RSI Tax：RSI 验证成本与 bounded notes 基线
- TRUST：统计门控与多重检验
- GUARD：回归保护与执行前检查
- HGM-Dual：错误条件化与谱系感知编辑
- System-One RSI / JevRSI：双环快慢系统
- BaseRSI：权重级 RSI

---

## 12. 结论

这项研究的正确主架构是：

> **冻结通用 LLM + 可审计的 Harness-RSI；SpireNet 作为强基线、快速模拟器和可选的特权裁判。**

RSI 的外环可以保持任务无关，但实验评测器必须适配 STS2。SpireNet 本身也不是只靠 Rust 工具链就能运行：它需要版本匹配的规则引擎、观测/动作 schema、词表、Python 模型栈和 checkpoint。

启动顺序建议为：

1. **先解决 M0 运行时与吞吐测量**；
2. 再建立 LLM 协议、日志和基线；
3. 然后做最小 RSI 闭环；
4. 最后加入 PPO 辅助和泛化实验。

M0 的真实运行时已跑通（v0.114.0 游戏 + Calc5/6 SpireHost + v2.2 权重，六角色 seed 11 / A10 全部终局 WIN）；剩余重点是 LLM 公开帧单局闭环、吞吐/成本测量，以及按三份划分开展 RSI 对照。评测成本仍决定样本规模。
