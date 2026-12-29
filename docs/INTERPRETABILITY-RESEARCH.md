# 可解释性研究计划：从运行态价值到可验证的战略解释

日期：2026-12-29
状态：研究立项；不改变默认策略
关联：ADAPT-029、ADAPT-030、M3-04、M3-05

## 1. 结论先行

当前 `run-state-hash-v1` 线性岭回归只能作为**临时基线**，不能作为项目的价值模型或解释系统。它在 10 局教师轨迹上的验证 Pearson r 只有 0.19–0.21，CARD_REWARD 反事实重排与教师一致率只有 23.9%，被选牌的平均预测变化还是负的。问题不是“正则化不够”或“再多几局数据”，而是模型结构本身：

1. **hash 碰撞**：64 个卡牌桶、32 个遗物桶、16 个药水桶把不同实体压到同一维，单卡权重不可读，也无法稳定回答“这张牌带来了什么”。
2. **纯加性**：`w·x` 表达不了卡牌配合，例如力量源 × 多段攻击、易伤源 × 攻击密度、消耗引擎 × 消耗收益、格挡密度 × 生命压力。
3. **标签不是结局**：当前目标是教师 `pwin` 估计，不是真实通关；10 局里只有 1 局失败，无法训练可靠的通关概率或校准。
4. **没有忠实性评估**：现在只看了相关系数和几个 probe，没有 deletion/insertion、稳定性、反事实一致性、校准和 LLM 可用性测试。
5. **反事实不可信**：给牌组加一张牌后重新编码，模型的变化主要来自数值特征和 hash 碰撞，不能证明“这张牌真的提高了通关率”。

因此下一阶段不是继续修线性 hash，而是建立一套**内在可解释模型 + 反事实解释 + 忠实性评估**的研究线。

## 2. 研究问题

- **RQ1 表示**：什么样的公开状态表示，能同时保留卡牌/遗物/药水身份、牌组配合和幕间进度，又不产生 hash 碰撞？
- **RQ2 交互**：如何用可解释的方式表达卡牌配合和非单调效应，例如“头槌 + 全息投影”“力量 + 多段攻击”“消耗 + 抽牌”？
- **RQ3 标签**：如何从真实结局、教师轨迹和反事实候选里得到可信的价值标签？教师 `pwin` 应扮演什么角色？
- **RQ4 评估**：怎样证明解释是忠实的、稳定的、可操作的，而不只是“看起来合理”？
- **RQ5 使用**：LLM 战略层应该看到什么粒度的解释，才能改进 `RunPlan` 而不被冗长解释拖慢或误导？

## 3. 可解释性目标与验收标准

可解释性不是“给每个特征一个权重”，而是同时满足以下目标：

| 目标 | 含义 | 本项目验收方式 |
|---|---|---|
| 预测性 | 价值/胜率预测足够准 | AUC、Brier、log loss、ECE、按幕/楼层分层 |
| 忠实性 | 解释反映模型真正使用的信息 | deletion/insertion、sufficiency/comprehensiveness、扰动一致性 |
| 稳定性 | 换种子/换样本，解释不跳变 | bootstrap Top-k 重合率、不同训练种子解释相关性 |
| 可操作性 | 解释能指导行动 | 关键牌/药水反事实方向正确；LLM 能据此改计划 |
| 紧凑性 | 人和 LLM 能读完 | 每条解释限制概念数、卡牌数、交互数 |
| 校准性 | 预测概率可信 | 可靠性曲线、ECE、Brier；不能只会排序 |
| 因果谨慎 | 不把相关当因果 | 明确区分观测预测、反事实模拟、真实干预 |

## 4. 方法地图

### 4.1 内在可解释模型（优先）

