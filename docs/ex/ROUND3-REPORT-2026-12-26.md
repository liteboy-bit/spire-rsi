# EX 第三轮交接 · 实跑准备、权重实证与真实回答阻塞

本地 main 先安全快进至 2528d20，保留合作者全部15个新增提交及工作。基线521项测试通过、全仓Ruff clean。**阶段一通过全部验收。阶段二并未发出请求：用户已给定实际范围及总硬额度，缺指定网关凭据，入口明确拒收。** 不得将预发送文本或权重合成实验当真实语言模型答案、解释质量升高或实局胜率。

## 1. 工单与实际文件

| 工单 | 最终测试 | 实施/结果 |
|---|---:|---|
| W1 | 61 | history_resources.py、对应测试；有vars的中文/英文图鉴均完整渲染，36处未解降为0，114规则+2身份；Q04过幕标签不替原HP写治疗量 |
| W3 | 78 | 6屏真实旧局重导，5 state/v3、1 v2，21动作/原版首选不变；[合作者帧包需求单](COLLAB-FRAME-REQUEST.md)，未联系或实际采集 |
| W5 | 99 | history_knowledge.py及对应测试；五组EX2各一条策略条件、有反例，实际序列化520–636 UTF8字节；EX0无附加；Q03纠正易伤协同 |
| W6 | 75 | real_provider.py、real_study.py、smoke.py及测试；显式快照、外层JSON围栏、局部失败隔离、16KiB历史槽、UNPRICED硬预算、无凭据前置拒绝 |
| W4 | 75 | round3_probes.py、t2_controls.py选择候选校验、对应测试；新T2-F/G与T3四格实证 |
| W2 | 85 | 实际20份冻结请求260/260、10对同底稿，仅知识不同、坏模板及私有泄漏0。阶段2逐题原文缺项/未评分报告已落盘 |
| 集成 | 10 | commands.py显式expected-model入口，旧命令保持 |
| 主线 | 68 | 不改原有主实验 |

最终 **551 passed / 0 failed**；原始499保留，合作者+22，本轮+30。Ruff 0.17.8 全仓通过。W6客户端修复由主代理应用其定点补丁并复测；额外无凭据拒绝防止匿名请求。SpireAdvisor仍唯一默认决策权，无外部项目修改、定时任务修改或知识发布。

## 2. 权重实证（非自然实局）

真实本地锁定铁甲CPU权重，2个公开合成基础局面，两个独立进程各37次单帧前向，44个变体logits逐值相同、重复/逆操作恢复误差0。复跑不增加独立局面。完整候选、每对分差、预登记、校验与耗时在本地报告。

### T2-F/G

| 条件 | 黑暗之拥−跳过 | 对20HP基线Δg |
|---|---:|---:|
| 20/80 基线 | +5.6423 | 0 |
| 15 HP | +5.5534 | −0.0889 |
| 40 HP | +5.9598 | +0.3175 |
| 75 HP | +6.4779 | +0.8356 |
| 贤者之石复合3→4能量且敌人力量 | +5.5145 | −0.1278 |
| 铁斩波换重锤 | +5.6969 | +0.0546 |
| 武装换火焰屏障 | +5.6780 | +0.0357 |
| 双换 | +5.7388 | +0.0965 |

所有仍首选黑暗之拥。该合成奖励屏在这些选项下没有发生竞品挤压翻转；能量与敌人力量绑定，不能归因纯能量。只比较替换前后共同真实语义键。

### T3 2×2

F：等张双重打击→涅奥之怒；V：等张武装→战栗（已有痛击，V为额外易伤来源）。

| F,V | 耸肩无视−巨像 | 耸肩无视−跳过 | 排序 |
|---|---:|---:|---|
| 00 | +4.4089 | +4.2817 | 耸肩、跳过、巨像、燃烧契约 |
| 10 | +4.5513 | +4.4019 | 同00 |
| 01 | +3.9177 | +4.6914 | 耸肩、巨像、跳过、燃烧契约 |
| 11 | +3.9547 | +4.8962 | 同01 |

F@V0/+0.1424，F@V1/+0.0371；V@F0/−0.4912，V@F1/−0.5965，交互−0.1053。额外易伤使巨像越过跳过但未过耸肩；在本配方涅奥之怒单独没有导致换位。卡自身效果仍可能混杂；没有多局独立因果、护栏历史或真实胜率结论。不是可发布知识。

