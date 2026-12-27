# M1-07 P 组现成 Agent Harness 产品对照报告

日期：2026-12-27（Asia/Shanghai）

## 结论

- **P-DSH 是本次唯一完成 30 种子批次的臂**：DSH `0.2.2-alpha.2`、固定模型 `deepseek-v4.1-flash`（观测模型标识 `deepseek-v4-1-flash-261214`）、`reasoningEffort=medium`，在 `meta-val` 30 个种子上完成 30/30 局。
- DSH 30 局全部 `LOSS`，胜率 0.0（Wilson 95% CI [0.0, 0.1135]）；最高楼层均值 **18.70**，最高 40（seed 2005、2021），最低 6（seed 2018）。
- 这是 **P 组外部效度支线**：高于 B/C 的楼层均值只作探索性产品对照，不并入 A–G 主表，不作为 RSI 训练、验证或晋级依据；P-DSH 不是确定性策略，单种子配对差值不是确定性因果估计。
- 本批开始时 Codex、MiniMax 本机未安装，二者未进入本批结果；2026-12-27 11:00 已补装同模型版本。Codex 非交互 exec 烟测通过；MiniMax 的 custom provider 测试通过，但 `mcode exec`/Agent 模式要求 MiniMax 账号登录，且二者都尚无 Spire MCP 适配器与对局结果。

## 配置与口径

| 项目 | 值 |
|---|---|
| 产品 / 版本 | DSH `0.2.2-alpha.2` |
| 模型 | `deepseek-v4.1-flash`（`deepseek-v4-1-flash-261214`） |
| 推理档 | `medium` |
| 种子 | `meta-val` 2000–2029（30） |
| 角色 / 难度 | IRONCLAD / Standard / A10 |
| 动作接口 | 受限 MCP：仅 `observe`、`step`；无资源、提示、文件、shell、网络或子代理工具 |
| 最大决策数 | 2000 |
| 产品运行器 | `scripts/run_p_group_dsh.ps1` + `scripts/p_group_mcp_server.py` |
| 批量入口 | `python scripts\run_p_group_batch.py --seed-start 2000 --seed-end 2029 --workers 4 --output-root artifacts\p-group\m1-07` |
| 汇总入口 | `python scripts\summarize_p_group.py --input-dir artifacts\p-group\m1-07 --seed-range 2000-2029 --baseline-dir artifacts\llm-eval\m1-03-meta-val-json --output artifacts\p-group\m1-07-summary.json` |

## 验收结果

| 指标 | P-DSH | B（零样本无状态） | C（冻结 bounded notes） |
|---|---:|---:|---:|
| 完成局 | 30/30 | 30/30 | 30/30 |
| 胜 / 负 | 0 / 30 | 0 / 30 | 0 / 30 |
| 胜率（Wilson 95% CI） | 0.0 [0.0, 0.1135] | 0.0 [0.0, 0.1135] | 0.0 [0.0, 0.1135] |
| 最高楼层均值 | **18.70** | 12.67 | 12.40 |
| 最高楼层最大值 | 40 | 28 | 29 |
| decisions | 6,063 | 3,534 | 3,697 |
| 非法动作 | 0（MCP 侧） | 149 invalid replies | 167 invalid replies |
| 工具调用 | MCP：step 6,063 / observe 34；DSH 事件：step 6,084 / observe 37 | 不适用 | 不适用 |
| 工具失败 | MCP 0；DSH `tool_result` 3（seed 2000 重连，见下） | 不适用 | 不适用 |
| 未授权工具调用 | 0 | 不适用 | 不适用 |
| `dsh_exit` | 30 个均为 0 | 不适用 | 不适用 |
| DSH 报告 token | input 8,483,996 / output 2,223,589 / total 208,068,737（含缓存读取口径） | total 7,266,938 | total 10,643,724 |
| 平均单局墙钟 | process 632.99 s；MCP 628.92 s | 1,406.47 s | 1,474.73 s |

- 30 份逐局摘要的逐局检查全部通过：`completed/terminal`、终局类型、decision 数、`furthest_floor`（`decisions.jsonl` 的 `after_total_floor` 最大值）、末条 `total_floor`、MCP 白名单工具与参数、DSH 事件工具白名单、DSH `completed` 终态均一致（校验脚本输出 `PER_SEED_BAD_CHECKS []`）。
- 汇总：`n_attempted=30`、`n_completed=30`、`n_valid=30`、`n_errors=0`、`missing_seeds=[]`；产物为 `artifacts/p-group/m1-07-summary.json`，汇总命令退出码 0。

## 与 B/C 的探索性配对比较

以同种子楼层差 `P-DSH − 对照` 计算，仅作描述性比较；P-DSH 同种子可重跑出不同楼层（seed 2000 烟测为 43 层，M1-07 为 11 层），因此不把此表当作确定性配对试验。

| 对照 | 均值差 | 中位数差 | 升高 / 降低 / 持平 | 差值的 bootstrap 95% CI | 精确符号检验 p（双侧） |
|---|---:|---:|---:|---:|---:|
| P-DSH − B | **+6.03** | +3.5 | 18 / 5 / 7 | [+2.40, +9.77] | 0.0106 |
| P-DSH − C | **+6.30** | +4.0 | 18 / 6 / 6 | [+2.43, +10.43] | 0.0227 |

- 两种对照的差额最小值分别为 −18（B）与 −10（C），最大值均为 +33；楼层差的标准差 10.47（B）与 11.25（C）。
- 胜率仍全部为 0，因此以上差异只反映 `furthest_floor`，不代表通关能力。
- 该探索性差异需要独立复测确认；M1-07 不是产品晋级或模型注册依据。

## 异常与限制

1. **seed 2000 的运行期重连**：该局 DSH 的 MCP 连接在战斗中断开，事件流出现 3 个 `tool_result` 错误（`Connection closed`、`Not connected`、`unknown tool "mcp__spire__observe"`）；DSH 重建连接并从头重开该种子，最终以 125 decisions、floor 11、`LOSS` 正常终局。首个连接在 host 日志中记有 22 decisions。最终逐局摘要只计最终尝试；DSH 事件工具数与 token 计入重连前的调用和消耗。因此 seed 2000 不是无异常的干净 rollout，MCP 与 DSH 事件工具数也有 3 条 observe/21 条 step 的差异；无未授权调用，且不影响最终终局的合法性。
2. DSH 的 `totalTokens` 包含缓存读取，和 B/C 的 `total_tokens` 记账口径不同；报告中保留分开计数，不作直接成本比率的因果推断，也不提供金额估算。
3. 本批只有 DSH 一个产品完成对局；Codex/MiniMax 后续已安装并做连通性检查，但尚未接入 P 组受限接口与跑 30 种子，跨产品外部效度结论仍有限。
4. DSH 轨迹非确定性：同一 seed 2000、角色、难度、模型与 effort 的两次 rollout 楼层不同（烟测 43 / 批次终局 11），不得把单个种子的同一输入当作固定轨迹或确定性配对。

## 产物

- 聚合：`artifacts/p-group/m1-07-summary.json`
- 逐局：`artifacts/p-group/m1-07/seed-2000/` … `seed-2029/`（每局 `summary.json`、`decisions.jsonl`、`tool_calls.jsonl`、`dsh-events.jsonl`、`process.json`、`dsh-stderr.log` 等）
- 批次日志：`artifacts/p-group/m1-07-batch.log`（终态 `batch complete: 30/30 failed=0`）
- 校验/比较脚本（本地分析产物，不纳入提交）：`artifacts/analyze_m1_07.py`