| 方法 | 能表达什么 | 优点 | 局限 | 适配度 |
|---|---|---|---|---|
| 显式词表线性/逻辑回归 | 每张牌、遗物、药水的主效应 | 无碰撞、直接可读、易校准 | 无交互、无阈值 | 必做基线 |
| GAM / EBM | 每个特征的非线性形状函数 | 可画 HP/楼层/牌数曲线；比线性强 | 仍是加性，交互需扩展 | 高 |
| GA2M / 成对交互 GAM | 选定特征对的交互 | 可解释“A×B”协同 | 交互选择需正则/先验 | 高 |
| 因子分解机 FM | 低秩成对交互 | 数据稀疏时能学卡牌配合 | 因子语义需事后解释 | 中高 |
| 概念瓶颈模型 CBM | 先预测人类概念，再由概念预测价值 | 概念可检查、可干预 | 概念定义可能不全 | 高 |
| 决策树/规则列表 | 显式 if-then 规则 | 最直观 | 不稳定、易过拟合 | 辅助诊断 |
| 单调约束模型 | HP↑价值↑、某些资源↑价值↑ | 符合常识、可审计 | 约束可能过强 | 中 |

### 4.2 事后解释（用于对照和诊断）

- **SHAP / Shapley**：适合表格模型，能给出局部/全局归因；但特征多时计算贵，相关特征下不稳定，不能替代内在可解释模型。
- **LIME**：局部线性代理，易实现；稳定性差，适合探索，不适合作为最终解释。
- **Integrated Gradients / 梯度归因**：适合神经网络价值头；需要基线和路径，解释是否忠实要验证。
- **TCAV / 概念探针**：检查隐层是否编码“力量”“消耗”“格挡”等概念；适合诊断神经网络，不直接给玩家解释。
- **稀疏自编码器/字典学习**：从隐层学稀疏特征，适合机制解释；当前模型太小，暂不作为主线。
- **反事实解释**：回答“加这张牌/喝这瓶药/走这条路，价值会变多少”；最贴近用户需求，但必须有可信模型和候选状态生成。

### 4.3 因果与干预

- 观测数据只能支持“相关/预测”，不能直接声称“这张牌导致通关率提高”。
- 可行干预：
  1. 在真实对局中做随机或配对选择（成本高）；
  2. 在模拟器中做同种子反事实重放（需要 host 支持快照/重置）；
  3. 离线反事实只作为“模型预测”，必须标注为预测而非事实。
- 评估因果主张时，优先用同种子配对、同状态分支和真实结局，而不是只看向量扰动。

## 5. 推荐架构：概念瓶颈 + 显式词表 + 稀疏交互

### 5.1 第一层：公开概念抽取

从公开状态和卡牌/遗物/药水元数据抽取人类可读概念，例如：

- 生存：`hp_fraction`、`max_hp`、`block_density`、`healing_relic_count`、`potion_count`
- 输出：`attack_density`、`upgrade_fraction`、`average_cost`、`high_cost_count`、`zero_cost_count`
- 机制：`strength_source_count`、`vulnerable_source_count`、`weak_source_count`、`multi_hit_count`、`aoe_count`、`draw_count`、`energy_count`、`exhaust_count`、`self_damage_count`
- 牌组结构：`deck_size`、`curse_count`、`power_count`、`skill_count`、`attack_count`
- 进度/资源：`act_index`、`total_floor`、`gold`、`relic_count`、`elite_count`
- 交互概念：`strength_x_multihit`、`vulnerable_x_attack`、`exhaust_x_payoff`、`block_x_low_hp`、`upgrade_x_attack`

概念定义必须版本化、可单元测试，并保留“概念由哪些牌/遗物贡献”的归因。

### 5.2 第二层：价值模型

候选顺序：

1. **显式词表逻辑回归/GAM 基线**：卡牌/遗物/药水用显式 ID，不用 hash；主效应 + 概念主效应。
2. **GA2M / 稀疏成对交互**：只允许预定义或高置信的交互对，例如机制对、关键牌对；用 L1/组稀疏控制数量。
3. **因子分解机**：当交互对太多、数据稀疏时，用低秩因子学配合；因子维度作为解释辅助。
4. **概念瓶颈模型**：先预测概念，再由概念预测价值；对比“概念→价值”和“原始特征→价值”的性能差。
5. **神经网络上界 + 事后解释**：只作为性能上界和解释对照，不作为默认模型。

所有模型都输出校准后的胜率/价值，并报告校准误差。

### 5.3 第三层：解释接口

每个战略状态输出：

