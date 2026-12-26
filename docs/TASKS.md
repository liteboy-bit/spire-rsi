# Spire RSI 任务清单

最后更新：2026-12-26 15:57 +08:00

## 维护规则

- 任务状态：`待办` / `进行中` / `阻塞` / `已完成` / `已取消`。
- 每完成一次实现、验证或评测，都要在 [PROGRESS.md](PROGRESS.md) 追加一条记录；记录必须包含时间、任务 ID、改动/操作、验证命令或证据、下一步。
- 每次定时检查或人工推进后，更新本文件的状态和“最后更新”时间。
- `test` 种子集在 RSI 阶段保持封存；主实验臂不得读取 SpireNet 动作概率或隐藏信息。
- 产物日志在 `artifacts/`，不提交到 git；提交的是代码、配置、文档和可复现命令。

## M0：环境与吞吐基线

- [x] **M0-01 运行环境准备**：STS2 v0.114.0、Calc5/Calc6 SpireHost、SpireAdvisor v1.7.4、六个 v2.2 checkpoint。
  - 状态：已完成
  - 证据：`docs/ENVIRONMENT.md`、`artifacts/baseline/seed11-asc10-all.json`
- [x] **M0-02 网关烟测**：`deepseek-v4.1-flash`、`xhigh`。
  - 状态：已完成
  - 证据：`configs/dsh-volcano-gateway.yaml`、`llm-smoke`
- [x] **M0-03 公开帧文本化与动作解析**：只读取公开表和合法动作行。
  - 状态：已完成
  - 证据：`src/spire_rsi/llm/spire_obs.py`、`tests/test_llm_obs.py`
- [x] **M0-04 `llm-eval` 单局循环**：冻结 LLM 选动作、`host.step`、token/延迟统计、非法回复修复与 fallback。
  - 状态：已完成
  - 证据：`src/spire_rsi/llm/spire_episode.py`、10 决策烟测 `artifacts/llm-eval/smoke-10.json`
- [ ] **M0-05 A10 完整 LLM 单局复核**：IRONCLAD seed 11 / A10 运行到底，记录胜负、决策数、耗时、token。
  - 状态：进行中（2026-12-26 15:57 已启动修正后的 A10 后台任务 `pwsh-6c7ac302e07645bd`）
  - 证据：`artifacts/llm-eval/ironclad-seed11-a10-full.jsonl`（运行中）
- [x] **M0-05a A0 完整 LLM 单局诊断**：误按 A0 完成 152 决策、LOSS；保留为诊断样本，不作为 A10 基线。
  - 状态：已完成
  - 证据：`artifacts/llm-eval/ironclad-seed11-full.json`（1255.978 秒、227,783 tokens、4 次修复、0 fallback）
  - 修复：`configs/dsh-volcano-gateway.yaml` 显式设置 `eval.ascension: 10`；`EvalConfig` 缺省值改为 10；`tests/test_config.py` 增加回归断言
- [ ] **M0-06 批量 reset/step/release 包装器与吞吐基准**：测 decisions/秒、games/小时、内存。
  - 状态：待办
- [ ] **M0-07 版本与产物核验固化**：把 host/vocab/catalog/checkpoint 哈希与复现命令写入可复查清单。
  - 状态：待办

## M1：LLM 协议与基线

- [ ] **M1-01 数据划分**：确定并落盘 `meta-train` / `meta-val` / `test` 种子范围，封存 `test`。
  - 状态：待办
- [ ] **M1-02 JSON 动作 schema 与日志 schema**：固定字段、版本号、合法性校验。
  - 状态：待办
- [ ] **M1-03 零样本基线 B**：在 `meta-val` 上跑一批对局，记录胜率、invalid rate、token、延迟和置信区间。
  - 状态：待办
- [ ] **M1-04 bounded notes 基线 C**：实现经验记忆并评测。
  - 状态：待办
- [ ] **M1-05 成本估算**：给出 RSI 每轮及总成本的估算方法。
  - 状态：待办

## M2：最小 RSI 闭环

- [ ] **M2-01 失败轨迹挖掘**：从 `meta-train` 采集失败模式。
  - 状态：待办
- [ ] **M2-02 原子化 harness 编辑**：prompt、skill、memory、工具策略可版本化地小步修改。
  - 状态：待办
- [ ] **M2-03 候选评测与统计门控**：`meta-val` 配对种子、置信区间、多重比较控制。
  - 状态：待办
- [ ] **M2-04 谱系归档与持久性复测**：保存候选、改动理由、结果和复测记录。
  - 状态：待办
- [ ] **M2-05 主实验臂 D/E**：纯 harness RSI 与完整 harness RSI 对照。
  - 状态：待办

## M3：PPO 辅助与严格对照

- [ ] **M3-01 value/critic 接口审计**：确认可用 head 与隐藏信息边界。
  - 状态：待办
- [ ] **M3-02 F 组 PPO-assisted 实验**：单独标记、单独报告。
  - 状态：待办
- [ ] **M3-03 教师偏差审计与匹配 PPO 重训评估**。
  - 状态：待办

## M4：OOD 与规模扩展

- [ ] **M4-01 OOD 切片**：留一角色、未见卡牌/遗物/事件、Ascension/版本切片。
  - 状态：待办
- [ ] **M4-02 最终统计报告与结论**：in-distribution 与 OOD 差距、可迁移能力、限制。
  - 状态：待办

## 定时节奏

- 每 30 分钟：检查后台运行/产物，追加一条进度记录，更新本清单状态。DSH 定时任务：`schedule-15a742e9-740b-4872-82af-f069acb3506b`（下一次 16:25 +08:00 起）。
- 每天 23:30（Asia/Shanghai）：整理当日汇总、未决问题和下一步，提交并推送文档更新。DSH 定时任务：`schedule-6f2eb05b-ba47-47b6-9ac3-1bb0be6f5f94`。
- 后台任务结束后：立即补记最终结果、耗时与成本，再进入下一项。
