# M2-04 谱系归档与持久性复测

## 契约

本步把 harness 候选的完整证据链持久化，规则以 [ADAPT-005](ADAPTATION-LOG.md) 为准：

- 候选快照必须保存版本、父版本、kind、公开 content 和非空改动理由。
- 门控结果引用已注册的 baseline 与候选；只有 `spire-statistical-gate-v1` 报告的
  `selected_candidate` 才能晋级。
- 晋级要求报告 baseline 是当前 incumbent，候选父版本等于当前 incumbent 的 artifact
  版本，而且同一候选只能晋级一次。
- 持久性复测针对已晋级候选，至少发生一次后续晋级后才能登记；复测报告的 baseline 必须
  等于该候选晋级时的 baseline。沿用 ADAPT-004 的原门限，不增加或放宽统计规则。
- `retained` 三态：报告的候选行 `eligible=true` → `true`；完整但未通过 → `false`；
  数据不完整 → `null`。缺失数据不当作保留失败。
- 本步不调用模型，不改变模型输入、动作协议、候选内容或门控阈值。

## 实现

- `src/spire_rsi/harness/lineage.py`：`LineageArchive`、`LineageError`。
- 单一追加式 JSONL 台账；每次写入 `flush` + `fsync`，写入前先在状态副本上验证事件。
  启动时从头重放并重建候选索引、incumbent、门控、晋级和复测历史，不依赖独立快照文件。
- 事件类型：
  - `root`：初始 incumbent 和不可变快照。
  - `candidate`：新候选、父版本、理由。
  - `evaluation`：完整门控报告；核验 baseline/候选已注册、行数与选择结果。
  - `promotion`：引用门控事件；核验选中、当前 baseline、父版本和唯一晋级。
  - `retest`：引用后续门控事件；核验至少一次后续晋级、报告记录顺序、原 baseline 和
    重复登记。
- 每个事件带 schema 版本、连续序号、`evt-XXXXXX`、UTC ISO 8601 时间和事件类型。
  未知事件、不连续序号、坏 JSON、未知候选、重复 id/version、禁用键、结构不一致的
  门控报告和重复复测均被拒绝。
- 查询接口：`snapshot()`、`history()`、`candidate()`、`ancestors()`、`retests()`；
  返回深拷贝，调用方改返回值不会污染台账。
- 不强制 `artifact.version` 必须等于内容哈希；根快照可能来自外部冻结版本，候选版本
  由 M2-02 的 `apply_edit` 负责内容寻址。

## 验证

- `tests/test_lineage.py` 13 项覆盖：根/候选注册、重启恢复、父快照和理由、禁用键、
  未注册候选、伪造门控选择、真实 `evaluate_gate` 报告兼容、晋级约束、当前 baseline、
  父版本、唯一晋级、后续晋级门槛、复测记录顺序、原 baseline 锁定、`retained`
  true/false/null、重复复测和坏台账拒绝。
- `$env:PYTHONPATH='src'; python -m pytest --disable-warnings tests\test_lineage.py`
  → `13 passed in 0.22s`，退出码 0。
- `$env:PYTHONPATH='src'; python -m pytest --disable-warnings`
  → `653 passed in 4.02s`，退出码 0。
- `python -m ruff check src tests scripts\evaluate_gate.py`
  → `All checks passed!`，退出码 0。

## 边界与限制

- 本步只提供归档与复测记录能力；实际候选生成、接入 runner、晋级后的真实复测运行和
  完整 RSI 外环调用仍由 M2-00/M2-05 完成。
- 台账是单写者设计；同目录并发写进程没有文件锁，运行时应由一个外环写者独占。
- 校验的是结构、引用和门控选择的一致性；文件系统本身没有防篡改能力，台账也不含
  外部签名或哈希链。
- `retained` 判定复用晋级门控报告中的 `eligible`，包括原有全部 guardrail；本步未
  实际运行新模型，也没有产生真实候选晋级或持久保留结论。
