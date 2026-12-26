# 数据划分（M1-01）

版本：`M1-01-v1`；落盘：2026-12-26 +08:00。主机环境固定为 STS2 v0.114.0、Calc6r4 / `reset_flags=134216475`、Standard solo、Ascension 10；首批角色为 IRONCLAD。种子范围为闭区间，同一 seed 不得跨划分复用。

| 划分 | 种子范围 | 数量 | 用途 | RSI 可访问性 |
|---|---|---:|---|---|
| `meta-train` | 1000–1099 | 100 | 采集失败轨迹、生成候选 | 可执行、可读取 |
| `meta-val` | 2000–2029 | 30 | 候选筛选与统计门控 | 执行时使用，RSI 只读取汇总结果 |
| `test` | 3000–3029 | 30 | 最终报告 | 封存；RSI 阶段禁止访问 |
| `OOD-test` | 待 M4-01 定义 | — | 角色/内容/规则泛化 | 不进入当前划分 |

`11–26` 是 M0 吞吐与完整单局使用的诊断种子，已登记在 `configs/data-splits.yaml` 的 `diagnostic_seeds` 中，不进入任何训练、验证或测试划分。

## 封存规则

- 主代码通过 `src/spire_rsi/splits.py::load_data_splits()` 读取清单；默认 `access="rsi"`。
- 对 `test` 调用 `splits.seeds("test")` 或 `access="rsi"` 会抛出 `SealedSplitError`；只有最终评测显式使用 `splits.seeds("test", access="final")` 才可取得种子。
- 候选生成器、notes、记忆、提示词、技能和检索库不得包含 `test` 种子或其评测结果；`meta-val` 只允许接触汇总指标，不把逐局隐藏信息写入候选。
- 在最终评测解锁前，`test` 不得进入任何 LLM/RSI 自动循环；若需临时复查，必须先记录解锁原因、时间、操作者和评估版本，并在报告中单独列出。
- 角色或 OOD 扩展不得复用现有划分中的种子；新增切片需在 `docs/DATA-SPLITS.md` 和 YAML 清单中先登记再运行。

## 代码接口

```python
from spire_rsi.splits import load_data_splits

splits = load_data_splits()
train_seeds = splits.seeds("meta-train")
val_seeds = splits.seeds("meta-val")
# 仅最终报告阶段：
# test_seeds = splits.seeds("test", access="final")
```

`load_data_splits()` 会校验三个划分键完整、范围合法、互不重叠，并确认 `test` 仍处于 sealed / `rsi_access: forbidden` 状态。`splits.train_val_seeds()` 只返回 RSI 阶段可用的 130 个种子。

## 复现与验证

```powershell
cd work\spire-rsi
$env:PYTHONPATH = "src"
python -m pytest -q tests\test_data_splits.py
```

验证结果：4 passed；覆盖范围与数量、`meta-train`/`meta-val` 可访问、`test` 封存拒绝与最终解锁、重叠划分被拒绝、未知划分被拒绝。

证据：`configs/data-splits.yaml`、`src/spire_rsi/splits.py`、`tests/test_data_splits.py`。
