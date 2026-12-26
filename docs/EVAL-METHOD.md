# meta-val 零样本基线评测（M1-03）

配置：`configs/data-splits.yaml::meta-val`（2000–2029，30 个种子）、IRONCLAD、Standard solo、A10、`reset_flags=134216475`、严格 `spire-action-v1` JSON 动作协议、冻结网关模型 `deepseek-v4.1-flash`（`reasoning_effort=xhigh`）。基线不附加 notes，也不使用 SpireNet 标签或隐藏信息。

## 运行命令

```powershell
cd C:\Users\zouwei\Documents\deepseek-harness\default-workspace
.\work\spire-rsi\scripts\with_dsh_gateway.ps1 python .\work\spire-rsi\scripts\eval_llm_val.py --workers 4
```

默认输出目录：`artifacts/llm-eval/m1-03-meta-val-json/`：

- `seed-<seed>.json`：单局摘要（含 usage、timing、invalid/repair/fallback、host log tail）；每个种子完成后原子写入；
- `seed-<seed>.jsonl`：逐决策协议日志；
- `aggregate.json`：从成功种子重建的汇总，含置信区间、错误种子列表和楼层统计；
- `artifacts/llm-eval/m1-03-meta-val-json.log`：后台运行日志。

运行器只调用 `load_data_splits().seeds("meta-val")`（默认 RSI 访问级别），封存 `test` 会被 `SealedSplitError` 拒绝。批次可恢复：已有成功摘要的种子会跳过，错误/缺失种子会重跑；加 `--force` 可全部重跑，`--limit N` 用于试运行。

## 指标定义

- `win_rate = wins / n_completed`；错误局不计入分母，但在 `n_errors` / `error_seeds` 中单独列出；
- `win_rate_ci95`：Wilson score 95% 置信区间；
- `invalid_reply_rate = invalid_replies / requests`；`fallback_rate = fallbacks / decisions`；
- `llm_calls_per_game = requests / n_completed`，`tokens_per_game = total_tokens / n_completed`；
- `mean_furthest_floor`：成功种子 `furthest_floor` 的均值；`max_furthest_floor`：观测到的最高层；`furthest_floor_by_seed` 保留逐种子值。`furthest_floor` 取整局 `G.TOTAL_FLOOR` 最大值，即累计进入的地图层数（重置时为 1）；
- 同时记录 prompt/completion/reasoning token、平均 LLM 延迟、单局 wall time 和整批 wall time；
- 汇总 schema 为 `spire-eval-aggregate-v1`，指标实现见 `src/spire_rsi/eval_stats.py`。

## 试运行证据

5 决策 smoke：seed 2000，`--max-decisions 5 --workers 1`，退出码 0；5 requests / 5 decisions、8,274 tokens（reasoning 6,182）、平均 LLM 10.35s、invalid 0、fallback 0、批次 53.63s。截断局 `result=INCOMPLETE` 只用于验证协议与日志链路，不作为胜率结果。证据：`artifacts/llm-eval/m1-03-smoke/`、`m1-03-smoke.log`。

## 正式运行

2026-12-26 16:44 +08:00 重启完整 30 个 `meta-val` 种子、4 个并发 worker 的后台任务；job `pwsh-93198f08f13b4576`。首轮 job `pwsh-d167d823ab55442d` 在非法回复修复路径触发 `KeyError: '"schema_version"'`，修复提示格式并增加回归测试后已停止并重启。日志与产物写入上述目录。完成后把 `aggregate.json` 的胜率、置信区间、invalid rate、token/延迟和失败种子写入 `docs/PROGRESS.md`，并作为 M1-04 的对照基线。
