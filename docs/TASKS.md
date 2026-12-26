# Spire RSI 任务清单

最后更新：2026-12-26 16:41 +08:00

## 维护规则

- 任务状态：`待办` / `进行中` / `阻塞` / `已完成` / `已取消`。
- 每完成一次实现、验证或评测，都要在 [PROGRESS.md](PROGRESS.md) 追加一条记录；记录必须包含时间、任务 ID、改动/操作、验证命令或证据、下一步。
- 每次定时检查或人工推进后，更新本文件的状态和“最后更新”时间。
- 自动推进：每一步完成后先追加验证证据并更新本文件，再自动开始主线下一个“待办且未阻塞”的任务（优先级 `M0→M1→M2→M3→M4`）。若下一项被阻塞，选择可做的未阻塞任务；不重复接管未明确指派给主线的合作者 EX 任务。
- 同时只保留一个正在运行的长任务；启动后台任务时记录 job ID、命令和产物路径，本轮结束后由下一次定时检查继续，不重复启动。
- 每轮定时检查执行 `scripts/sync_github_issues.ps1 -UpdateIssues` 刷新 GitHub issue 状态，并更新 `docs/GITHUB-ISSUES.md`；该操作只更新 issue 的受管状态块，保留人工正文。
- 每次定时检查先同步 GitHub 其他开发者的提交：运行 `scripts/sync_github.ps1 -Merge`，审阅新提交的作者、文件和影响，并把相关变化记入本清单与 PROGRESS；工作区不干净或历史分叉时不覆盖、不自动 rebase、不强推，登记待处理项。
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
- [x] **M0-05 A10 完整 LLM 单局复核**：IRONCLAD seed 11 / A10 运行到底，记录胜负、决策数、耗时、token。
  - 状态：已完成（2026-12-26 16:18 后台任务 `pwsh-6c7ac302e07645bd` 退出码 0）
  - 结果：`LOSS`、92 个决策、98 次请求；wall 1303.053 秒；216,959 tokens；7 次非法回复、6 次修复请求、1 次 fallback
  - 证据：`artifacts/llm-eval/ironclad-seed11-a10-full.json`、`ironclad-seed11-a10-full.jsonl`、`ironclad-seed11-a10-full.log`
- [x] **M0-05a A0 完整 LLM 单局诊断**：误按 A0 完成 152 决策、LOSS；保留为诊断样本，不作为 A10 基线。
  - 状态：已完成
  - 证据：`artifacts/llm-eval/ironclad-seed11-full.json`（1255.978 秒、227,783 tokens、4 次修复、0 fallback）
  - 修复：`configs/dsh-volcano-gateway.yaml` 显式设置 `eval.ascension: 10`；`EvalConfig` 缺省值改为 10；`tests/test_config.py` 增加回归断言
- [x] **M0-06 批量 reset/step/release 包装器与吞吐基准**：测 decisions/秒、games/小时、内存。
  - 状态：已完成（2026-12-26 16:35 +08:00）
  - 实施：新增 `SpireHostBatchEnv`（并行 host 子进程的 reset/step/release 封装）和 `scripts/bench_batch_host.py`；补 `tests/test_spire_host_batch.py` 的释放/终局/对齐校验。
  - 验证：`python -m pytest -q tests/test_spire_host_batch.py tests/test_native_env.py`，4 passed；正式基准 `artifacts/throughput/a10-firstlegal-b4-s16.json`：16/16 局终局，140 决策，wall 24.085 秒，5.813 decisions/秒，2391.56 games/小时，峰值总 RSS 1110.582 MB（8 个子进程/4 个 slot），平均 8.75 决策/局。
  - 口径：`first_legal`、无 LLM 调用的短局，主要用于 transport/启动吞吐基线；A10 完整 LLM 单局为 98 次请求 / 92 决策（M0-05）。
  - 证据：`src/spire_rsi/envs/spire_host_batch.py`、`scripts/bench_batch_host.py`、`tests/test_spire_host_batch.py`、`artifacts/throughput/a10-firstlegal-b4-s16.json`、`artifacts/throughput/` 烟测产物。
