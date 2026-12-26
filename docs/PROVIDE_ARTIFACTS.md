# 如何提供 M0 产物

截至 2026-12-26，仓库里已经有：

- SpireNet v2.2 源码、`py/spire/train.py`、C# `SpireHost` 源码：`vendor/spirenet/`
- v2.2 `vocab.json` / `catalog.json` / `fair-localization-eng.json`：`runtime/vocab/spirenet-v2.2/`
- 火山网关 LLM 配置：`configs/dsh-volcano-gateway.yaml`

还缺两类外部输入。**`fast_native_runtime.dll` 不需要提供**：公开 SpireNet 的训练/评测走 C# `SpireHost`，不依赖它；只有想额外测私有加速路径时才需要。

## 1. 六个 checkpoint

文件名与 SHA-256 见 `docs/ENVIRONMENT.md`。放到：

```text
work/spire-rsi/runtime/models/spirenet-v2.2/
```

来源三选一：

1. 游戏 PC 上已经用 SpireAdvisor 跑过 v2.2：复制 `%LOCALAPPDATA%\SpireAdvisor\models\` 下六个 `.pt`。
2. 从 GitHub release 下载：<https://github.com/YuuLuo/spirenet/releases/tag/v2.2>。本机当前网络很慢，已有一个文件在后台续传。
3. 手机上有 SpireAdvisor 用的 `.pt`：连 USB 后复制出来。

## 2. STS2 v0.114.0 游戏文件

默认的公开 `SpireHost` 路径需要 PC 版游戏文件，核心是 `SlayTheSpire2.pck`、`release_info.json`、`sts2.dll` 及它依赖的托管程序集。

最方便的来源：手机上用 `Sts2MobileLauncher` 导入过的 PC 版游戏包（`SlayTheSpire2.zip`）。把这个 zip 或解压后的整个游戏目录放到：

```text
work/spire-rsi/artifacts/incoming/
```

也可以从 Steam PC 安装目录复制，或在本机安装。

### 用 USB 从手机取

1. 手机连到本机，打开“USB 调试”。
2. 本机运行：

   ```powershell
   adb devices -l
   ```

3. 有设备后，可以先用下面的命令找包名：

   ```powershell
   adb shell pm list packages | findstr /i "spire sts2 godot"
   ```

4. 如果启动器是 debug 构建，可直接查找导入的 payload；否则在手机文件管理器里找到原始 `SlayTheSpire2.zip` 并复制到电脑。

本机 `adb` 在 `work/tools/android-build/sdk/platform-tools/adb.exe`。2026-12-26 检查时设备列表为空。

## 3. 文件到位后

```powershell
python scripts/check_artifacts.py
```

通过后，`.pt` 保持在上面的模型目录；游戏 zip 解压到 `artifacts/incoming/` 下的某个目录，再按 `vendor/spirenet/host/README.md` 用 `host/tools/prepare_game_dir.py` 准备 `host/game` 并构建 `SpireHost`，最后跑 `--verify-dist`。这些大文件和游戏文件都不提交到 git。
