# LLM 动作与日志协议（M1-02）

版本：`spire-action-v1` / `spire-decision-log-v2` / `spire-episode-log-v1`。2026-12-27 +08:00 起新决策日志写入 v2，增加公开观测与合法动作诊断证据；历史 `spire-decision-log-v1` 产物只读保留。协议定义在 `src/spire_rsi/protocol.py`，`llm-eval` 默认使用严格 JSON 动作协议；复现 M0 的旧文本协议时显式传 `--action-format legacy-text`。

## 动作 JSON

模型每回合只允许输出一个 JSON 对象：

```json
{"schema_version":"spire-action-v1","action_index":0}
```

- `action_index` 是 `ACTIONS` 列表中零基方括号编号；
- 对象只允许这两个字段，禁止额外字段、markdown 代码围栏、正文解释；
- `schema_version` 必须精确等于 `spire-action-v1`；
- 索引必须是整数（拒绝 `true`/字符串/负数）且落在 `0..len(actions)-1` 的合法动作范围内；
- 解析失败、版本错误、字段不完整、额外字段或越界都记为无效回复：先按修正提示重试一次，仍失败则回退到 `END_TURN`（找不到时动作 0），并计入 `invalid_replies` / `repair_requests` / `fallbacks`；
- 动作标签由公开 `ACTIONS` 渲染器生成，模型不直接编造动作 ID，也不会拿到隐藏信息。

JSON Schema 常量可从 `spire_rsi.protocol.ACTION_JSON_SCHEMA` 读取。

## 日志 schema

`llm-eval --decision-log` 每行一条 `spire-decision-log-v2`：

```json
{
  "schema_version": "spire-decision-log-v2",
  "action_protocol": "json",
  "step": 1,
  "step_id": 1,
  "kind": 2,
  "act": 1,
  "act_floor": 1,
  "total_floor": 1,
  "action": 0,
  "label": "END_TURN",
  "public_observation": "...exact public user message rendered for this decision...",
  "legal_actions": ["END_TURN"],
  "response": "{\"schema_version\":\"spire-action-v1\",\"action_index\":0}",
  "invalid_attempts": 0,
  "invalid_texts": [],
  "first_finish_reason": "stop",
  "fallback": false,
  "ledger": {
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "reasoning_tokens": 0,
    "total_tokens": 0,
    "latency_seconds": 0.0
  },
  "render_seconds": 0.0
}
```

- v2 诊断证据：`public_observation` 保存该步实际渲染给模型的公开 user 消息，`legal_actions` 保存同一步的合法动作标签；二者只写入本地日志，不改模型输入、动作 schema 或策略行为。历史 v1 没有这两个字段，失败挖掘器继续按 v1 可观测信号处理；
- 每局摘要保留既有 `schema: "llm-episode-v1"` 兼容字段，并新增：

- `schema_version: "spire-episode-log-v1"`；
- `action_protocol`: `json` 或 `legacy_text`；
- `policy.action_schema_version`: JSON 协议为 `spire-action-v1`，旧文本协议为 `legacy-text`；
- 楼层字段：决策日志记录该决策执行前的 `act`（1 基幕号）、`act_floor`（幕内层数）和 `total_floor`（整局累计层数）；摘要记录 `furthest_floor`（整局观察到的最大 `total_floor`）和 `final_floor`（最后一次观察值）。`G.TOTAL_FLOOR` 是整局累计进入的地图点数，重置时为 1，因此“爬到第几层”取 `furthest_floor`，不是幕内的 `act_floor`；
- 既有计数字段：`decisions`、`invalid_replies`、`repair_requests`、`fallbacks`、`usage`、`timing`、`model_seen`、`error` 等。

写入前分别调用 `validate_decision_record()` / `validate_episode_summary()`，缺少必填字段、版本不符、协议名不符、楼层字段类型不对、`furthest_floor < final_floor` 或 `terminal` 与 `result` 不一致会显式报错。

旧产物缺少楼层字段时，可用 `scripts/annotate_floors.py` 对已记录动作做确定性重放并回填，不新增 LLM 调用：

```powershell
$env:PYTHONPATH = "src"
python scripts\annotate_floors.py --output-dir artifacts\llm-eval\m1-03-meta-val-json
```

## 命令与验证

```powershell
cd work\spire-rsi
$env:PYTHONPATH = "src"
python -m pytest -q tests\test_protocol.py
python -m pytest -q tests\test_data_splits.py tests\test_protocol.py
```

验证结果：`tests/test_protocol.py` 15 passed；覆盖合法动作、版本/字段/类型/越界/代码围栏拒绝、旧文本协议兼容、decision v2 公开观测/合法动作必填校验及 summary 必填字段与 terminal/result 一致性。

M0 A10 旧基线产物仍是 `legacy-text` 动作协议的诊断记录；后续 M1-03 零样本（含 JSON schema 和 few-shot/grammar 约束）按新协议运行并在报告中单独标注协议版本。