- [x] **M0-07 版本与产物核验固化**：把 host/vocab/catalog/checkpoint 哈希与复现命令写入可复查清单。
  - 状态：已完成（2026-12-26 16:35 +08:00）
  - 实施：新增只读核验脚本 `scripts/verify_versions.py`，校验固定 SpireHost dist、STS2 文件、SpireAdvisor `infer.py`、vocab/catalog 与六个 checkpoint 的存在性、字节数、SHA-256，并输出版本元数据；`docs/VERSION-MANIFEST.md` 记录完整指纹和复现命令。
  - 验证：`$env:PYTHONPATH='src'; python scripts\verify_versions.py` 输出 23 项全部 `ok`、`all_ok=True`、退出码 0；`python scripts\verify_versions.py --json` 可机读复核。
  - 证据：`scripts/verify_versions.py`、`docs/VERSION-MANIFEST.md`。

## M1：LLM 协议与基线

- [x] **M1-01 数据划分**：确定并落盘 `meta-train` / `meta-val` / `test` 种子范围，封存 `test`。
  - 状态：已完成（2026-12-26 16:37 +08:00）
  - 实施：新增 `configs/data-splits.yaml`（`M1-01-v1`）与 `src/spire_rsi/splits.py`：`meta-train` 1000–1099（100）、`meta-val` 2000–2029（30）、`test` 3000–3029（30，封存）；诊断种子 11–26 不与划分重叠。加载器默认 `access="rsi"`，读取 `test` 会抛 `SealedSplitError`，只有 `access="final"` 可以解锁。
  - 验证：`python -m pytest -q tests/test_data_splits.py`，4 passed；`docs/DATA-SPLITS.md` 记录封存规则与复现命令。
  - 证据：`configs/data-splits.yaml`、`src/spire_rsi/splits.py`、`tests/test_data_splits.py`、`docs/DATA-SPLITS.md`。
- [x] **M1-02 JSON 动作 schema 与日志 schema**：固定字段、版本号、合法性校验。
  - 状态：已完成（2026-12-26 16:39 +08:00）
  - 实施：新增 `src/spire_rsi/protocol.py`，定义 `spire-action-v1` JSON Schema、`spire-decision-log-v1` 决策日志和 `spire-episode-log-v1` 摘要校验；`llm-eval` 默认使用严格 JSON 动作协议，保留 `--action-format legacy-text` 复现 M0。`llm/spire_episode.py` 写入前校验日志并记录协议版本；动作拒绝额外字段、错误版本、非整数索引和越界动作。
  - 验证：`$env:PYTHONPATH='src'; python -m pytest -q`，43 passed；`tests/test_protocol.py` 14 项覆盖动作解析、旧文本兼容和 schema 校验。
  - 证据：`src/spire_rsi/protocol.py`、`src/spire_rsi/llm/spire_episode.py`、`src/spire_rsi/cli.py`、`tests/test_protocol.py`、`docs/LLM-PROTOCOL.md`。
- [ ] **M1-03 零样本基线 B**：在 `meta-val` 上跑一批对局，记录胜率、invalid rate、token、延迟和置信区间。
  - 状态：进行中（2026-12-26 16:41 +08:00 启动完整 30 种子、4 worker）
  - 实施：新增 `src/spire_rsi/eval_stats.py`（Wilson 95% CI 与失败局隔离汇总）和 `scripts/eval_llm_val.py`（按 `meta-val` 种子可恢复批量运行、逐局原子摘要、`aggregate.json`）；`docs/EVAL-METHOD.md` 固定指标定义与命令。
  - 运行：后台 job `pwsh-d167d823ab55442d`，输出 `artifacts/llm-eval/m1-03-meta-val-json/`，日志 `artifacts/llm-eval/m1-03-meta-val-json.log`。5 决策 smoke 已通过（seed 2000，5 requests、8,274 tokens、invalid 0、fallback 0，exit 0）。
  - 待办：等待 30 局完成，读取 `aggregate.json` 写入胜率/CI/invalid rate/token/延迟/失败种子；完成后自动进入 M1-04。
  - 证据（进行中）：`src/spire_rsi/eval_stats.py`、`scripts/eval_llm_val.py`、`tests/test_eval_stats.py`、`docs/EVAL-METHOD.md`、`artifacts/llm-eval/m1-03-smoke/`。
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

