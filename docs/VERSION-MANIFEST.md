# 版本与产物核验清单（M0-07）

更新：2026-12-26 +08:00。范围：本机 `work/spire-rsi` 中实际用于 SpireNet v2.2 / Calc6r4 基线的游戏、SpireHost、推理包、词表、catalog 与六个角色 checkpoint。哈希均为本地文件的 SHA-256；重建这些文件会改变哈希，届时必须同步更新本清单和核验脚本。

## 固定版本

| 项目 | 固定值 |
|---|---|
| 游戏 | Slay the Spire 2 `v0.114.0`，commit `a7b9a9c0` |
| `sts2.dll` | `ddceb87905b6096deb7be975922e24a53992453675df26df545b1c46b1826c5d` |
| SpireHost 补丁版 | `20261226-145511-rsi-v22-calc6b`（label `rsi-v22-calc6b`，stamp `20261226-145511`） |
| SpireHost driver API | `h5-4p`；观察/协议 ABI v2 |
| SpireNet | v2.2；观测编码 `Calc6r4`；`reset_flags=134216475`（`0x7FFFB1B`） |
| 主评估难度 | Standard solo，Ascension 10 |
| 词表 | `vocab_version=4`；`vocab_hash=0x82D83FD5`；`catalog_hash=0x94BE17D6` |
| SpireAdvisor 推理包 | v1.7.4 对应的本地 `vendor/spire-advisor-server/` |
| 缺失的可选加速器 | `fast_native_runtime.dll` 未安装；默认走 C# `SpireHost.exe --serve` |

## 固定文件哈希

### SpireHost 补丁版

根目录：`vendor/spirenet/host/dist/20261226-145511-rsi-v22-calc6b/`

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `SpireHost.exe` | 145408 | `7abfd05ab9ea4190c84b16e8cdac7ea975c423fb8c9e579dfe0b4466ad450be3` |
| `SpireHost.dll` | 78336 | `56775f8829daee8e77242d8d6acd7591a601ea22abe958ea56e15f750a1aa848` |
| `SpireHost.Core.dll` | 144384 | `8aedd4b0efbd25a57a89afb3344b31c2057dd96363f80051cc62417182f4d986` |
| `SpireHost.Obs.dll` | 1272320 | `03d82380f76ab8601168e682b265deba2b58ac00cf168ccc782a5c2c70ff9218` |
| `SpireHost.Driver.dll` | 531968 | `1ffc16fe2b0beb679ffcaabbaf9a125b4b1b9636b6178d0ad4a591f574eed7e3` |
| `SpireHost.Driver.Combat.dll` | 305664 | `c60077b907dcce5e429b77d28d8e38f8602ed0c18bd8f477698269b5406b15d8` |
| `SpireHost.Driver.Events.dll` | 142336 | `5dab1196e803005eccc8228308278d03edcfd34dff5a1aeda0c29e375b0f1c17` |
| `SpireHost.Driver.Rooms.dll` | 186880 | `ae216da96271c155c40d5fc52283b67f79b6ae74c43942137fcb01a94ef58615` |
| `dist.json` | 36189 | `4015bc84893749f4c3ee8bf40f3fbf6f22760c6e55778a0c209b2f65f1bdfdda` |
| `vocab/vocab.json` | 104535 | `a6a7f3fac51541e404aaca4e13ded146d4f642fa353ca2480e8d37cab1ab4c77` |
| `vocab/catalog.json` | 1584704 | `c97635b22832d751ebfddbe0856bd67aaaf82670565432e9020e1bd7430a5cf1` |

### 游戏与推理包

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `vendor/spirenet/host/game/sts2.dll` | 10700288 | `ddceb87905b6096deb7be975922e24a53992453675df26df545b1c46b1826c5d` |
| `vendor/spirenet/host/game/release_info.json` | 151 | `3a41b8d7982cd800a93b7363e5b3c11043d8acb0a0979ae717547675d17dfce1` |
| `vendor/spire-advisor-server/infer.py` | 84292 | `9d5e704e3d4cf00442c1ddb72effba4da79da20129a931298fe5e894a9dc95af` |

### 词表与 catalog

根目录：`runtime/vocab/spirenet-v2.2/`

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `vocab.json` | 104535 | `a6a7f3fac51541e404aaca4e13ded146d4f642fa353ca2480e8d37cab1ab4c77` |
| `catalog.json` | 1584704 | `c97635b22832d751ebfddbe0856bd67aaaf82670565432e9020e1bd7430a5cf1` |
| `fair-localization-eng.json` | 651467 | `dae3f5c34f045ef580fe2ae7731383d3eae8831fa8363829cca35f47e63373b2` |

### 六个 SpireNet v2.2 checkpoint

根目录：`runtime/models/spirenet-v2.2/`

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `IRONCLAD-s49r4-h18-v97070-ema.pt` | 81839619 | `c79ee4cafc1fa5939378eabb4855670184c4fb885fea640bbd6e367475a60222` |
| `SILENT-s59r4-h18-v244774-ema.pt` | 81661535 | `a9637cc156e593df3516bb838cb0419f587d638efc31b201f68efeeb9175c96c` |
| `REGENT-s58r4-h15-v64618-ema.pt` | 81504409 | `d8a02d6ed8370731739ac248924414367459fa8af1c27417aafcd4839eafd2b7` |
| `NECROBINDER-s50r4-h12-v107696-ema.pt` | 81693321 | `db5b4ef330d0ef63f8ec53ec2eb7ad482ee8f5698b85a9b84c4bf5827fd02b6b` |
| `DEFECT-s48d12-h15-v104813-ema.pt` | 111560593 | `7ccd0b179b1835032d69410c169a5781e6501cc06481e1cb747172b28cf1225f` |
| `FOOL-s44fr4-h15-v255133-ema.pt` | 81809003 | `579f2cad5bc2076ba39a35d7050fe924ad33d67e2e74370f56037322ac9d52c0` |

## 复现与核验命令

在工作区根目录执行：

```powershell
cd work\spire-rsi
$env:PYTHONPATH = "src"
python scripts\verify_versions.py
python scripts\verify_versions.py --json
python scripts\check_artifacts.py
```

`verify_versions.py` 只读本地产物，逐项校验上表文件的存在性、字节数、SHA-256，并在 JSON 中输出 Python/.NET 版本、游戏 commit、Host label/stamp/driver API、词表版本及固定 flags。全部通过时退出码为 0；任何固定文件缺失或不一致时退出码为 1。

复现边界：

- 只使用上面的固定 dist；不要使用 `host/out` 或旧 dist。
- 主评估固定 Standard solo / Ascension 10；A0 只保留为诊断样本。
- 主实验臂只传公开表与合法动作，不读取 SpireNet 动作概率或隐藏信息；`HDRAW`、隐藏抽牌顺序和 PPO 标签只进入单独报告的 F 组。
- 本清单记录的是本机当前文件指纹，不替代来源记录；更换模型、游戏版本或 Host 补丁后需重新核验并更新清单。
