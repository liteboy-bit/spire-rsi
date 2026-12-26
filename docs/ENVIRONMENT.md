# 环境准备记录

日期：2026-12-26。记录本机当前可用内容、待补内容和 M0 的启动顺序。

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
| SpireNet v2.2 checkpoint | 未找到；六个 `.pt` 待提供 |
| STS2 v0.114.0 游戏文件 | 未发现；公开 `SpireHost` 路径需要 |
| LLM | 火山网关 `deepseek-v4.1-flash`，已配置并烟测通过 |

## 结论

Python 层、LLM 协议层和 v2.2 词表已经可以运行；M0 的完整实验闭环仍等待两类外部输入：

1. 六个 SpireNet v2.2 `.pt` checkpoint；
2. STS2 v0.114.0 游戏文件（走公开 C# `SpireHost`）；`fast_native_runtime.dll` 只是可选的私有加速路径，公开仓库不含它，也不需要等它。

`spire.train` 训练/环境包装代码与 `vocab` / `catalog` 已经取得，不需要额外提供。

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

### 待提供

#### 1. 六个 `.pt` checkpoint

放到 `runtime/models/spirenet-v2.2/`，或设置 `SPIRE_MODELS_DIR` 指向它们所在目录；单个文件也可用 `SPIRE_CHECKPOINT`。

- 如果游戏 PC 上已经用 SpireAdvisor 跑过 SpireNet v2.2，直接复制 `%LOCALAPPDATA%\SpireAdvisor\models\` 下的六个 `.pt`。
- 否则从 <https://github.com/YuuLuo/spirenet/releases/tag/v2.2> 下载整包 `STS2-v0.114.0-A10-six-roles-1207ctrl-20261203.zip`（520,072,036 bytes），解压后取六个 `.pt`。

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

#### 3. STS2 v0.114.0 游戏文件（公开 `SpireHost` 路径需要）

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

## 环境变量

```powershell
$env:SPIRE_FAST_RUNTIME = "C:\path\to\fast_native_runtime.dll"
$env:SPIRE_VOCAB_DIR = "C:\path\to\vocab"
$env:SPIRE_ADVISOR_SERVER = "C:\path\to\spire-advisor\server"
$env:SPIRE_TRAIN_DIR = "C:\path\to\spirenet\py"
$env:SPIRE_MODELS_DIR = "C:\path\to\spirenet-v2.2-models"
$env:SPIRE_CHECKPOINT = "C:\path\to\spirenet-v2.2\IRONCLAD-s49r4-h18-v97070-ema.pt"
$env:SPIRE_LLM_BASE_URL = "https://st8tp3ajl0df3n8b8l8qu.apigateway-cn-beijing.volceapi.com/v1"
$env:SPIRE_LLM_MODEL = "deepseek-v4.1-flash"
$env:SPIRE_LLM_REASONING_EFFORT = "xhigh"
```

这些路径均不应提交到 git。`configs/default.yaml` 保留了同样的字段，便于本地 YAML 覆盖。

## M0 启动顺序

1. 放入六个 `.pt`，运行 `doctor --strict` 检查已配置路径；`fast_native_runtime.dll` 未配置不算 M0 阻塞。
2. 按 `vendor/spirenet/host/README.md` 用 STS2 v0.114.0 构建公开 `SpireHost`，并用 `--verify-dist`。
3. 若要额外使用私有 `fast_native_runtime.dll`，再确认 ABI 版本为 2、`reset_flags` 为 `134216475`。
4. 指向 `spire-advisor/server`（或 `vendor/spirenet/py`），验证 `spire.proto` 能解析 reset/step 帧。
5. 提供并加载一个 `ResetCmd`，用 `NativeBatchEnv.reset_many`（或 `HostProcess`）做 batch reset 烟测。
6. 配置 LLM endpoint（已完成），跑通“读公开帧 → 选合法动作 → step”单局。
7. 把单局日志落盘，建立 M0 的吞吐与耗时基线。
8. 在 `meta-train`/`meta-val`/`test` 划分好后，才进入 C/D/E 组的 RSI 对比。

## 已知约束

- `fast_native_runtime` 与模型必须版本匹配：v2.2 / `rc11b-calc6r4`、Calc6r4、`reset_flags=134216475`。不要使用 Calc6r6 / `268434203` 的运行时或旧词表。
- 主研究臂只读取公开帧；`HDRAW`、隐藏抽牌顺序和 PPO 动作标签只出现在单独报告的 F 组。
- 本机当前没有 GPU；CPU PyTorch 可以跑通小规模烟测，完整 SpireNet 评估与 LLM 本地推理需要另行准备算力或远程 endpoint。
- 本机没有已安装的 Rust 工具链；如果后续拿到训练/运行时源码，再安装 `rustup` 和对应 target。
- 本机没有 STS2 v0.114.0 游戏文件；公开 `SpireHost` 路径需要先从游戏 PC 复制或在本机安装游戏。
