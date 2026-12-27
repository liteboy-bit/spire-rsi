# M2-01 失败轨迹挖掘（meta-train 可观测信号）

日期：2026-12-27 +08:00

## 范围与口径

- 数据：M1-04 bounded-notes 训练臂（C）的 `meta-train` 10 局，seed 1000–1009；合计 1,127 个决策、1,175 次 LLM 请求。
- 输入：`artifacts/llm-eval/m1-04-bounded-notes/train/seed-*.json` 与对应 `.jsonl`；输出写入 `artifacts/m2-01/meta-train-c-bounded-notes.json`（产物不提交）。
- 约束：只允许 `meta-train`，加载器会拒绝 `meta-val` / `test` 种子；不读取 SpireNet 输出、隐藏信息或封存测试集。
- 信号定义：
  - 协议：摘要中的 `invalid_replies`、`repair_requests`、`fallbacks`，以及逐决策 `invalid_attempts`。
  - 进程：`completed`、`error`、`truncated`、终局类型、到达的幕与楼层。
  - 行为：动作前缀计数，把 `PLAY_CARD` / `END_TURN` 记为战斗决策，其余记为非战斗决策。
  - 停滞候选：`total_floor` 连续保持不变的决策段，以及该楼层全部决策的动作构成。它只是排查队列，不等于策略死循环或根因。
  - 语义失败：只有日志出现 `observation` / `state` / `public_state` / `prompt` / `legal_actions` 等字段时，才认为具备状态证据；当前 10/10 局没有这些字段。

## 聚合结果

| 指标 | 数值 |
| --- | --- |
| 局数 / 完成 / error / truncated | 10 / 10 / 0 / 0 |
| 胜 / 负 | 0 / 10 |
| 到达幕 | 10 局均只到第 1 幕 |
| 最高楼层 均值 / 中位数 / 最小 / 最大 | 12.30 / 13.0 / 7 / 17 |
| 总决策 | 1,127 |
| 非法回复 / 请求 | 50 / 1,175（4.26%） |
| 出现非法回复的局 | 9/10 |
| repair 请求 / 发生修复的决策 | 48 / 48 |
| fallback / fallback 率 | 2 / 0.17% |
| 战斗决策 / 非战斗决策 | 769（68.2%） / 358 |
| `END_TURN` | 29 |
| 具备状态证据的局 | 0/10 |

最高楼层分布：7 层 1 局、8 层 1 局、9 层 2 局、11 层 1 局、15 层 3 局、17 层 2 局。

动作前缀（总决策中的次数）：`PLAY_CARD` 740、`CHOOSE_OPTION` 151、`TRAVEL` 61、`PICK_OFFER_CARD` 57、`PROCEED` 36、`END_TURN` 29、`SELECT_CARD` 27、`USE_POTION` 13、`DISCARD_POTION` 5、`CONFIRM_SELECTION` 5、`SKIP` 2、`OPEN_CHEST` 1。

## 逐局摘要与停滞候选

| Seed | 终局 | 最高楼层 | 决策 | 非法回复 | 最长同层连续决策 | 最长段楼层 | 该层战斗/总决策 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1000 | LOSS | 9 | 86 | 2 | 16 | 6 | 未进入前五 |
| 1001 | LOSS | 15 | 143 | 8 | 25 | 12 | 19/25 |
| 1002 | LOSS | 15 | 186 | 10 | 28 | 12 | 25/28 |
| 1003 | LOSS | 8 | 82 | 0 | 16 | 7 | 未进入前五 |
| 1004 | LOSS | 9 | 84 | 2 | 19 | 9 | 19/19 |
| 1005 | LOSS | 7 | 54 | 6 | 13 | 2 | 未进入前五 |
| 1006 | LOSS | 15 | 125 | 3 | 18 | 15 | 未进入前五 |
| 1007 | LOSS | 17 | 129 | 0 | 25 | 17 | 25/25 |
| 1008 | LOSS | 11 | 71 | 1 | 14 | 11 | 未进入前五 |
| 1009 | LOSS | 17 | 167 | 11 | 30 | 17 | 28/30 |

前五停滞候选中，seed 1009 / 1002 / 1007 / 1004 的最长同层段以战斗动作（`PLAY_CARD` 为主）为主；seed 1001 的最长层同时包含战斗、奖励、前进与休整动作。这个结果指向“需要检查具体战斗或连续节点决策”，但同层多动作也可能来自正常的多房间/多阶段流程，不能据此判定局面重复。

## 可证实与不可证实的结论

可证实：