- 当前价值/胜率及置信区间；
- Top 概念贡献（正/负）；
- Top 卡牌/遗物/药水主效应；
- Top 交互对（例如“力量源 × 多段攻击”）；
- 反事实：加/减某张牌、某瓶药水、某件遗物的预测变化；
- 不确定性/分布外提示：当前状态是否超出训练分布；
- 一句可执行建议（由战略层生成，不由价值模型直接下命令）。

### 5.4 第四层：LLM 战略层

`StrategicPacket` 只接收紧凑解释，不接收原始 128 维向量。LLM 可以：

- 读取“当前最影响价值的 3 个概念/卡牌/交互”；
- 请求少量反事实查询（例如“如果拿 Headbutt 会怎样”）；
- 把解释转成 `RunPlan` 的 deck/route/resources 调整；
- 在线只写 candidate，离线再评估是否晋级。

## 6. 数据与标签计划

当前最大短板是标签，不是模型：

1. **真实结局**：继续用教师或自博弈跑完整局，记录最终 `result`、最高楼层、Boss 结果；目标至少 100 局，最好覆盖多个角色/Ascension。
2. **状态-结局对**：每个决策记录公开 `RunState`、候选动作/卡牌、实际选择、最终结局；用于训练胜率/价值。
3. **反事实候选**：CARD_REWARD/SHOP/EVENT 记录所有候选牌/遗物/药水，便于离线反事实排序。
4. **教师 pwin 只作辅助**：可作为稠密辅助标签或预训练，但最终校准和评估以真实结局为主。
5. **分层评估**：按幕、楼层、HP 区间、牌组大小、是否精英/Boss 分层，避免模型只学会“楼层越高越接近胜利”。

## 7. 实验矩阵与门槛

| 实验 | 模型 | 目的 | 主要指标 |
|---|---|---|---|
| E0 | 当前 hash 线性 | 基线/失败对照 | r、Brier、ECE、反事实排序 |
| E1 | 显式词表线性 | 去碰撞收益 | 同上 |
| E2 | GAM/EBM | 非线性形状 | 同上 + 形状合理性 |
| E3 | GA2M/FM | 卡牌交互 | 同上 + 交互稳定性 |
| E4 | 概念瓶颈 | 概念可读性 | 概念准确率、概念→价值性能 |
| E5 | MLP + SHAP/IG | 性能上界/事后解释对照 | 预测性能、忠实性、稳定性 |

门槛建议：

- 预测：在真实结局数据上 Brier/ECE 明显优于 E0，且不牺牲 AUC；
- 忠实性：Top-k 解释删除后价值预测变化显著大于随机删除；解释重建（sufficiency）误差可接受；
- 稳定性：bootstrap Top-k 重合率达标，不同种子解释方向一致；
- 反事实：关键牌/药水方向与教师/人类先验一致率达到预设阈值；
- 可用性：LLM 带解释 vs 不带解释的离线 `RunPlan` 质量提升，且 token/延迟在预算内；
- 未达标不进入默认策略，不进入 meta-val。

## 8. 分阶段路线图

### Phase 0：研究立项与评估协议（本轮）

- 完成本文件；
- 明确“可解释性”验收标准；
- 将 `run-state-hash-v1` 标记为仅基线，不再扩展。

### Phase 1：数据与表示

- 增加真实结局采集（100+ 局）；
- 实现显式卡牌/遗物/药水词表；
- 实现公开概念抽取器与概念归因；
- 记录 CARD_REWARD/SHOP 的全部候选。

### Phase 2：模型 bake-off

- E1–E5 同数据、同 split、同指标；
- 产出每个模型的可解释性报告；
- 选出 1–2 个候选，不直接改默认。

### Phase 3：解释评估

- deletion/insertion、sufficiency/comprehensiveness；
- bootstrap/种子稳定性；
- 反事实一致性；
- 校准曲线；
- 小规模 LLM 可用性实验。

### Phase 4：战略层接入

- 只把紧凑解释放进 `StrategicPacket`；
- 离线 A/B：带解释 vs 不带解释的 `RunPlan`；
- 通过后再考虑 meta-val 30 种子门控。

### Phase 5：反馈与迭代

