# EX 共享约定 v1

[调度](README.md) · [研究方案](../SpireAdvisor-Explanation-Research-Plan.md) · [样例](CASES.md)

以下为实施接口。路径相对 `src/spire_rsi/explain/`。先定 JSON 可序列化的数据契约，再换真实解码器。模块导入不得加载权重、要求 Host 或发网络请求。缺真实依赖必须给明确原因。各代理先用自己的测试桩满足接口，不反向改别人文件。接口变更交主代理协调。

## 一、共用格式

新记录以 `schema=ex.<类型>/1` 标版本，UTF-8，拒收重复键和非有限数字。规范化时保持语义有序列表，只对无序集合排序。各记录可在各自分区通过不透明 `case_id` 关联。模型请求由白名单字段新建，不把记录整体序列化发出。

| 类型 | 必需信息 | 使用规则 |
|---|---|---|
| manifest | experiment_id、source、transport、game_build、advisor_version、codec、reset_flags、table_count、资源摘要、角色、难度、设备、精度、护栏、预算、split_id | 只有研究端可读。校验同一包内实际值和清单一致 |
| case | case_id、scene、role、act、floor、ascension、player、deck、map、inventory、links、selection、actions、facts、missing | 六类信息始终有位置。每组状态为 complete / partial / unknown / not_applicable，缺项有 reason，不填虚构零值 |
| action | action_key、verb、source、target、instance、upgrade、slot、position、合法性及限制 | 实体为 canonical_id，例如 card:DARK_EMBRACE。必要时增加语义区分项。两个动作仍冲突就标 ambiguous_action，不靠原 row 消歧 |
| teacher | case_id、layer、ordered_keys、allowed_keys、banned、forced_key、top_key、scores、history_status、source_digest | layer 为 policy / advisor / client。分数与行号映射只在受限区。缺值用 null 和 reason。禁止从文本标签重建 logit |
| intervention | case_id、pair_id、预登记改动、参照动作对、实际字段差异、验证报告、全量前后分数、翻转、status | 无效对照仍保存原因。不得复用原帧合法集合代替变体检查 |
| prediction | case_id、ordered_prediction、tie_keys、direction、flip、abstain、prediction_digest | 评分端将一次性短编号映回动作键。盲测进程无答案、无真实映射和变体结果 |
| evidence | evidence_id、case_id、scope、比较双方、条件、事实、差值、例外、局限、status、version | scope 区分机制、同屏、跨局、分支、风险。禁止把其他候选组合当作本屏对照 |
| answer | case_id、arm、mode、visible_keys、claims、evidence_ids、plan、text、响应来源、请求账本、延迟 | 只保存对外正文和可核验主张，不记录隐藏思维链。账本按请求记，包括重试、裁判、失败和修复 |
| artifact | artifact_id、parent、single_change、scope、evidence_ids、evaluation、cost、approval、expiry、rollback | 审核前只在研究端可见。与原始证据分开保存 |
| branch | pair_id、window、executed_key、history_mode、prefix_match、资源、状态和原因 | 分开存调度私有字段。终局 win/loss 与 act1_complete、truncated、error 分开 |

执行证据状态统一为 `pass`、`fail`、`blocked`、`not_run`。题目和对照另用 `valid`、`invalid`、`unknown`，附带原因和可评指标。缺真机材料写 blocked，夹具通过写单独的 pass，两者不得相互覆盖。

## 二、文件边界与接口

约定下列入口参数和返回语义，具体内部类由负责人决定。命令行由主代理适配。函数只读输入，失败返回可分类的错误，不吞掉异常伪造默认判断。

| 代理 | 入口 | 提供给其他人的结果 |
|---|---|---|
| W1 | `records.validate(kind, record)`、`public.project(snapshot, resources, locale)` | 通过校验的记录或带字段路径的错误。project 接公开中间记录，不接原始字节。产生 case 和独立的本地动作映射 |
| W2 | `splits.partition(groups, plan)`、`blind.make_question(case, nonce)`、`metrics.score(prediction, teacher, mapping, policy)` | 分组清单、盲测题与隔离映射、带分母和排除原因的分数 |
| W3 | `sources.inspect(manifest, capability)`、`capture.read_bundle(path)`、`teacher.infer(frame, history, profile)` | I/H 分项报告、公开 snapshot 与分离的受限 teacher 和可选帧句柄。infer 只在本地受控进程解码 |
| W4 | `invariants.check(frame, profile)`、`probes.compare(base, spec, backend)` | 校验清单、干预记录。backend 由 W3 提供或本地替身注入 |
| W5 | `audit.compare(case, teacher)`、`evidence.build(case, comparisons)`、`knowledge.retrieve(case, allowed, budget)`、`export.verify(package, consumer)` | 全候选比较、证据、带 token 账本的召回和准入结果 |
| W6 | `questions.compose(case, mode, context)`、`evaluate.screen(pair, rubric)`、`improve.propose(failures, parent, limits)` | 模型可见输入、初筛结果、带父版本的候选。盲测走 W2，不能传入答疑上下文 |
| W1 续打 | `replay.restore(prefix, backend, mode)`、`branches.summarize(pairs, windows)` | 前缀一致性和分支窗口统计。只在 H 通过后接真实 Host |

