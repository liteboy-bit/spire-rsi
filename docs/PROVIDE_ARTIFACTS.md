# M0 产物状态与复核

截至 2026-12-26，M0 所需的本地产物已经齐备：

- SpireNet v2.2 源码、`py/spire/train.py`、C# `SpireHost` 源码：`vendor/spirenet/`
- v2.2 词表与移除评级：`runtime/vocab/spirenet-v2.2/`
- 六个 v2.2 checkpoint：`runtime/models/spirenet-v2.2/`
- 匹配 v2.2 的推理包：`vendor/spire-advisor-server/`（来自 SpireAdvisor v1.7.4 release `server/`）
- STS2 v0.114.0 游戏文件：`vendor/spirenet/host/game/`（原始提取在 `artifacts/incoming/sts2-v0.114.0/`）
- Calc5/Calc6 补丁版 SpireHost：`vendor/spirenet/host/dist/20261226-145511-rsi-v22-calc6b/`
- 火山网关 LLM 配置：`configs/dsh-volcano-gateway.yaml`

`fast_native_runtime.dll` 是可选私有加速路径，不是 M0 必需，当前没有也不阻塞实验。

## 1. 复核产物

```powershell
cd work\spire-rsi
python .\scripts\check_artifacts.py
$env:PYTHONPATH = "src"
python -m spire_rsi.cli doctor
```

`check_artifacts.py` 会校验词表/目录哈希和六个 `.pt` 的 SHA-256；`doctor` 会报告 `spire:checkpoints`、`spire:host_dist`、`spire:game_dir` 等状态。

## 2. 复核 SpireNet v2.2 基线

```powershell
cd work\spire-rsi
$env:PYTHONPATH = "src"
python -m spire_rsi.cli spirenet-eval --characters IRONCLAD --seeds 11 --ascension 10 --max-decisions 1000
```

去掉 `--characters` 会依次跑六个角色。每次只加载一个角色的 checkpoint；CPU 单进程单局约 1.5–3 分钟，六进程并行时约 4–5 分钟/局。合并核对结果在 `artifacts/baseline/seed11-asc10-all.json`；完整路径和验证记录见 `docs/ENVIRONMENT.md`。

## 3. 可选：重建 SpireHost dist

当前补丁版 dist 已可用；只有换游戏版本或改动 C# 源码时才需要重建：

```powershell
cd work\spire-rsi\vendor\spirenet
$env:DOTNET_ROOT = (Resolve-Path "..\..\..\tools\dotnet").Path
$env:PATH = "$env:DOTNET_ROOT;$env:PATH"
dotnet build host\SpireHost\SpireHost.csproj -c Release -nodeReuse:false -p:UseSharedCompilation=false
powershell -NoProfile -ExecutionPolicy Bypass -File host\make-dist.ps1 -Label rsi-v22-calc6
host\dist\<stamp>-rsi-v22-calc6\SpireHost.exe --verify-dist
```

## 4. 可选：`fast_native_runtime.dll`

若后续拿到与 v2.2 匹配的 `fast_native_runtime.dll`（Calc6r4、`reset_flags=134216475`、ABI v2），放到 `runtime/bin/fast_native_runtime.dll`，或设置 `SPIRE_FAST_RUNTIME`。没有它时使用公开 C# `SpireHost` 即可。

## 5. Git 边界

大二进制、checkpoint、游戏文件、词表和日志都不提交到 git；仓库只跟踪源码、配置模板和文档。