- 每轮记录 ADAPT；
- 连续 3 轮无进展触发评审，5 轮强制评审；
- 失败结果同样保留，避免重复走同一条路。

## 9. 风险与反模式

- **用 SHAP 代替可解释模型**：SHAP 解释的是黑盒近似，不是模型本身；高相关特征下不稳定。
- **概念泄漏**：概念不能使用隐藏牌序、未来节点、教师概率或 value。
- **把教师 pwin 当真实通关率**：教师很强且样本偏正，容易学到“几乎都赢”。
- **只优化解释好看**：解释必须通过忠实性和决策效用，不是只让人满意。
- **交互爆炸**：卡牌两两交互数量大，必须用先验、组稀疏或低秩约束。
- **因果过度声称**：离线反事实是模型预测，不是真实因果效应；真实因果需要干预实验。
- **解释过载**：LLM 战略层只需要 Top-k 概念/卡牌/交互和少量反事实，不要塞完整向量。

## 10. 参考文献（选读）

- Rudin, C. (2019). Stop explaining black box machine learning models for high stakes decisions and use interpretable models instead. *Nature Machine Intelligence*.
- Lou, Y., Caruana, R., Gehrke, J., & Hooker, G. (2013). Accurate intelligible models with pairwise interactions. *KDD*.
- Caruana, R., et al. (2015). Intelligible models for healthcare: Predicting pneumonia risk and hospital 30-day readmission. *KDD*.
- Lundberg, S. M., & Lee, S.-I. (2017). A unified approach to interpreting model predictions. *NeurIPS*.
- Ribeiro, M. T., Singh, S., & Guestrin, C. (2016). “Why should I trust you?” Explaining the predictions of any classifier. *KDD*.
- Sundararajan, M., Taly, A., & Yan, Q. (2017). Axiomatic attribution for deep networks. *ICML*.
- Koh, P. W., et al. (2020). Concept bottleneck models. *ICML*.
- Kim, B., et al. (2018). Interpretability beyond feature attribution: Quantitative testing with concept activation vectors (TCAV). *ICML*.
- Rendle, S. (2010). Factorization machines. *ICDM*.
- Wachter, S., Mittelstadt, B., & Russell, C. (2017). Counterfactual explanations without opening the black box. *Harvard Journal of Law & Technology*.
- Doshi-Velez, F., & Kim, B. (2017). Towards a rigorous science of interpretable machine learning. *arXiv:1702.08608*.
- Jacovi, A., & Goldberg, Y. (2020). Towards faithfully interpretable NLP systems: How should we define and evaluate faithfulness? *ACL*.
- Adebayo, J., et al. (2018). Sanity checks for saliency maps. *NeurIPS*.
- Cunningham, H., et al. (2023). Sparse autoencoders find highly interpretable features in language models. *arXiv:2309.08600*.

## 11. 立即可执行的下一步

1. 在 `run_state.py` 旁新增 `run_concepts.py`：显式词表 + 概念抽取 + 概念归因；不读取隐藏信息。
2. 新增 `scripts/collect_run_outcomes.py`：采集真实结局、候选卡牌/遗物/药水，写入 JSONL。
3. 新增 `scripts/train_interpretable_value.py`：至少实现显式线性、GAM/EBM、概念瓶颈三个模型；FM/GA2M 作为第二批。
4. 新增 `scripts/evaluate_explanations.py`：deletion/insertion、稳定性、反事实一致性、校准。
5. 在 `docs/ADAPTATION-LOG.md` 记录每轮结果；未过门槛不进入默认策略。

## 12. 本轮进展（ADAPT-031）

已落地：

- `src/spire_rsi/llm/run_concepts.py`：30 个公开概念、`card_concepts`/`extract_concepts`/`encode_concepts`/`concept_sources`、`ExplicitRunVocabulary`（无 hash 碰撞）。
- `src/spire_rsi/llm/run_state.py`：新增 `run_state_from_summary`。
- `scripts/collect_run_outcomes.py`：把 run-state/decisions/episodes 连接为带真实 `result`/`win` 与候选标签的 JSONL。
- `scripts/train_interpretable_value.py`：实现 `explicit`、`concepts`、`concept_explicit` 三种可解释模型，支持 `win`/`pwin` 目标。
- `scripts/evaluate_explanations.py`：全局系数、Top 贡献、deletion/random-deletion 曲线。

