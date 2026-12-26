# SpireAdvisor EX 执行交接 · 2026-12-26

## 结论与提交

指定工作树 `spire-rsi` 的 main、起点 d7696f9。在本轮完成全部可离线验证工单；真实证据不足的阶段按 blocked 单独登记。SpireAdvisor 保留唯一默认决策权，EX 不修改主臂、原版客户端或外部 LLMAdvisor。**真实模型回答、实局续打、真实可重推新帧、正式独立评测与消费端发布均为 0；本轮 EX 费用 0。** 另外有一次真实权重 I 加载及一次历史合成帧真实 CPU 诊断，分别列证据，不当实局。

| 批次 | 本地 main 提交 | 批次验收结果 |
|---|---|---|
| A | `0b76a7a` | 83 项 EX 离线；合作者更新后回归129项 |
| B | `0736b96` | 39 项新增，独立暂存树168项；12/12替身两问 |
| E | `87a5bea` | 21 项通过，1个人工起点；实体 Host 阻塞 |
| C/D | `0648b48` | 共同依赖跨模块测试，联合提交；独立暂存树358项，工作树375项 |
| F | 本报告所在提交 | 18 项（包准入 + 跨接口），最终全量376项 |
| 协作 | `7b3bc78` | 合并远端 8644d80，保留 16:55 M1-03 与本地 EX 记录 |

六个任务均以同一工作树运行，6.3 Astra 显式启动被本地 Codex 拒绝，替代 W1–W3 GPT-6.2 Astra Ultra、W4–W6 继承主代理模型 Max；后者具体模型版本不可核对，不冒称 6.3。主代理负责共享入口/集成/提交。未推送、不改写历史、未打开封存种子。

## 六张工单验收

| 工单/任务 | 实施文件（均在 src/spire_rsi/explain/） | 真实测试结果和来源 | 尚未完成的实证、下一步 |
|---|---|---|---|
| W1 EX-01/11/12 | records, public, entities, act_map, replay, branches | 39/39，其中题面19、内存重放20；人工1起点、2分支，reference 1/fast 0前向；无真实 Host | 同版前缀/完整护栏、20真实起点，先 H 准入 |
| W2 EX-02/06/14 | splits, blind, metrics, statistics | 65/65；独立人工组与分母/非法短码/封存/拒收；校准和配对统计夹具 | 同屏教师、真实盲预测与独立题、复测第2/5轮、人工终审 |
| W3 EX-04/05 | profiles, sources, capture, teacher | 45/45；真实 I 即 CPU 加载1次3.063s；旧公开转录2接纳/2拒收；真实可重推包0；同帧/同尺度跨模块通过 | 对应 0.114 Host 与难度、合规源端清洗/重推包 |
| W4 EX-07 | invariants, mutations, probes | 54/54；人工组1、合格操作3、故障10、fake前向35；T4 Δg+1不换选；历史合成16帧真实权重另验 | 真实同版帧、自变量登记及独立误差带、T2/T3新真实对照 |
| W5 EX-03/08/13 | audit, evidence, knowledge, export | 85/85；T4 最终中文、81候选、版本/反例/800预算、消费准入；研究包 pass、消费者 blocked | 真实条件证据、同版影子/延迟/回退及独立人评 |
| W6 EX-S/09/10 | questions, smoke, evaluate, judge, latency, improve | 33/33；12个早期替身答复、72合成轮次、9扩展；合成裁判交换24，实际裁判0；真实独立0；合成候选冻结但禁止发布 | 三至五真实带标签公开题、固定同版服务/预算、真实12题、校准与用户可见时延 |
| 主代理 | __init__, __main__, commands；cli 最小惰性注册 | 9项跨工单测试；主线46项保持，合计376/376；Ruff全EX通过 | 仅在条件满足后通过真实门槛 |

测试路径 `tests/explain/w1`–`w6` 及 `tests/explain/integration`。各工单计数为最终快照，非各轮累加。

## 重点实验：实际原文与失败

