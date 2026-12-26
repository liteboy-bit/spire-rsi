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
| `fast_native_runtime` | 本机工作区内未发现 |
| SpireNet 训练代码 | 待提供路径 |
| SpireNet checkpoint | 待提供路径 |
| LLM endpoint / model | 待配置 |

## 结论

Python 层已经可以开发和运行单元测试；M0 的实验闭环仍等待三组外部输入：

1. 匹配版本的 `fast_native_runtime` 与 `vocab/`
2. `spire.train` 训练/环境包装代码与 SpireNet v2.2 checkpoint
3. 一个可调用的 LLM endpoint、本地推理服务或模型权重

Rust 工具链只影响重新编译或修改原生运行时；跑预编译 runtime 和 Python adapter 时不需要它。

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

## 环境变量

```powershell
$env:SPIRE_FAST_RUNTIME = "D:\path\to\fast_native_runtime.dll"
$env:SPIRE_VOCAB_DIR = "D:\path\to\vocab"
$env:SPIRE_ADVISOR_SERVER = "C:\path\to\spire-advisor\server"
$env:SPIRE_TRAIN_DIR = "D:\path\to\spire-train"
$env:SPIRE_CHECKPOINT = "D:\path\to\spirenet-v2.2.pt"
$env:SPIRE_LLM_BASE_URL = "http://127.0.0.1:11434/v1"
$env:SPIRE_LLM_MODEL = "model-name"
```

这些路径均不应提交到 git。`configs/default.yaml` 保留了同样的字段，便于本地 YAML 覆盖。

## M0 启动顺序

1. 放入匹配的 `fast_native_runtime` 与 `vocab/`，运行 `doctor --strict`。
2. 确认 ABI 版本为 2，`reset_flags` 为 `268434203`。
3. 指向 `spire-advisor/server`，验证 `spire.proto` 能解析 reset/step 帧。
4. 提供并加载一个 `ResetCmd`，用 `NativeBatchEnv.reset_many` 做 batch reset 烟测。
5. 配置 LLM endpoint，跑通“读公开帧 → 选合法动作 → step”单局。
6. 把单局日志落盘，建立 M0 的吞吐与耗时基线。
7. 在 `meta-train`/`meta-val`/`test` 划分好后，才进入 C/D/E 组的 RSI 对比。

## 已知约束

- `fast_native_runtime` 与模型必须版本匹配：`rc12b-calc6r6-ccperf`、Calc6r6、34 tables、`reset_flags=268434203`。
- 主研究臂只读取公开帧；`HDRAW`、隐藏抽牌顺序和 PPO 动作标签只出现在单独报告的 F 组。
- 本机当前没有 GPU；CPU PyTorch 可以跑通小规模烟测，完整 SpireNet 评估与 LLM 本地推理需要另行准备算力或远程 endpoint。
- 本机没有已安装的 Rust 工具链；如果后续拿到训练/运行时源码，再安装 `rustup` 和对应 target。
