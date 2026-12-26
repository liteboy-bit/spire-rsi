# 环境准备记录

日期：2026-12-26。记录本机当前可用内容、产物位置与 M0 验证结果。

## 本机检查结果

| 项目 | 状态 |
|---|---|
| Python | 3.12.10 |
| uv | 0.14.0 |
| git | 可用 |
| node | 可用 |
| 核心 Python 包 | numpy、pydantic、PyYAML、httpx、rich、pytest 可用 |
| PyTorch | 2.14.1+cpu，CUDA 不可用 |
| nvidia-smi / 独立 GPU | 未发现 |
| rustc / cargo | 未发现 |
| gh CLI | 未发现 |
| Ollama / llama.cpp / vLLM | 未发现 |
| `.NET SDK` | 9.0.100，路径 `work/tools/dotnet/dotnet.exe` |
| `fast_native_runtime.dll` | 未发现；公开源码/发布包不含 |
| SpireNet v2.2 训练代码 | 已获取：`vendor/spirenet/py/spire/train.py` |
| SpireNet v2.2 `vocab` / `catalog` | 已获取并校验：`runtime/vocab/spirenet-v2.2/` |
| SpireNet v2.2 checkpoint | 已获取并校验：六个 `.pt` 在 `runtime/models/spirenet-v2.2/` |
| STS2 v0.114.0 游戏文件 | 已准备：`vendor/spirenet/host/game/` |
| 匹配 v2.2 的推理服务 | 已获取：`vendor/spire-advisor-server/`（SpireAdvisor v1.7.4 `server/`） |
| Calc5/Calc6 SpireHost | 已构建：`vendor/spirenet/host/dist/20261226-145511-rsi-v22-calc6b/` |
| LLM | 火山网关 `deepseek-v4.1-flash`，已配置并烟测通过 |

## 结论

M0 的端到端闭环已跑通：公开 C# `SpireHost`（已补 Calc5/Calc6 观测编码）、SpireAdvisor v1.7.4 匹配推理包、六个 SpireNet v2.2 checkpoint 可以在本机 CPU 上完成真实对局。2026-12-26 用 seed 11、Ascension 10 对六个角色各跑一局，六局全部 `WIN`（详见下文“M0 验证结果”）。

`spire.train` 训练/环境包装代码与 `vocab` / `catalog` 已经取得；`fast_native_runtime.dll` 仍是可选私有加速路径，不是 M0 必需，也不阻塞后续 LLM + RSI 实验。

公开 `SpireHost` 路径需要 .NET 9 SDK、Python 3.10+ 和游戏文件；它不需要 Rust 工具链，也不需要 `fast_native_runtime.dll`。只有确认拿到私有 `fast_native_runtime.dll` 时，才需要额外验证 ABI v2 路径。`spire.train` 的训练/评测命令默认就是通过 `SpireHost.exe --serve` 启动游戏宿主。

## 快速检查

```powershell
cd work\spire-rsi
uv sync --extra dev
uv run spire-rsi doctor
uv run spire-rsi doctor --json
uv run pytest -q
```

如果本机直连 PyPI 较慢，可给 `uv sync` 追加镜像参数：

```powershell
uv sync --extra dev --default-index https://pypi.tuna.tsinghua.edu.cn/simple
```

在 `.venv` 尚未同步时，也可直接用系统 Python 3.12 运行同一套代码：

```powershell
$env:PYTHONPATH = "src"
python -m spire_rsi.cli doctor
python -m pytest -q
```

`doctor` 的 `core` 检查通过即表示 Python 研究代码可以运行。`artifact` 检查用于提醒运行时、模型和 LLM 配置是否到位。`--strict` 会在任意可选检查未通过时返回非零退出码。

## LLM：DSH 火山网关

已提交的配置文件：`configs/dsh-volcano-gateway.yaml`。