<a id="ex"></a>

## EX 决策解释与持续改进

[详细方案](SpireAdvisor-Explanation-Research-Plan.md) · 直接在 `main` 协作。EX 单独评估模型能否预测、解释和验证 SpireAdvisor 的决策。沿用 M0–M2 公共基础设施，教师标签和衍生知识不得进入 B/C/D/E 主臂。首批以铁甲 Standard A10 为准。下列任务不改变已有里程碑的状态。

- [x] **EX-00 规划与任务拆分**（已完成）　核对已有 Host、基线、公开观测、日志和版本边界，列出首个离线样例、对照组、验收口径与依赖。只交付文档。

### 第一批 · 不依赖付费模型

- [ ] **EX-01 公共题面、私有答案和稳定动作键**（待办，依赖 EX-00）
  - 在 `explain/records.py`、`public.py` 定义记录，复用 M1-02 的公共字段。首批覆盖抓牌、跳过、同名目标、升级版、两条同类路径、禁选和强制动作。
  - **验收**　动作换序后仍可对齐。缺图记未知，不能恢复的实例报歧义。盲测视图中无排序、分数、种子、原始 ID 或答案线索。
- [ ] **EX-02 开发夹具、去重和隔离**（待办，依赖 EX-01，衔接 M1-01）
  - 用人工小样例建立测试集。按同局、同源模板和近重复组切分，登记公开、受限和封存产物。示范题和 seed 11 只进开发集。
  - **验收**　相同题换会话、同题变体和跨角色同种子不跨集合。正文夹带种子、检索同源答案、缓存跨组或主臂加载 EX 包时检查失败。
- [ ] **EX-03 全候选离线核对**（待办，依赖 EX-01，可与 EX-02 并行）
  - 对照共同参考项和实际全场排序。实现拟议的 `explain audit`，报告有效、缺失、冲突和无效原因。
  - **验收**　覆盖两牌均输给跳过、超过跳过仍非首选、分差变但排序不变、无跳过、全禁、接近并列和超过 80 项。无 Host、权重和 API 也能跑完，输出含逐项依据。
- [ ] **EX-04 教师环境复现**（待办，依赖 EX-00，与 M0-07 合作）
  - 列出 Calc5/6 移植、协议标志、推理包、Host、词表、角色权重与配置指纹，提供可重建步骤。按实测值记录难度、版本及 UXGuard。
  - **验收**　第二环境可复核一份真实公开摘要，或给出具体缺项。A0、错误角色、错误权重、版本不符都不能进入 A10 正式样本。不能分发的文件仅列取得方式与摘要。

### 第二批 · 铁甲决策实验

- [ ] **EX-05 教师采集与对拍**（待办，依赖 EX-01、04）
  - 在 `host.step` 前记录观测、完整返回顺序、动作映射和护栏。保存 policy、advisor、client 各自可得的标签，分开对拍。
  - **验收**　同一前缀可重建相同动作集合和最终首选，禁选与强制情况可解释。缺少客户端对照时不得升级为客户端结论。默认 `spirenet-eval` 行为保持兼容。
- [ ] **EX-06 盲预测与锁定假说**（待办，依赖 EX-02、03，真实题接 EX-05）
  - 建立一次性选项 ID、置乱和密封答案映射。单独输出首选、干预方向、换选预测、不变项和弃答原因。
  - **验收**　先保存不可变预测再揭示结果。打乱顺序和等价改写有复测。保留弃答分母，单合法动作不进入预测准确率。
- [ ] **EX-07 批量干预与负对照**（待办，依赖 EX-03、05，批量接 M0-06）
  - 从黑暗之拥与添柴、耸肩无视与巨像开始。先串行，再批量，覆盖等张替换、移除无关牌和另一个触发来源。古神先审计事件帧能否看到地图。
  - **验收**　保存全量动作、分差、首选变化、未翻转、无效和重复误差。批量与串行结果对齐。可用性变化不能算偏好翻转。