- T4：人工分数 A=-1.2、B=-2.7、跳过0，最终中文「A 比 B 高 1.5，但两张都排在跳过后面。」人工预测 A，Regret=1.2，m=1.2。换序/第三候选 C/目标/强制/禁选/近并列均检查。
- EX-S：三个开发题，T1来自部分截图描述而无原始帧；T2来自旧合成权重实验的首选，其他排序为演示；T3为人工锚点。固定两臂既定首选、2轮问答，总12替身请求/1560模拟token。初版 T1 EX2 两答误提不可用的跳过，修订后拦截。实际双组正文高度相同，EX2添预写条件不等于真实质量进步。T1漏了同版条件连招22伤/0剩费、痛击时序反例；T2/T3缺真实费用/全牌组/来伤与同屏分差，不能补造。
- 追加9轮：T1三连问、备选寻龙尺第一抓、换屏清历史假设、A/B/C/D路线。初版5个alternative结构与正文不一致，r2修正。EX-09 72轮只含12个人工封装（3来源模板，0真实独立组）；A/B/C快评仍误说缺图，必须保留漏项。假时序及假金标不构成真实裁判或质量/非劣性结论。
- T2 历史诊断：本机读锁定权重 `IRONCLAD-s49r4-h18-v97070-ema.pt`，16个历史**合成**帧，局部诊断298.22ms；移除添柴后黑暗之拥→跳过、Δg=-10.5767。原推荐不变。未执行新真实重编码准入；不可据此推广 T3 或玩家自然局面。
- F：两个人工单项候选择一冻结 `ex-candidate-2b56736eba46750e3175`；实际交接给W2为空真实独立集占位，insufficient_evidence；W5完整性通过却拒绝消费端，保留原版决策。无人工正式批准，不发布。

## 原始文件和复现

本机 Python 3.12.7、pytest 7.4.4（uv 不可用）；Ruff 0.17.8 在 Git 忽略的本机工具目录。工作目录项目根，所有原始日志、请求、回复与研究包保留在 `artifacts/explain/`，不提交。以下各目录中有 manifest 或说明；真实/替身明确区分。

| 路径（相对 artifacts/explain/） | 结果/原文 |
|---|---|
| 20261226-batch-a/ | reports/t4-zh.txt；公开题、受限教师/映射/锁、评分、真实验证命令 |
| w6-exs-fixture-20261226/ | 初版失败原文；12轮替身 |
| w6-exs-fixture-r2-20261226/ | reports/transcript.md、audit.md、answers.jsonl、restricted/requests.jsonl；修正12轮 |
| 20261226-batch-b-registered/ | 注册入口复跑、reports/staged-full-pytest.txt 168项 |
| w3-source-audit/reports/source-preflight.json | 本机 I/H 分项、构建/资源摘要、转录接纳与拒收 |
| w4-fixture-20261226/ | 人工对照与故障，historical-native/stdout.json 是历史合成输入真实权重结果、完整本地解释 |
| 20261226-batch-e/ | restricted/fixture-trial.json、pairs.json、metrics/summary.json；内存试点 |
| w6-followups-fixture-20261226/、w6-followups-fixture-r2-20261226/ | 初版5错误及修订9轮原文 |
| w6-ex09-72-fixture-r2-20261226/ | 72轮合成完整请求/响应/评审 |
| w6-cf-fixture-20261226/ | reports/audit.md；合成裁判、时序、候选冻结及落选理由 |
| 20261226-batch-cd/ | 真实执行的跨接口日志、人工校准前后门控、独立暂存树358项 |
| 20261226-batch-f/ | restricted/frozen-candidate.json、research-package.json；metrics/independent-gate.json、package-verification.json；study-cli与followups-cli同源复跑，最终测试与Ruff |

```powershell
Set-Location 'F:\projects\LLMAdvisor\spire-rsi'
$env:PYTHONPATH = 'src;artifacts/explain/_devtools'
$env:PYTHONDONTWRITEBYTECODE = '1'
python -m spire_rsi.explain --help
python -m spire_rsi.cli explain audit
python -m spire_rsi.cli explain smoke --output-dir artifacts/explain/recheck-exs-unique
python -m spire_rsi.cli explain study --output-dir artifacts/explain/recheck-study-unique
python -m spire_rsi.cli explain followups --output-dir artifacts/explain/recheck-followups-unique
python -m spire_rsi.cli explain rollout --pairs artifacts/explain/20261226-batch-e/restricted/pairs.json
python -m spire_rsi.cli explain probe-report --case artifacts/explain/20261226-batch-cd/public/toy-case.json --record artifacts/explain/w4-fixture-20261226/restricted/t4-intervention.json --calibration artifacts/explain/20261226-batch-cd/restricted/calibration-fixture.json
# Expected exit 2: no real consumer/independent evaluation, never deploy.
python -m spire_rsi.cli explain export --package artifacts/explain/20261226-batch-f/restricted/research-package.json
python -m pytest -q -o addopts= -p no:cacheprovider
python -m ruff check --no-cache src/spire_rsi/explain tests/explain
git diff --check
```

可独立运行 `python -m pytest -q -o addopts= -p no:cacheprovider tests/explain/wN`（N=1～6）。各工单命令及实际失败、耗时、路径见 PROGRESS 和上述报告。通过结构/夹具≠策略改善。使用真实模型/游戏的门槛：明确对应版本、已批准预算、公开合法题面与同屏标签、源端合法最小包、独立组和人工审核，先做真实 EX-S，再做全量研究，不需要为 EX 启动或修改主臂。