1. **当前训练样本全部止于第 1 幕**，最高只到 17 层，未胜一局。因此本轮样本不能提供第 2/3 幕、长期牌组构筑或后期资源管理的失败证据。
2. **协议问题存在但未导致批次失败**：9/10 局出现非法回复，共 50 次，48 个决策经过修复，只有 2 次 fallback；10 局均正常完成。现有数据不能证明协议错误是淘汰的原因，也不能排除其间接影响。
3. **决策以战斗为主**，最长同层段多为战斗动作；后续应优先取得这些决策的公开状态，再判断是伤害计算、目标选择、能量/格挡分配还是卡牌抽弃循环问题。

不可证实（当前日志缺失必要证据）：

- 数值计算错误（伤害、格挡、能量）；
- 目标选择错误；
- 药水/金币/遗物等资源管理错误；
- 路线/节点选择错误；
- 奖励选牌或长期构筑错误；
- 规则文本误解；
- 随机性管理错误。

以上都是研究计划列出的失败类型，但决策日志只保存动作文本与协议/用量元数据，没有当时渲染给模型的公开状态、合法动作列表或敌人 HP/意图。当前结果不能把它们标为“已识别”，也不能把自反思笔记当作客观标签。

## 复现与后续

```powershell
$env:PYTHONPATH='src'
python scripts\mine_failures.py `
  --input-dir artifacts\llm-eval\m1-04-bounded-notes\train `
  --output artifacts\m2-01\meta-train-c-bounded-notes.json
```

本轮输出：`episodes=10 losses=10 mean_floor=12.30 invalid_replies=50 state_evidence=0`，退出码 0；测试 6 项通过，Ruff 通过。

## 2026-12-27 09:11 +08:00 | v2 诊断轨迹（seed 1000）

为验证 ADAPT-003 的诊断证据链路，使用同一冻结模型和 B/default 公开观测，在独立目录 `artifacts/m2-01/state-diagnostic/` 运行 `meta-train` seed 1000 一局（无 notes，xhigh，temperature 0.0）。这是诊断轨迹，不加入 B/C 对照组，也不作为晋级依据。

- 实际结果：74 decisions、76 requests、`LOSS`、最高与最终楼层 9、单幕、0 error、0 truncated、0 fallback；非法回复 2（2.63%），两个决策均修复；墙钟 808.279 秒，总 token 144,562。
- 协议验收：74/74 行为 `spire-decision-log-v2`；空公开观测 0、空合法动作 0、所选标签不在合法集合 0；累计公开观测文本 79,774 字符。
- 重跑挖掘：`episodes=1 losses=1 mean_floor=9.00 invalid_replies=2 state_evidence=1`，退出码 0。动作计数：`PLAY_CARD` 48、`CHOOSE_OPTION` 10、`PICK_OFFER_CARD` 5、`TRAVEL` 4、`PROCEED` 3、`USE_POTION` 2、`END_TURN` 1、`SELECT_CARD` 1；最长同层段为 5 层 15 个决策（10 个战斗动作）。B 的自动结束回合使显式 `END_TURN` 数量偏低，不能把 1 次当作主动结束回合的频率。
- 可证实的公开盘面事实：第 9 层第 2 回合（decision 69）玩家 HP 27、无格挡，敌人意图 `Attack dmg 5 x4`（共 20）；模型选择 3 费 `Bludgeon` 造成 32 点伤害、未格挡，下一回合公开盘面玩家 HP 7。这里能证实“在高伤害意图下选择攻击而承担 20 点伤害”，是否更优需要反事实重放，当前只列为风险决策候选。
- 可证实的错误候选项：第 9 层击杀 Phrog Parasite 后出现 4 个 Stunned 的 Wriggler；decision 71 选择 `Headbutt`，随后 decision 72 在 `SELECT_CARD` 中选择 `Infection`（文本明确写有回合结束若留在手牌则受 3 点伤害）。这一步把带自伤文本的状态牌作为 Headbutt 的取回目标；其它攻击/防御牌也在选择列表中。它证明模型在公开状态和动作标签完整时作出了低价值选择，是否直接导致败局仍需同 seed 反事实重放。
- 终局候选：下一回合 HP 7，两个 Wriggler 意图各攻击 7，剩余攻击与防御资源不足以同时处理两个攻击者，最终 `LOSS`。这支持“高层精英的伤害/资源分配失败候选”，不作单因素归因。
- 结论：诊断日志链路已闭合，公开状态、合法动作和模型选择可以逐决策对照；M2-01 的最小可观测失败挖掘已完成。单局只用于机制验证，失败频率、动作错误率与因果效应留待扩大 `meta-train` 样本或进入 M3 对照。

复现：

```powershell
$env:PYTHONPATH='src'
python scripts\mine_failures.py `
  --input-dir artifacts\m2-01\state-diagnostic `
  --output artifacts\m2-01\state-diagnostic-profile.json
```

下一步：M2-02 原子化 harness 编辑；M2-01 的更大样本失败率评估不在本轮放大小样本结论。
