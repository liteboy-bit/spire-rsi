# AIow | STS2 AI Assistant 与公开 Benchmark

日期：2026-12-30
来源：
- Mod 页面：https://workshop.apricityx.top/mod/2868840/3856723951
- 官方游戏内 Mod（AIow）：Workshop ID `3856723951`
- 公开 benchmark：https://sts2bench.com
- 模型详情：`/api/v1/models/sts2research_regent_v550_unified_v115_greedy`
- Replay 索引：`/api/v1/models/sts2research_regent_v550_unified_v115_greedy/replays`

## Mod 本体

AIow | STS2 AI Assistant 是一个纯托管 C# 的游戏内神经网络助手，支持全部 6 个角色，要求 BaseLib v3.4.10+ 和游戏 v0.115.0+。它提供：

- F4 Top-1 提示：高亮推荐卡牌、目标、药水、选牌、地图、商店、休息、事件选项；
- 实时顶栏胜率；
- F5 单机自动游玩，1.0x–8.0x，支持即时停止；
- 顶部工具栏与 BaseLib 设置；
- 匿名 run summary 上传，默认开启，可在 `Settings > AIow > Share anonymous data` 关闭。

它不是 LLM 外部 Agent，也没有给外部程序提供 HTTP/MCP 控制接口；它是游戏内最终用户助手。

## 公开 benchmark：AIow v6 unified

`sts2bench.com` 的 leaderboard 中有 AIow v6 unified 的条目（提交 ID `sts2research_regent_v550_unified_v115_greedy`）：

| 指标 | 值 |
|---|---:|
| 角色 | REGENT |
| 模式 | standard_a10 |
| 游戏/模拟器 | v0.115.0 / sts2-rs |
| 参数量 | 14,286,646 |
| 训练步数 | 364,929,262 |
| 推理类别 | policy_only |
| Runs | 5000 |
| Wins | 4873 |
| Win rate | **97.46%** |
| 95% CI | 96.99%–97.86% |
| 平均楼层 | 48.48 |
| Checkpoint | `v6_6char_joint_ppo_v550_sfx.pt` |
| 架构 | BatchFrameNetV5 (6-Char Unified) + DC/TC v2 + HP-Dist + L_det |

生存率：

- Act 1 存活率：98.86%
- Act 2 存活率：98.28%
- Act 3 / 通关率：97.46%
- 总失败 127 局：Boss 85、Elite 36、Monster 6
- 主要击杀者：AEONGLASS_BOSS 15、PHROG_PARASITE_ELITE 13、VANTOM_BOSS 13、QUEEN_BOSS 12、TEST_SUBJECT_BOSS 10

这张表说明：**AIow 的公开 benchmark 不是“没有胜率”，而是 Workshop 页面没写，benchmark 站点给出了 v6 unified 的 5000 局数据。**

## 卡牌统计

该 submission 的 detail 含 564 张卡牌的 `offered / picked / pick_rate / picked_win_rate / not_picked_win_rate / win_rate_lift / deck_win_rate` 等字段。

高 `win_rate_lift` 卡牌（按 lift 排序）：

| Card | Offered | Picked | Pick rate | Win-rate lift |
|---|---:|---:|---:|---:|
| FLASH_OF_STEEL | 89 | 65 | 73.03% | +12.50pp |
| PANACHE | 111 | 52 | 46.85% | +8.47pp |
| PINPOINT | 15 | 2 | 13.33% | +7.69pp |
| FAN_OF_KNIVES | 18 | 3 | 16.67% | +6.67pp |
| PURITY | 102 | 8 | 7.84% | +6.38pp |
| UP_MY_SLEEVE | 19 | 2 | 10.53% | +5.88pp |
| PREP_TIME | 100 | 1 | 1.00% | +5.05pp |
| HAZE | 22 | 2 | 9.09% | +5.00pp |
| BACKSTAB | 23 | 2 | 8.70% | +4.76pp |
| BLUR | 24 | 2 | 8.33% | +4.55pp |

高出现率卡牌：