- provider：`volc-gateway`（OpenAI-compatible）
- base URL：`https://st8tp3ajl0df3n8b8l8qu.apigateway-cn-beijing.volceapi.com/v1`
- model：`deepseek-v4.1-flash`
- `reasoning_effort: xhigh`
- temperature `0`，max tokens `2048`，timeout `180s`
- 进程环境变量：`SPIRE_LLM_API_KEY`，由 wrapper 从 DSH 的 `VOLC_GATEWAY_API_KEY` 映射

运行烟测：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\with_dsh_gateway.ps1 python -m spire_rsi.cli llm-smoke --config .\configs\dsh-volcano-gateway.yaml
```

`with_dsh_gateway.ps1` 从 `%DSH_HOME%\.credentials.yaml` 或 `%USERPROFILE%\.dsh-beta\.credentials.yaml` 读取凭据，只在当前进程设置 `SPIRE_LLM_API_KEY`，不把 key 写入仓库或日志。

2026-12-26 烟测结果：模型返回 `deepseek-v4-1-flash-261214`，文本 `OK`，`finish_reason=stop`，`reasoning_chars=186`，`usage=36+49+47=85`，延迟约 `0.926s`。

## SpireNet v2.2 产物

### 已就绪

| 产物 | 本地路径 | 校验 |
|---|---|---|
| v2.2 源码/训练入口 | `vendor/spirenet/`（gitignored） | `py/spire/train.py` 存在 |
| `vocab.json` | `runtime/vocab/spirenet-v2.2/vocab.json` | SHA-256 `a6a7f3fac51541e404aaca4e13ded146d4f642fa353ca2480e8d37cab1ab4c77` |
| `catalog.json` | `runtime/vocab/spirenet-v2.2/catalog.json` | SHA-256 `c97635b22832d751ebfddbe0856bd67aaaf82670565432e9020e1bd7430a5cf1` |
| `fair-localization-eng.json` | `runtime/vocab/spirenet-v2.2/fair-localization-eng.json` | SHA-256 `dae3f5c34f045ef580fe2ae7731383d3eae8831fa8363829cca35f47e63373b2` |

v2.2 观测与训练元数据：`Calc6r4`，`reset_flags=134216475`，ABI v2，`1207` 专精控制模块，`SpireAdvisor v1.7.2+`（推荐 v1.7.4）。

### 产物状态与可选输入

#### 1. 六个 `.pt` checkpoint（已就绪）

已放在 `runtime/models/spirenet-v2.2/`；也可用 `SPIRE_MODELS_DIR` 指向它们所在目录，单个文件用 `SPIRE_CHECKPOINT`。`doctor` 会报告 `spire:checkpoints ok (6 checkpoint(s))`。

- 如果游戏 PC 上已经用 SpireAdvisor 跑过 SpireNet v2.2，对应 `%LOCALAPPDATA%\SpireAdvisor\models\` 下的六个 `.pt`。
- 来源：<https://github.com/YuuLuo/spirenet/releases/tag/v2.2> 的 `STS2-v0.114.0-A10-six-roles-1207ctrl-20261203.zip`（520,072,036 bytes），解压后取六个 `.pt`。

文件名与 SHA-256：

```text
c79ee4cafc1fa5939378eabb4855670184c4fb885fea640bbd6e367475a60222  IRONCLAD-s49r4-h18-v97070-ema.pt
a9637cc156e593df3516bb838cb0419f587d638efc31b201f68efeeb9175c96c  SILENT-s59r4-h18-v244774-ema.pt
d8a02d6ed8370731739ac248924414367459fa8af1c27417aafcd4839eafd2b7  REGENT-s58r4-h15-v64618-ema.pt
db5b4ef330d0ef63f8ec53ec2eb7ad482ee8f5698b85a9b84c4bf5827fd02b6b  NECROBINDER-s50r4-h12-v107696-ema.pt
7ccd0b179b1835032d69410c169a5781e6501cc06481e1cb747172b28cf1225f  DEFECT-s48d12-h15-v104813-ema.pt
579f2cad5bc2076ba39a35d7050fe924ad33d67e2e74370f56037322ac9d52c0  FOOL-s44fr4-h15-v255133-ema.pt
```

#### 2. `fast_native_runtime.dll`（可选，不是 M0 必需）

公开 SpireNet 源码和 SpireAdvisor 发布包都不含这个二进制。公开仓库的训练/评测入口用的是 C# `SpireHost`；这个 DLL 只对应另一条私有加速路径。只有在手上有它时才需要匹配（v2.2：`Calc6r4`、`reset_flags=134216475`、ABI v2）。

- 若手上有生成 v2.2 权重的原始 Windows 训练/运行时目录，复制与 `v0.114.0-rc11b-calc6r4` 对应的 `fast_native_runtime.dll` 到 `runtime/bin/fast_native_runtime.dll`，或设置 `SPIRE_FAST_RUNTIME`。
- 原始目录常见位置是 `...\dist\v0.114.0-rc11b-calc6r4\windows\`；具体以原机器为准。
- 没有它就直接走下面的公开 C# `SpireHost`，不需要再找这个 DLL。

#### 3. STS2 v0.114.0 游戏文件（已就绪）

本机已从手机端 v0.114.0 payload 提取到 `artifacts/incoming/sts2-v0.114.0`，并用 `prepare_game_dir.py` 准备到 `vendor/spirenet/host/game/`。该目录包含 `SlayTheSpire2.pck`（2,156,859,618 bytes）、`release_info.json`、206 个 `data_sts2_windows_x86_64/` 文件和已校验的 `sts2.dll`。

如果手机上已经用 `Sts2MobileLauncher` 导入过 PC 版游戏，直接把它使用的 `SlayTheSpire2.zip`（或解压后的整个 PC 游戏目录）复制到本机 `work\spire-rsi\artifacts\incoming\` 即可；不需要单独找 `sts2.dll`，我们从整包里取。若在 Steam PC 上安装，也可以直接复制安装目录或在本机安装。

`vendor/spirenet/host/README.md` 的构建步骤会从游戏目录准备：

- `SlayTheSpire2.pck`
- `release_info.json`
- `data_sts2_<platform>\`
- `sts2.dll`（SHA-256 `ddceb87905b6096deb7be975922e24a53992453675df26df545b1c46b1826c5d`）以及它依赖的 16 个托管程序集

从 Steam 游戏安装目录复制，或在本机安装。然后用：

```powershell
cd work\spire-rsi\vendor\spirenet
python host\tools\prepare_game_dir.py "<install>"
powershell -ExecutionPolicy Bypass -File host\make-publicized.ps1
work\tools\dotnet\dotnet.exe build host\SpireHost\SpireHost.csproj -c Release -nodeReuse:false -p:UseSharedCompilation=false
host\out\bin\SpireHost\release\SpireHost.exe --export-vocab host\out\vocab-export --merge host\vocab\vocab.json
copy host\out\vocab-export\catalog.json host\vocab\
powershell -ExecutionPolicy Bypass -File host\make-dist.ps1 -Label mybuild
host\dist\<stamp>-mybuild\SpireHost.exe --verify-dist
```

公开 `SpireHost` 是默认研究路径，不需要 `fast_native_runtime`：接口是 `py/spire/host.py` 的 `RealHostSpec` / `HostConfig`，需要显式提供 host command、vocab 和 catalog 路径。速度和批处理能力要单独在 M0 测。

## 匹配 v2.2 的推理与 SpireHost

公开 SpireNet 源码的 `SpireHost.Obs` 早于 v2.2 权重，缺少 `Calc5`/`Calc6` 观测。本次采用 SpireAdvisor v1.7.4 发布包中与权重匹配的实现：

- 推理包：`vendor/spire-advisor-server/`，来自 SpireAdvisor v1.7.4 release 的 `server/`；包含 `infer.py`、`advisor_server.py`、`protocol.py`、`ux_guard.py` 以及更新后的 `spire/` 模块。
- 宿主驱动：`spire/host.py`、`spire/pipes.py`、`spire/sysutil.py` 从 SpireNet 补入；注意更新后的 `spire/proto.py` 中 `is_obs` / `is_terminal` / `is_error` 是 `@property`，不要按方法调用。
- 观测编码：从 SpireAdvisor v1.7.4 `mod/HostSrc/SpireHost.Obs/` 移植了 10 个文件，包括 `ObsEncoder.Calc5.cs`、`ObsEncoder.Calc6.cs`、`SchemaV1.cs` 等；备份在 `backup/spirenet-host-obs-pre-calc5/`。
- 宿主协议：`Protocol/ProtocolServer.cs` 的 `definedFlags` 增加了 `ResetFlag.Calc5Truth` / `Calc6Truth`（bit 25/26），因此接受 v2.2 的 `reset_flags=134216475`。
- 可复现的 dist：`vendor/spirenet/host/dist/20261226-145511-rsi-v22-calc6b/`，构建结果为 0 warning / 0 error。

运行基线（默认会自动发现上述路径）：

```powershell
cd work\spire-rsi
$env:PYTHONPATH = "src"
python -m spire_rsi.cli spirenet-eval --characters IRONCLAD --seeds 11 --ascension 10 --max-decisions 1000
```

完整六角色：

```powershell
python -m spire_rsi.cli spirenet-eval --seeds 11 --ascension 10
```

基线模块在 `src/spire_rsi/baselines/spirenet.py`；CLI 每次只加载一个角色的 checkpoint，将其复用于该角色的全部 seed。`spirenet-eval` 只用于 SpireNet 对照臂，不应把它的动作概率输入 LLM 主实验臂。

## M0 验证结果

2026-12-26 使用匹配 v2.2 的宿主和推理包，在 CPU 上以 seed 11、Ascension 10 运行六个角色，均完成整局：

| 角色 | checkpoint 版本 | 决策数 | 结果 |
|---|---:|---:|---|
| IRONCLAD | 97070 | 718 | WIN |
| SILENT | 244774 | 910 | WIN |
| REGENT | 64618 | 844 | WIN |
| NECROBINDER | 107696 | 813 | WIN |
| DEFECT | 104813 | 807 | WIN |
| FOOL | 255133 | 830 | WIN |

六局 `inference_errors=0`；单进程 CPU 单局约 1.5–3 分钟，六进程并行复核时每局约 232–271 秒（并行会争用 CPU）。这验证了“准备后的 v0.114.0 游戏 → Calc5/Calc6 SpireHost → v2.2 checkpoint → 合法动作 → 终局”的链路。六个角色的 CLI 复核结果在 `artifacts/baseline/`，合并结果在 `artifacts/baseline/seed11-asc10-all.json`（6/6 WIN，0 error，0 truncated，平均 820.3 决策）；早期单局烟测在 `artifacts/host-smoke/policy-*-seed-11.json`。

### LLM 公开帧控制链路（2026-12-26）

实现位于 `src/spire_rsi/llm/spire_obs.py`（公开表/合法动作文本化）与 `spire_episode.py`（冻结 LLM 选动作、host step、调用与 token 统计），CLI 为 `llm-eval`。模型只看到公开状态、手牌/敌人/意图/选项/奖励与合法动作索引，不读取 SpireNet 策略输出或隐藏抽牌信息。

10 决策烟测（IRONCLAD, seed 11, A10, `deepseek-v4.1-flash`, `xhigh`, `max_tokens=4096`）：共 11 次 LLM 请求（1 次超长输出被截断后重试）、0 fallback、0 推理错误；端到端 wall **87.046 秒**，其中 LLM 请求累计 **85.307 秒**，平均 **8.7 秒/决策**（含一次超长失败重试），总 token **15,859**。此前 `max_tokens=2048` 的 5 决策烟测因 `reasoning` 占满预算产生 2 次空回复、1 次 fallback，因此将本地网关配置提升为 `max_tokens=8192`。完整 Ironclad 单局（seed 11 / A10）正在后台运行，产物前缀 `artifacts/llm-eval/ironclad-seed11-full`；整局结束后应补充实际决策数、结果与单局成本。

对照：SpireNet v2.2 为 232–271 秒/局（六进程并行）或约 87 秒（单进程 718 决策）；LLM 单次决策约秒级，单局预计显著慢于专用 RL 策略。

## 环境变量

```powershell
$env:SPIRE_FAST_RUNTIME = "C:\path\to\fast_native_runtime.dll"
$env:SPIRE_VOCAB_DIR = "C:\path\to\vocab"
$env:SPIRE_ADVISOR_SERVER = "C:\path\to\spire-advisor\server"
$env:SPIRE_TRAIN_DIR = "C:\path\to\spirenet\py"
$env:SPIRE_MODELS_DIR = "C:\path\to\spirenet-v2.2-models"
$env:SPIRE_CHECKPOINT = "C:\path\to\spirenet-v2.2\IRONCLAD-s49r4-h18-v97070-ema.pt"
$env:SPIRE_HOST_DIST = "C:\path\to\spirenet\host\dist\<stamp>-rsi-v22-calc6b"
$env:SPIRE_GAME_DIR = "C:\path\to\spirenet\host\game"
$env:SPIRE_LLM_BASE_URL = "https://st8tp3ajl0df3n8b8l8qu.apigateway-cn-beijing.volceapi.com/v1"
$env:SPIRE_LLM_MODEL = "deepseek-v4.1-flash"
$env:SPIRE_LLM_REASONING_EFFORT = "xhigh"
```

这些路径均不应提交到 git。`configs/default.yaml` 保留了同样的字段，便于本地 YAML 覆盖。

## M0 进度与剩余项

已完成：

1. 六个 v2.2 `.pt` 已放入 `runtime/models/spirenet-v2.2/`；`doctor` 显示 `spire:checkpoints ok`。
2. 已准备 STS2 v0.114.0 游戏目录并构建 Calc5/Calc6 SpireHost，dist 通过 `--verify-dist`。
3. 已接入匹配 v1.7.4 推理包，完成 reset/step 帧解析。
4. 已用真实 SpireHost 对六个角色各跑完一局（seed 11, Ascension 10，全部 WIN）。
5. 已将基线评测封装为 `spirenet-eval` 并落盘结果。
6. 火山网关 LLM 已完成 `llm-smoke`（`deepseek-v4.1-flash`, `reasoning_effort=xhigh`）。
7. 已实现 `llm-eval`：公开帧 → 文本 → 冻结 LLM 选合法动作 → host step；10 决策烟测通过（11 次请求、0 fallback、87.046 秒、15,859 tokens），完整单局正在运行。

剩余：

8. 完成 LLM 整局结果、决策数与 token/时间成本统计；补批量 reset/step 环境吞吐与内存基准。
9. 在 `meta-train`/`meta-val`/`test` 划分好后，建立 C/D/E 组的 RSI 对比；主实验臂不得使用 SpireNet 动作概率。
10. 如需吞吐优化，再评估私有 `fast_native_runtime.dll` 或并行 host 进程；当前 C# SpireHost + CPU 已足够做小规模 M0/M1。

## 已知约束

- `fast_native_runtime` 与模型必须版本匹配：v2.2 / `rc11b-calc6r4`、Calc6r4、`reset_flags=134216475`。不要使用 Calc6r6 / `268434203` 的运行时或旧词表。
- 主研究臂只读取公开帧；`HDRAW`、隐藏抽牌顺序和 PPO 动作标签只出现在单独报告的 F 组。
- 本机没有 GPU；CPU PyTorch 已可跑通六个 v2.2 基线整局，单进程单局约 1.5–3 分钟（六进程并行约 4–5 分钟）。大规模评估与 LLM 本地推理仍需算力规划或继续使用远程 endpoint。
- 本机没有已安装的 Rust 工具链；如果后续拿到训练/运行时源码，再安装 `rustup` 和对应 target。
- 公开 SpireHost 只接受 STS2 v0.114.0；当前已准备 `vendor/spirenet/host/game/`，换版本会触发版本/哈希拒绝。
- 当前 SpireHost dist 是本地补丁版（Calc5/6 编码 + reset flags bit 25/26），不要用旧 dist 或未打补丁的 host 加载 v2.2 权重。