W3 的 snapshot 最低字段采用 case 中的同名局势字段和动作描述，不含排名与评分。实体引用保留类型、规范 ID、实例、升级和目标。用单独映射与教师动作关联。题面重排只发生在 W2，W1/W3 的原始行号和受限映射不能传给模型。W5 召回只从已按分组排除的候选池选择，W6 不直接读完整教师库。

### 联调时先核对同一道 T4

| 交接点 | 交出的内容 | 接收方应当能验证 |
|---|---|---|
| W1 → W2、W5 | 人工奖励屏，三项语义键 A、B、跳过，独立实例 | 交换显示位置后仍指向同一动作。教师和题面分开 |
| W2 → W6 | 仅短编号和已置乱的公开内容 | 不含教师顺序、分数和真实映射。伪造编号应被拒绝 |
| W3 → W5、W2 | 评分端替身，A = −1.2、B = −2.7、跳过 = 0 | 首选跳过，m = 1.2。若预测 A，Regret = 1.2 |
| W5 → W6 | 答疑端揭示首选和允许的对比依据 | 正文不能把 A 高于 B 写成该拿 A。去掉分数后仍应说对排序，不再引用差值 |
| W4 → W2 | 人工变体只把 A 改到 −0.2，其他项不变 | A 相对跳过上升 1.0，首选不变，m = 0.2。仅检验统计，不计作真实干预 |

盲题输入中的可见编号、评分端的原始映射和答疑时的推荐分别生成。教师记录只在预测封存后用于揭示。干预与旧局映射必须留在评分进程。同一批内不得按到达顺序关联。

## 三、试点统一计分

1. 按同一合法集合取最大 logit 与次大值的差 m。仅当首选未被护栏改写、至少两个合法动作、所有所需分数有限且同尺度时分桶。m 小于 0.3 为近并列，从 0.3 到小于 1 为中等，1 及以上为强。缺分、强制、单项、首选与 argmax 冲突各自分层。分桶不称为胜率。干预幅度 `Δg` 另算。
2. 正确并列集合包含所有距最高分严格小于 0.3 的合法项。报严格 Acc@1、首选在并列集合内的容差命中率、预测并列集合与真实集合的 F1。仅说“差不多”而不指明候选，不能算命中。Top-2 指原版首选出现在预测前两位的比例，只看至少 3 项的题。成对排序按非并列动作对计算，缺失顺序不得计正确，另报可比覆盖率。
3. Regret 为最大合法 logit 减预测首项 logit。按模型、版本和场景分层，计算均值、中位数、P90 与有效覆盖，同时比较两版本都能计分的共同样本。无效回答和弃答在严格命中中按未命中计，不能赋零遗憾。禁止以减少有效覆盖换取晋级。公开题无 logits 时只报可计算项。
4. 方向用干预后减干预前的同一动作对分差。阈值来自独立的重复推理校准，记录误差带与模型指纹。落在误差带内为近似不变，其他按正负分。报三类宏 F1、翻转召回、未翻转误报率和各类支持数。缺类标注不足，不静默给满分。
5. 人工盲评沿用主方案五项各 0–2 分。位置交换后映回同一候选，平局为独立结果。出现教师异常时评分看是否准确指出风险，不能奖励为首选补造理由。

## 四、默认预算、隔离和交付

- EX0 禁用附加知识。EX1、EX2、EX3、EX2-manual 每次最多 4 条且连格式不超过 800 输入 token。基础题面与全部合法候选另计。记录被合并、排除和淘汰的项与原因。
- 每个试验在 `artifacts/explain/<experiment_id>/` 下独立保存 manifest、public、restricted、metrics、reports。原始载荷只在源端受控内存中处理。获准跨机传输的重编码包也属于受限资料，禁止提交 Git。即使是公开信息也要清理隐藏分支、凭据、种子、运行路径和私人资料。
- 各自测试放 `tests/explain/wN/`，仅用自写小型数据，不要求 CI 存在游戏或服务。主代理的跨模块测试放 `tests/explain/integration/`。临时实验、真实数据和模型回复不能进入 fixtures。
- 子代理报告列出负责文件、接口、验证命令、通过/失败/未运行数、真实或替身、下一项依赖和仍可能错的边界。具体任务编号以 [TASKS](../TASKS.md#ex) 为准。