## 3. 阶段一与实跑审批

正式主16逻辑轮、关联4轮。W2 20/20、260/260检查、10/10对的公共底稿一致，116份图鉴/身份参考坏模板0、过幕正确、零私有/标签泄漏。两组只共享公开局势、规范机制及已知原版首选；EX2注入的额外策略不包含首选答案。

真实网关设置：deepseek-v4.1-flash 请求、显式返回快照 deepseek-v4-1-flash-261214、xhigh、max 8192、每逻辑轮至多一次重试、裁判0。用户已授权两组**合计 max_requests=32、max_total_tokens=150000、UNPRICED**。按实际已用与下一项物化输入代理+最大输出做发前保守预留；若无法在批准总额度内继续则硬停，未知usage或致命错则不运行关联组。16KiB历史槽和所有满额输出/重试的最坏粗代理包络不等于实际token，也不作为整批门槛。单题截断/格式耗尽只标失败并跳过同臂依赖，其他独立题继续。

阶段二实际入口退出2，`gateway_credential_missing_before_send`。已检查指定网关环境变量及本机原有DSH凭据来源可用性（没有适用授权凭据）；未发匿名请求，没有替换为其他provider。**实际请求0，返回0，成功0/模型失败0，20轮未派发，真实计费token用量0，实际延迟n=0、P50/P95未定义，货币成本UNPRICED未知报价、没有任何本轮API消费。** 不生成替身中文，不给零分。获得指定网关已授权凭据后，续用同一冻结计划、同一总额度，关联计划仅用实际剩余余额；不发布知识包、不自动RSI。未授权额外低思考实跑。

## 4. 本地证据及复现

产物在项目 `artifacts/explain/`，全部真实局面、请求、审批、原始输出和权重不提交Git。

| 目录 | 内容 |
|---|---|
| r3-history-import/ | 正式重导公开/受限分区；reports/w3-r3-history-audit.json |
| r3-w1-template-audit/report.json | 逐屏机制核对 |
| r3-w5-knowledge/reports/knowledge.md | 五组真实召回策略 |
| r3-preflight-primary/reports/wire-requests.md | 16个正式预发送请求，受限JSONL与预算 |
| r3-preflight-follow/reports/wire-requests.md | 4个关联请求 |
| r3-w2-review/reports/phase1-audit.md | 20轮正式独立审计及审计计划摘要 |
| r3-w2-review/reports/real-exs-comparison.md | 20轮无真实返回的逐题缺项；尚无可评原文，不冒充实际答复 |
| r3-w2-review/metrics/real-usage-independent-readback.json | 0派发、未测延迟、无费用伪估 |
| r3-w4-probes/audit.md | T2-F/G、T3四格全部实证，result.json/preregistration.json/independent-recheck.json |
| r3-coordinator-stage1/ | 全仓pytest与Ruff实录、授权本地计划、实际入口拒收日志 |
| r3-baseline-verification/ | 上游基线隔离回归 |

```powershell
$env:PYTHONPATH='src;artifacts/explain/_devtools'
$env:PYTHONDONTWRITEBYTECODE='1'
python -m spire_rsi.cli explain history-import --runs ../data/runs --selections artifacts/explain/r2-history-selection/locators.json --catalog ../data/knowledge/sts2_v01150_zh.json --output-dir artifacts/explain/recheck-r3-history
python -m spire_rsi.cli explain real-preflight --history-dir artifacts/explain/r3-history-import --config configs/dsh-volcano-gateway.yaml --output-dir artifacts/explain/recheck-r3-main --expected-model deepseek-v4-1-flash-261214 --retries 1
python -m spire_rsi.cli explain real-preflight --history-dir artifacts/explain/r3-history-import --config configs/dsh-volcano-gateway.yaml --output-dir artifacts/explain/recheck-r3-follow --diagnostic A_follow --expected-model deepseek-v4-1-flash-261214 --retries 1
..\.venv\Scripts\python.exe -B -m spire_rsi.explain.round3_probes --external-root .. --output-dir artifacts/explain/recheck-r3-probes
python -m pytest -q -o addopts= -p no:cacheprovider
python -m ruff check --no-cache .
git diff --check
```

用新目录，勿覆盖原始产物。待凭据准备妥当后再发真实请求，读完整实际正文并5维初评；未来同版帧包依合作者需求单获准后采集、重推、独立评测。