- [ ] **EX-08 条件知识与反例检索**（待办，依赖 EX-02、07）
  - 将机制、局部观察、跨局规律、分支结果分层。条目带适用范围、证据、反例、独立组数、可执行下一步和失效条件。
  - **验收**　不同竞争组合降级，缺失字段不算完全匹配。只有局部证据时不能生成普遍结论。未验证的建议留在候选区。

### 第三批 · 解释评测与可重复改进

- [ ] **EX-09 解释对照与真实回复**（待办，依赖 EX-06、08，计费接 M1-05）
  - 在同一组 12 道开发题用 EX0/1/2 各问两轮，先用替身核对请求，再按授权预算测真实模型。补测涅奥三连问、不同地图和备选分支。
  - **验收**　区分真实回复与替身。附完整原文、事实引用、候选覆盖、规划评分、每次请求与重试成本。校验首选、目标和假设分支互不污染。
- [ ] **EX-10 首轮解释 RSI**（待办，依赖 EX-09，复用 M2-01～04）
  - 定位一类可复现错误，最多生成两个单项候选。配对比较 EX3 与 EX2，保存淘汰、反例和成本。未接通共享编排器时先手工跑一轮，不称为自动迭代。
  - **验收**　有父版本、差异、盲评、回归、接受或拒绝理由、回滚演练和后续第 2、5 轮复测安排。拒绝无效改动也算有效实验。
- [ ] **EX-11 相同起点的前缀重放**（待办，依赖 EX-05，可与 EX-06～10 并行）
  - 每条分支新建 Host 和教师实例。重放时逐步核对观测、约束、动作身份以及 `prev_action`，先做不改变动作的重复续打。
  - **验收**　首个分歧可定位，不一致时拒绝配对。验证实际首步进入各分支历史，异常与正常终局分开，失败后释放全部句柄。

### 第四批 · 后续打法与发布

- [ ] **EX-12 选择与打法分支实验**（待办，依赖 EX-11、02）
  - 先以常见抓牌验证首步分支，再做涅奥选项和固定寻龙尺后的路线比较。收集 20 个可复现的独立试点起点，稀有样本不足单独说明。
  - **验收**　列出战损、用药、存活、任务兑现、机会成本、分母和排除。预先登记效应、比较和正式样本量。不得用确定性复跑扩大样本量。
- [ ] **EX-13 解释知识包与消费端复核**（待办，依赖 EX-08、09，含续打结论另需 EX-12）
  - 生成候选包、清单、来源索引和回滚指针。先让独立读者离线验证，LLMAdvisor 通过相同契约做版本与动作对拍。
  - **验收**　缺包、过期、改版和摘要不匹配均能安全退回。原版默认动作不变，包中没有排序指令、私人记录或封存题。未通过现版验证的包限研究使用。
- [ ] **EX-14 独立评测、持久性与扩职业**（待办，依赖 EX-10、13，衔接 M4-01）
  - 冻结唯一候选再跑独立题，复查旧题收益和成本。按真实/合成、未见组合、职业和版本报告。扩展前逐一核对新职业模型。
  - **验收**　报告配对区间、稳定性、严重错误与未验证范围。明确是否保留 EX2、发布 EX3 或继续观察。按证据决定是否扩展。

## 定时节奏

- 每 30 分钟：先运行 `scripts/sync_github.ps1 -Merge` 同步并审阅其他开发者提交，再检查后台运行/产物，追加一条进度记录，更新本清单状态；随后运行 `scripts/sync_github_issues.ps1 -UpdateIssues` 刷新 GitHub issue 与 `docs/GITHUB-ISSUES.md`。若当前任务已完成且有证据，自动推进下一项。DSH 定时任务：`schedule-15a742e9-740b-4872-82af-f069acb3506b`。
- 每天 23:30（Asia/Shanghai）：同步 GitHub 与 issue 状态后整理当日汇总、合作者改动、未决问题和下一步，提交并推送文档更新。DSH 定时任务：`schedule-6f2eb05b-ba47-47b6-9ac3-1bb0be6f5f94`。
- 后台任务结束后：立即补记最终结果、耗时与成本，再进入下一项。