| Card | Offered | Picked | Pick rate | Win-rate lift |
|---|---:|---:|---:|---:|
| KNOW_THY_PLACE | 7492 | 5273 | 70.38% | -0.55pp |
| GLOW | 7350 | 3504 | 47.67% | +0.19pp |
| COSMIC_INDIFFERENCE | 7329 | 3597 | 49.08% | -0.09pp |
| SPOILS_OF_BATTLE | 7209 | 3492 | 48.44% | -0.49pp |
| GATHER_LIGHT | 7119 | 3177 | 44.63% | -0.45pp |
| PHOTON_CUT | 7087 | 3259 | 45.99% | -0.12pp |
| COLLISION_COURSE | 6842 | 2168 | 31.69% | -0.39pp |
| BEGONE | 6744 | 1780 | 26.39% | +0.82pp |

注意：这些是 Regent / v6 unified benchmark 的统计，不能直接当作 Ironclad 的卡牌先验；但其统计口径（pick rate、win-rate lift、deck win rate、按幕/层分解）可以直接借鉴。

## 对我们项目的启示

1. **AIow 是专用策略模型，不是 LLM 战略层**。它 97.46% 的 A10 成绩来自 14M 参数的统一策略网络 + 搜索/推理，而不是逐动作 LLM。
2. **卡牌排序需要独立模型**。我们的概念模型反事实选牌 Top1 只有 26.5%，而独立 CARD_REWARD 排序模型已到 63.67%；AIow 的 `win_rate_lift` 进一步证明单卡效应可以量化，但必须用足够大的样本和角色内数据。
3. **评估协议应该向 benchmark 对齐**：5000 局量级、95% CI、平均楼层、分幕存活率、Boss/Elite 死亡原因、卡牌/遗物 pick rate 与 win-rate lift。我们当前的 100–200 局数据只能作为开发集，不能作为最终结论。
4. **AIow Mod 不能直接作为 H 的运行时执行器**：它没有公开 HTTP/MCP 控制 API，只有 F4/F5 和游戏内 UI；它更适合作为：
   - 外部上界/参照；
   - 评估口径模板；
   - 面向玩家的最终展示层；
   - 公开 benchmark 数据源。
5. **可尝试的外部利用**：把 AIow 的公开 card/relic 统计作为 Regent 的外部先验，验证我们的卡牌排序/运行态价值头在共享卡牌和共享机制上的方向；但必须先解决角色/版本/数据分布对齐，不能直接把 Regent 的 lift 加到 Ironclad 模型里。

## 下一步建议

- 在 `sts2bench.com` 的公开数据上做一次 **外部验证**：用 AIow 的 `win_rate_lift` 与我们的卡牌排序模型在共享卡牌/机制上的排序做相关性分析。
- 如果只做 Ironclad，先收集 Ironclad / 6 角色各自的数据，避免跨角色先验污染。
- 复刻 AIow 的报告格式：win rate + CI、avg floor、act survival、death causes、card pick rate/win-rate lift。
- 继续把 AIow 当作外部上界，不把它的内部模型接入我们的默认策略，直到我们的 H 架构自身达到门槛。

## 2026-12-30：映射、相关性与报告格式试跑

### 卡牌 ID 映射

- 我们的 CARD_REWARD 数据中提取到 245 张卡牌名，归一化为大写 snake_case 后与 AIow detail 的 `card_id` 对齐。
- **243/245 匹配**；未匹配：`COOLANT`、`FLAK_CANNON`。
- 映射文件：`artifacts/llm-eval/aiow-card-id-map.json`。
- 归一化规则：卡名大写、非字母数字转 `_`、去掉首尾 `_`；升级后缀 `+` 去掉。该规则对当前 245 张候选足够，但仍需注意同名人/版本差异。

### AIow 指标与我们的 CARD_REWARD 模型相关性

我们先用 `compute_card_reward_scores.py` 计算每个卡在上下文中的平均模型 logit 和 teacher pick rate，再与 AIow v6 unified 的 `win_rate_lift`、`pick_rate` 对齐：

| 集合 | n | AIow lift vs 我们 logit (Pearson) | AIow pick vs 我们 logit (Pearson) | AIow pick vs 我们 teacher pick |
|---|---:|---:|---:|---:|
| 全部共享卡 | 243 | **0.030** | **0.304** | **0.588** |
| AIow offered ≥ 20 | 115 | 0.027 | 0.367 | 0.652 |
| AIow offered ≥ 50 | 62 | 0.051 | 0.338 | 0.620 |

