# v0.114.0 合作者帧包需求单（源端只读导出器已就绪）

**先交一帧，再扩到 10–20 局。** 首帧取铁甲、单人 Standard A10、能跳过的多选抓牌屏。导出器在 `engine.infer(..., peek=False)` 成功之后、`host.step(action)` **之前**配对同一帧与原版返回，原版继续选动作；不指定卡牌、不改护栏、不启动 LLM。先证明这一帧清洗前后能重推，再从相互独立的 EX 专用开发局取样（默认种子段 `4000..4019`，自动拒收 `meta-train`/`meta-val` 与封存 `test` 种子），兼顾抓牌、开局事件、营火、商店与选路。无匹配屏的局也记入分母；同局多个屏不计多局。

**环境与一键导出命令（在合作者 `v0.114.0` 机器上执行）。** 游戏 v0.114.0 / `a7b9a9c0`，Advisor 1.7.4，Host dist `20261226-145511-rsi-v22-calc6b`，driver `h5-4p`、ABI v2、Calc6r4、flags `134216475`；铁甲 `IRONCLAD-s49r4-h18-v97070-ema.pt`，CPU float32。对照 [版本清单](../VERSION-MANIFEST.md) 核验后，可直接运行现成只读导出脚本 `scripts/export_ex_frames.py`（实现位于 `src/spire_rsi/explain/host_exporter.py`，不改 `spirenet-eval` 或主实验任何行为）：

```powershell
$env:PYTHONPATH = 'src'
python scripts/verify_versions.py --json

# 第 1 步：单帧首包验收（仅抓第 1 个含 SKIP 的多选抓牌屏并落盘原始帧，先做对拍）
python scripts/export_ex_frames.py `
  --seeds 4000 `
  --first-card-reward-only `
  --include-frames `
  --experiment-id host_v0114_pilot1 `
  --output-dir artifacts/explain/host-v0114-pilot1 `
  --audit-out artifacts/explain/host-v0114-pilot1-audit.json

# 第 2 步：首包对拍通过后，导出 20 局独立铁甲开发包（每局最多采 8 屏非战斗决策）
python scripts/export_ex_frames.py `
  --seeds 4000..4019 `
  --max-per-episode 8 `
  --include-frames `
  --experiment-id host_v0114_dev20 `
  --output-dir artifacts/explain/host-v0114-dev20 `
  --audit-out artifacts/explain/host-v0114-dev20-audit.json
```

`--audit-out` 仅留在源端本地审核，不随帧包外传；导出的 `output-dir` 目录内不含种子、机器路径或原始日志，无帧模式自动过 `capture.read_bundle()` 校验。

| 最小交付件 | 内容 |
|---|---|
| `manifest.json` | `ex.manifest/1`、`source=host_v0114`、`transport=import`、游戏/Advisor/编码/角色/难度、实际表数、设备/精度/护栏、资源摘要；为每个成员列长度和 SHA-256。Host 文件核验回执另存，不塞入未声明字段。 |
| `public/<id>.json` | `ex.case/1`；不透明 id、同屏局势、缺失项及原因、全部候选与合法性，稳定键区分实例/升级/目标/槽位。不得带行号、标签排序、得分或路径。 |
| `restricted/<id>.json` | 同 id 的 `ex.teacher/1`；层级 policy/advisor，原序、允许/禁选及原因、强制/首选、未舍入同尺度 logits（不可得写 null，不从概率或显示差值反推）。带清洗公开摘要及 request/reply 的不透明事件关联、局部时钟，标明非预览/非 stale。原始 row→key、实际执行键和历史留在源端受限审计；没有实际显示证据不标 client。 |
| `restricted/<id>.frame` | **只交核准表/列的白名单重编码帧**；映射重排后重新校验目标、下标、聚合及合法动作，不能只净化渲染文本。单文件 ≤8 MiB、每包 ≤32 MiB，可拆包。 |

**验收/传输门槛。** 原始载荷仅在源端受控内存处理；私有前缀、RNG/种子、HDRAW、未来牌序、私人文本、凭据、机器路径不进入交接包。源端和接收端分别以锁定模型复核：公开语义、动作键/目标、护栏、全排序和逐项原始 logits 一致。护栏历史不能重建时只认可 policy；不一致的帧不得进入反事实实验。只有公开数据时标 `question_only`。现有 `python -m spire_rsi.cli explain capture --bundle <目录>` 可验无帧包；含帧包需要接收端自己的可信 `read_bundle(..., verify_frame=...)` 解码/重推适配器，默认拒绝，不能加载包内代码。只在双方确认最小交付范围和受限传输渠道后交接，不提交真实包到 Git。
