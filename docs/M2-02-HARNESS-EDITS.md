# M2-02 原子化 harness 编辑

日期：2026-12-27 +08:00

## 目标与边界

M2-02 提供可检查、可版本化的小步编辑原语。一个候选只允许改变一个公开 harness 路径；基础快照保持原样，候选携带父版本与内容寻址版本号。这里只构造候选，不负责评测、晋级、持久化或自动回滚；归档与复测属于 M2-04，统计门控属于 M2-03。

当前支持的公开区段与路径根：

| `EditKind` | 内容根 |
| --- | --- |
| `prompt` | `prompt` |
| `skill` | `skills`（按稳定 skill id 存放的映射） |
| `memory` | `memory` |
| `tool_policy` | `tool_policy` |
| `control_flow` | `control_flow` |
| `serializer` | `serializer` |
| `retrieval` | `retrieval` |

## 编辑契约

`HarnessEdit` 包含 `kind`、`path`、`operation`、`value` 和 `rationale`。`path` 是非空字符串键元组，第一段必须与 `kind` 对应。`operation` 为 `set` 或 `delete`；删除必须落在区段内部且不携带 `value`，区段根保持存在。新值与现有值完全相同、父路径缺失、删除目标缺失、非 JSON 值、产生含禁用键的产物都会被拒绝。

`apply_edit(base, edit)` 的顺序是：校验基础快照 → 深拷贝内容 → 修改单一路径 → 计算规范 JSON 的 SHA-256 前 16 位作为 `h-...` 版本 → 校验候选快照。候选的 `parent` 指向基础版本，`kind` 写成 `candidate`，`note` 保存编辑理由（缺省为 `kind:operation`）。相同公开内容得到相同版本；基础对象与其嵌套内容不被修改。

示例：

```python
from spire_rsi.harness import EditKind, HarnessEdit, apply_edit

candidate = apply_edit(
    base,
    HarnessEdit(
        kind=EditKind.PROMPT,
        path=("prompt", "system"),
        value="Choose one legal action. Check incoming damage first.",
        rationale="M2-01: visible high-damage intent was not blocked",
    ),
)
```

## 已验证不变量

- 单个 `HarnessEdit` 只有一个路径，因此候选的结构性差异限于该路径。
- 原基础快照保持不变；可连续在两个候选上分别编辑，父链不会串线。
- 版本由规范 JSON 确定，不依赖当前时间、运行目录或 Python 对象身份。
- `prompt`、`skills`、`memory`、`tool_policy` 以及另外三个公开控制区段都能被其对应 `kind` 修改。
- 禁用键、空路径、类型错配、无效删除、无变化修改和非 JSON 值被拒绝。
- 该模块不读取评测种子、SpireNet 输出、隐藏抽牌或未来 RNG。

限制：路径遍历只支持映射键，不支持单个数组下标插入；skill 通过 `skills/<id>` 索引。当前评测 runner 尚未消费 `HarnessArtifact`，所以本轮完成的是编辑核心，不是模型行为变化，也不需要新增行为 `ADAPT` 记录。

## 复现

```powershell
$env:PYTHONPATH='src'
python -m pytest -q tests\test_harness.py tests\test_harness_edits.py
python -m ruff check src\spire_rsi\harness\edits.py tests\test_harness_edits.py
```

结果：目标测试 `17 passed`，退出码 0；Ruff `All checks passed!`，退出码 0。

验收结论：M2-02 的编辑核心已完成（17 项目标测试与全量 629 项测试通过）。候选 artifact 接入实际评测 runner 属于 M2-03 的配对门控与 M2-05 的 D/E 运行；归档属于 M2-04，不改变本模块的完成判定。