Spearman：

- AIow `win_rate_lift` vs 我们 logit：全量 **-0.031**；offered ≥20 为 -0.098；offered ≥50 为 -0.092。
- AIow `pick_rate` vs 我们 logit：全量 **0.365**；offered ≥20 为 0.439；offered ≥50 为 0.347。

解释：我们的 CARD_REWARD 模型与 AIow 的 **pick rate** 有中等正相关，但与 **win_rate_lift** 基本无关。它更像在模仿教师策略的选取偏好，而不是判断“这张牌是否真的提高通关率”。这与之前“独立排序 top1 63.67%，但概念反事实选牌 26.5%”的结果一致。

### AIow 风格报告格式

新增 `scripts/benchmark_report.py`，在 200 条 4% 噪声轨迹上生成：

- runs=200，wins=118，losses=82
- win_rate=0.5900，95% Wilson CI [0.5208, 0.6558]
- avg_floor=41.94
- act1_clear_rate=0.85，act2_clear_rate=0.75
- 卡牌 offered/picked/pick_rate/picked_win_rate/not_picked_win_rate/win_rate_lift
- deaths by act/floor；**by_room/top_killers 当前为 null**，因为现有 episode log 没有记录 room type/killer encounter，不能凭空补。

输出：`artifacts/llm-eval/aiow-style-report-noise004-200games.json`。

后续要把 death room/killer 字段补齐，需要在 collector 中记录 terminal frame 的 room type 与 encounter ID；在此之前报告只使用真实可得字段。

## Regent A10 同角色复评（ADAPT-042）

Regent A10 数据：

| 数据 | 局数 | 胜/负 | 行数 | Win rate | 95% CI | Avg floor |
|---|---:|---:|---:|---:|---:|---:|
| Pure teacher | 100 | 95/5 | 91,116 | 0.9500 | [0.8882, 0.9785] | 48.57 |
| 4% 噪声 | 100 | 57/43 | 72,607 | 0.5700 | [0.4722, 0.6627] | 41.19 |

CARD_REWARD 排序模型：

- Pure teacher：2,801 决策，val top1 58.99%。
- 4% 噪声：2,223 决策，val top1 59.93%。

与 AIow v6 unified（Regent）同角色相关性：

| 集合 | n | lift vs 我们 logit Pearson | pick vs 我们 logit Pearson | pick vs teacher pick Pearson |
|---|---:|---:|---:|---:|
| 全部共享卡 | 236 | 0.012 | 0.377 | 0.635 |
| AIow offered ≥20 | 151 | 0.071 | 0.521 | 0.712 |
| AIow offered ≥50 | 109 | 0.111 | **0.678** | **0.728** |

Spearman（offered≥50）：pick vs logit **0.719**；lift vs logit **-0.200**。

同角色下仍然是：**模型与 AIow 的 pick rate 高度一致，但与 win_rate_lift 无正相关**。这进一步确认当前 CARD_REWARD 模型是“强策略选牌模仿器”，不是“卡牌胜率贡献排序器”。AIow `win_rate_lift` 不能直接作为我们的监督标签或先验。

### Card-quality / outcome-lift 初版（ADAPT-044）

Regent 4% 噪声 100 局上，用 CARD_REWARD 候选级 360 维特征 + 整局 win 训练逻辑回归：

- train_rows 4,367，val_rows 4,602
- 候选级验证 AUC **0.6786**、Brier 0.2088、ECE 0.0325
- 每卡平均分数与 AIow：n=145，`win_rate_lift` Pearson **-0.059**、Spearman 0.034；`pick_rate` Pearson 0.037、Spearman 0.048
- offered≥20（n=61）：lift Spearman 0.084
- offered≥50（n=21）：lift Spearman **-0.251**

候选级 AUC 不低，但每卡分数仍不对齐 AIow 的卡牌胜率提升。说明模型主要利用了上下文/出现频率，不是卡牌质量。下一步需要更多样本、显式卡牌主效应/配对设计或 propensity 控制。
