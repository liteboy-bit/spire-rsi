# EX 第二轮交接：历史局面与真实请求预检

**执行状态**：所有已具备无付费条件的工单完成。原版 SpireAdvisor 唯一默认决策权，主臂与 EX 隔离；真实模型0、替身研究回答新增0、实际Host0、费用0。不能将准备发送的消息、结构测试或真实权重×合成帧误称策略改进。

## W1–W6 结果与文件

| 工单 | 最终测试（本轮新增） | 负责文件（src/spire_rsi/explain 下） | 实验结果/剩余限制 |
|---|---:|---|---|
| W1 | 53（14） | history_resources.py、entities.py、public.py | 实际六屏21个合法动作英中/移除中文图鉴名称仍按规范ID匹配，牌组/升级/附魔/候选费用保持；v0.115图鉴只作条件参考 |
| W2 | 85（20） | history_groups.py、blind.py、splits.py | 6屏→4开发组、15个配对、16请求176/176字段独立审计，160个反事实标量复算；测试独立组0，语义unknown |
| W3 | 78（33） | history_import.py | 24/404记录，真实六条均 decision/v2，内嵌5 v3、1 v2，标签和题面分开；构建/Advisor/护栏/地图边/原始同尺度分数缺失，不可重推 |
| W4 | 67（13） | t2_controls.py | 一个合成基局、真实CPU权重、旧16批+14单帧30评估，等张/删无关/替代消耗控制；真实实局0 |
| W5 | 95（10） | history_knowledge.py、knowledge.py | 六屏EX0=0，EX2各1条实际知识；同版不明，证据限定在可观察算术和条件规则；12组双问消息配对审计，未发布 |
| W6 | 65（32） | real_study.py、real_provider.py、smoke.py | 16+4未发送真实题；真实提供方复用现有传输，审批/端点/模型/上限/usage门控，MockTransport测试不产生研究替身答复 |
| 主代理 | 10（1） | commands.py | history-import/real-preflight/real-run，共同接口联调，真实目录重导一致，实际发送未授权即拒绝 |
| 主线 | 46（0） | 不改 | 原376项保留；本轮全仓499项通过、Ruff全仓通过 |

自写单元夹具仅验证结构与 transport，不提交真实日志、题面、受限标签、请求、模型、外部路径、凭据或运行标识。

## 实证：T2 三控制

真实锁定权重 × 单一公开合成基局，黑暗之拥基线对跳过 +5.6423。对照采用同一合法候选集合，最强非跳过竞争项固定为铁斩波。

| 条件 | 黑暗之拥对跳过 Δg | 对铁斩波 Δg | 变体首选 |
|---|---:|---:|---|
| 旧删添柴 | −10.5767 | −9.1408 | 跳过 |
| 等张替代为连环拳 | −10.3495 | −9.4369 | 跳过 |
| 删无关双重打击 | −0.1752 | −0.2239 | 黑暗之拥 |
| 等张替代为燃烧契约 | −4.9821 | −3.7916 | 黑暗之拥 |

等张控制与无关删牌区分牌组厚度，另一消耗来源有部分恢复；卡牌效应/稀有度等仍混杂。重复/恢复误差0；两进程复现同一基局不构成两组独立证据。正式方向校准/真实历史新帧未得到，不能把这次控制用于历史抓添柴题的确定归因。

## 预发送计划与预算

四主组×二臂×二问 = 16逻辑请求；A关联另4轮，不算独立组。两组先发快评，后续唯一动态槽必须是同题同臂已校验真实首答。EX0零附加知识，EX2一条；模型没有被调用。模型 deepseek-v4.1-flash/xhigh，max 8192，每逻辑轮至多1重试，裁判0。主组最大32次，输入 UTF-8 字节代理包络1,370,412、最大输出262,144，总1,632,556规划包络；无重试16次、输入685,206、最大输出131,072。不是实际计费 token 或认证硬上限。价格及币种未知，货币成本无法核算。关联组最多8次、代理输入316,660、最大输出65,536，单列。用户授权、价格、计量验证、计划摘要与目的地未全部满足前不发送。

## 本地产物（均相对 artifacts/explain）

| 目录 | 说明 |
|---|---|
| r2-history-import-final/ | public/cases.json、reference.json，restricted/teachers.json、index.json、case-inventory.md；真实6屏，原始关联只在本地 |
| r2-history-cli-recheck/ | 独立主入口重导，四份分区均等于正式输入 |
| r2-w1-historical-resource-audit/resource-audit.json | 六屏规范映射、观察与图鉴边界 |
| r2-w2-history-final/ | groups、semantic-review、wire-audit-first-check（最终16个body完全一致）、w4-arithmetic-review |
| r2-w5-history-knowledge/ | 六题实际召回、逐知识与双臂差异、未发送全请求 |
| r2-w4-t2-final-20261226/ | preregistration.json、result.json、audit.md；真实权重与全部候选分差、字段变化、恢复、耗时 |
| r2-preflight-final-v2/ | reports/wire-requests.md、restricted/requests-before-send.jsonl、wire-plan.json、metrics/budget、arm-differences、coordinator-wire-audit；正式主组 |
| r2-preflight-A-follow-v2/ | 关联组单列，完整请求/预算/知识，未发送 |
| r2-round2-final/ | reports/real-history-and-wire-review.md、restricted/history-sample-inventory.json、metrics/coordinator-recheck.json、全量测试与Ruff原始输出 |

完整本地旧局清单及逐题召回以 r2-round2-final/reports/real-history-and-wire-review.md 为准；同版图鉴均待核。计划的 wire 内容（不含研究端哈希、会话/路径、行号、分数、来源标识）可逐行核查，动态槽不会被替身填充。

## 可复现命令（项目根目录）

```powershell
$env:PYTHONPATH = 'src;artifacts/explain/_devtools'
$env:PYTHONDONTWRITEBYTECODE = '1'
python -m spire_rsi.cli explain history-import --runs ../data/runs --selections artifacts/explain/r2-history-selection/locators.json --catalog ../data/knowledge/sts2_v01150_zh.json --output-dir artifacts/explain/recheck-r2-history
python -m spire_rsi.cli explain real-preflight --history-dir artifacts/explain/r2-history-import-final --config configs/dsh-volcano-gateway.yaml --output-dir artifacts/explain/recheck-r2-preflight --retries 1
python -m spire_rsi.cli explain real-preflight --history-dir artifacts/explain/r2-history-import-final --config configs/dsh-volcano-gateway.yaml --output-dir artifacts/explain/recheck-r2-linked --diagnostic A_follow --retries 1
..\.venv\Scripts\python.exe -B -m spire_rsi.explain.t2_controls --external-root .. --output-dir artifacts/explain/recheck-r2-t2
python -m pytest -q -o addopts= -p no:cacheprovider
python -m ruff check --no-cache .
git diff --check
```

使用独立新目录，不覆盖原始证据。未授权时 **不要调用 real-run**。门控要求用户明确批准冻结计划、目的地、实际单位价格和计量界、费用额度/请求数/token上限、截止时间；端点、配置、审批与计划一致才建立客户端。未知 usage/模型错/额度不足立即停；仅已计量的截断/格式问题允许同 body 有限重试。不得把没有实际回复的语义待核说成正确率。下一步实际预算确认后运行真实 EX-S，逐题比较正文、事实和计划，补真实新帧及独立评测，才考虑是否发布。