首轮结果（10 局、7,167 行、9 胜 1 负；同一 split、教师 `pwin` 目标）：

| 模型 | 验证 Pearson r | 说明 |
|---|---:|---|
| 线性 hash | 0.2132 | 失败基线 |
| 显式词表 | 0.1739 | 223 列，小样本过拟合 |
| 概念模型 | **0.4350** | 30 个公开概念，当前最佳 |
| 概念+显式 | 0.1687 | 显式 ID 拖累 |
| 概念成对交互 | 0.0569–0.2035 | 465 维交互过拟合，不晋级 |
| 分箱概念 GAM（3/5/8 箱） | 0.3119/0.3575/0.3377 | 当前样本下低于线性概念模型 |

真实 `win` 目标已扩充到 100 局（1000–1099，93 胜 7 负，76,399 行；训练 1000–1049、验证 1050–1099）。验证结果：

| 模型 | 验证 AUC | Brier | ECE |
|---|---:|---:|---:|
| 概念模型 | 0.4966 | 0.0718 | 0.0346 |
| 显式词表 | 0.4714 | 0.0807 | 0.0754 |
| 概念+显式 | 0.4686 | 0.0807 | 0.0753 |
| 5 箱概念 GAM | 0.4563 | 0.0723 | 0.0370 |

训练集 AUC 0.88–0.999，验证集接近随机，说明 93:7 的结局分布和 7 个失败局仍不足以训练可靠通关率模型。

随后做 action-noise 校准（单独标注 policy/noise）：noise 0.01 为 7 胜 3 负；noise 0.02 的 58 局为 47 胜 11 负、42,778 行；noise 0.03 为 9 胜 1 负（10 局）；noise 0.04 为 **28 胜 22 负（50 局，30,721 行）**；noise 0.05 为 0 胜 10 负；0.1/0.2 全负。noise 0.04 的真实 `win` 模型（训练 1000–1029、验证 1030–1049；训练 14 负、验证 8 负）：

| 模型 | 验证 AUC | Brier | ECE |
|---|---:|---:|---:|
| 概念模型 | 0.5901 | 0.2141 | 0.0704 |
| 显式词表 | 0.4257 | 0.3490 | 0.3095 |
| 概念+显式 | 0.4235 | 0.3496 | 0.3099 |
| 5 箱概念 GAM | **0.6059** | 0.2187 | 0.1026 |

4% 噪声提供了目前最平衡的真实结局数据；概念/GAM 验证 AUC 约 0.59–0.61，仍低于训练集，但已明显好于纯教师 100 局的接近随机结果。显式词表严重过拟合，不晋级。解释忠实性（概念模型，13,044 行）：Top-1 删除 0.2422 vs 随机 0.0330；Top-3 0.1751 vs 0.0665；Top-5 0.1544 vs 0.0884；Top-10 0.1454 vs 0.1261。

### 100 局复评（ADAPT-036）

4% 噪声扩到 100 局（1000–1099，56 胜 44 负，62,038 行；训练/验证各 28 胜 22 负）：

| 模型 | 验证 AUC | Brier | ECE |
|---|---:|---:|---:|
| 概念模型 | 0.5832 | 0.2268 | 0.0700 |
| 3 箱概念 GAM | 0.5657 | 0.2265 | **0.0612** |
| 5 箱概念 GAM | 0.5638 | 0.2328 | 0.0994 |
| 8 箱概念 GAM | 0.5847 | 0.2368 | 0.0995 |
| GA2M 成对概念（L2 0.1） | **0.5961** | 0.2640 | 0.1802 |

概念模型综合最稳；GA2M 排序最好但校准差；GAM 3 箱 ECE 最好但 AUC 低。无模型达到晋级门槛。校准显示低分段欠自信、高分段过度自信；分幕 AUC 0.537/0.535/0.578。反事实选牌 Top1 仅 26.5%，被选牌平均变化 -0.0055；HP +10 单调率 100%。Top-10 稳定性 Jaccard 0.43–0.54、预测相关 0.78–0.88。LLM 可用性代理：带概念信号 8/8，无信号 7 个有效回答中 6 个正确（小样本）。

### 校准与独立稳定性（ADAPT-037）

校准：基础模型 1000–1024，校准集 1025–1049，评估集 1050–1099：

| 方法 | Brier | Log loss | ECE | AUC |
|---|---:|---:|---:|---:|
| 原始 | 0.2300 | 0.6675 | 0.0940 | 0.5892 |
| Platt | 0.2229 | **0.6441** | 0.0625 | 0.5892 |
| Temperature (T=1.05) | 0.2295 | 0.6641 | 0.0933 | 0.5892 |
| Isotonic | **0.2218** | 0.6906 | **0.0454** | 0.5927 |

Platt 最均衡；isotonic Brier/ECE 最好但 log loss 变差；temperature 几乎无改善。独立切分稳定性（1000–1029、1030–1059、1060–1089 训练，1090–1099 验证）：Top-10 Jaccard **0.11–0.33**、权重 Pearson -0.18–-0.05、预测 Pearson 0.29–0.37。100 局仍不足以让解释跨独立样本稳定，暂不接入战略层。

### 正则、特征选择与独立卡牌排序（ADAPT-038）

全 30 概念加 L2 0.5 后验证 AUC 0.5881、Brier 0.2178、log loss 0.6265、ECE 0.0126；L2 1.0 的 ECE 0.0110；L2 10 的 ECE 0.0099 但 Brier 0.2213。强正则显著改善校准。

特征选择（L2 0.5）：

| 子集 | AUC | Brier | Log loss | ECE |
|---|---:|---:|---:|---:|
| top5 | 0.5985 | 0.2168 | 0.6242 | 0.0076 |
| **top8** | **0.6021** | **0.2163** | **0.6227** | 0.0099 |
| top10 | 0.5992 | 0.2167 | 0.6238 | 0.0100 |
| top15 | 0.5986 | 0.2168 | 0.6241 | 0.0101 |
| top20 | 0.5940 | 0.2173 | 0.6251 | 0.0118 |

最佳 top8 特征为 `relic_count`、`act_index`、`total_floor`、`hp_fraction`、`deck_size`、`upgrade_fraction`、`potion_count`、`self_damage_count`；主要仍是资源/进度，卡牌机制交互贡献弱。top8 独立切分 Top-5 Jaccard 0.667、权重 Pearson 0.04–0.30、预测 Pearson 0.92–0.96；预测更稳，单个权重仍不稳。

独立 CARD_REWARD 排序模型（100 局、2,397 决策、平均 5 候选、h128/64）验证 teacher top1 **63.67%**，明显高于概念模型反事实的 26.5%。选牌应由专门候选排序模型处理，运行态价值头不直接给单卡打分。

### 200 条 4% 噪声轨迹（ADAPT-039）

由于 meta-train 只有 1000–1099 共 100 个种子，新增 100 局是同一批种子的第二条噪声轨迹（`action_noise_seed=1`），不是 100 个新种子。总计 200 条轨迹、123,987 行、118 胜 82 负；训练 1000–1049 为 60 胜 40 负，验证 1050–1099 为 58 胜 42 负。

| 模型 | 验证 AUC | Brier | ECE |
|---|---:|---:|---:|
| 概念 top8 + L2 0.5 | **0.6154** | **0.2027** | 0.0216 |
| 全 30 概念 + L2 0.5 | 0.6108 | 0.2032 | 0.0236 |
| 3 箱 GAM | 0.5545 | 0.2179 | 0.0882 |
| GA2M 成对概念 L2 0.1 | 0.6029 | 0.2380 | 0.1492 |

独立稳定性（1000–1029、1030–1059、1060–1089 训练，1090–1099 验证）：Top-5 Jaccard 0.43–0.67；权重 Pearson 0.48/0.21/-0.12；预测 Pearson 0.93–0.98。预测稳定性略升，权重稳定性仍差；同种子第二条噪声轨迹没有带来质变。若要真正提升独立稳定性，需要更多独立种子或更强结构先验。
