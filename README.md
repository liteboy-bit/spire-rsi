# spire-rsi

Research code for the study:

> **Frozen LLM + Harness-RSI vs. SpireNet PPO on Slay the Spire 2**

The repository tracks the research plan, environment setup, experiment protocol, and implementation milestones for comparing a frozen language model plus recursive self-improvement (RSI) against SpireNet v2.2 as a specialized RL upper bound.

- Canonical plan: [docs/LLM-RSI-Research-Plan.md](docs/LLM-RSI-Research-Plan.md)
- SpireAdvisor decision explanation study (planned, separate from the main LLM arms): [design](docs/SpireAdvisor-Explanation-Research-Plan.md), [EX tasks](docs/TASKS.md#ex) and [six parallel Dot work orders](docs/ex/README.md)
- Environment notes: [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md)
- Artifact handoff: [docs/PROVIDE_ARTIFACTS.md](docs/PROVIDE_ARTIFACTS.md)
- Task checklist: [docs/TASKS.md](docs/TASKS.md)
- Implementation and progress log: [docs/PROGRESS.md](docs/PROGRESS.md)
- Adaptation decisions and change ledger: [docs/ADAPTATION-LOG.md](docs/ADAPTATION-LOG.md)
- GitHub: <https://github.com/liteboy-bit/spire-rsi>

## Current status

- Paper/plan: v0.3. M0's real baseline loop works; the frozen-LLM public-frame loop (`llm-eval`) is implemented and smoke-tested for 10 decisions. The full LLM episode, batch wrapper, and throughput accounting remain.
- Environment: Python 3.12; DSH Volcano gateway `deepseek-v4.1-flash` (`xhigh`) smoke-tested; STS2 v0.114.0 game files prepared; Calc5/Calc6 SpireHost built; six SpireNet v2.2 checkpoints verified.
- Baseline: all six characters completed a Standard solo Ascension 10 game at seed 11 and won (`spirenet-eval`, CPU, zero inference errors). This is a local smoke baseline, not the official 6,000-game score.
- Main experiment: not started yet. `fast_native_runtime.dll` remains optional.

## Quick start

```powershell
uv sync --extra dev
uv run spire-rsi doctor
uv run pytest -q
```

`doctor` reports core Python readiness and the optional Spire runtime/model/training paths. Add `--strict` when you want missing runtime inputs to produce a non-zero exit code.

LLM smoke test through the DSH Volcano gateway (the wrapper maps the DSH credential into `SPIRE_LLM_API_KEY` for this process only):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\with_dsh_gateway.ps1 `
  python -m spire_rsi.cli llm-smoke --config .\configs\dsh-volcano-gateway.yaml
```

Frozen-LLM episode through the public SpireHost frame (10-decision smoke took ~87 s wall with `xhigh`, including one truncated-reply retry):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\with_dsh_gateway.ps1 `
  python -m spire_rsi.cli llm-eval --config .\configs\dsh-volcano-gateway.yaml `
  --character IRONCLAD --seed 11 --max-decisions 10
```

Artifact check (vocab hashes, six `.pt` hashes, runtime DLL presence):

```powershell
python .\scripts\check_artifacts.py
```

SpireNet v2.2 baseline through the real SpireHost (single-process CPU episode takes roughly 1.5–3 minutes; six parallel processes take about 4–5 minutes each):

```powershell
$env:PYTHONPATH = "src"
python -m spire_rsi.cli spirenet-eval --characters IRONCLAD --seeds 11 --ascension 10 --max-decisions 1000
```

Omit `--characters` to run all six roles. Paths are auto-detected from `runtime/` and `vendor/` when config values are null; details are in [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md).

## EX decision explanation (isolated research)

The offline T4 audit is available independently of Host, model weights and API keys:

```powershell
$env:PYTHONPATH = "src"
python -m spire_rsi.explain audit
python -m spire_rsi.cli explain audit --json
python -m spire_rsi.cli explain smoke --output-dir artifacts/explain/example-offline
```

T4 is a manually constructed development fixture, not an observed model result.
The EX package does not change the main decision arms. Use `python -m spire_rsi.cli explain --help` for local preflight, import audit, blind prediction/sealing/scoring, evidence and branch summary. See [EX tracking](docs/ex/README.md).

## Expected local layout

```text
work/
  spire-rsi/                 # this repository
  spire-advisor/             # existing SpireAdvisor checkout
    server/                  # Python model + protocol code
```

The research code can use the existing `spire` Python package from `spire-advisor/server`, but keeps its own experiment loop and harness.

## Runtime inputs

The fast headless experiments need version-matched Spire artifacts. Put large binaries and model assets outside git and point the environment at them:

| Variable | Purpose |
|---|---|
| `SPIRE_FAST_RUNTIME` | Path to `fast_native_runtime.dll` / `.so` |
| `SPIRE_VOCAB_DIR` | Path to matching `vocab` directory |
| `SPIRE_ADVISOR_SERVER` | Path to `spire-advisor/server` |
| `SPIRE_TRAIN_DIR` | Path to the training code / environment wrapper (`vendor/spirenet/py`) |
| `SPIRE_CHECKPOINT` | Path to one SpireNet v2.2 checkpoint |
| `SPIRE_MODELS_DIR` | Directory with the six SpireNet v2.2 role checkpoints |
| `SPIRE_HOST_DIST` | Path to a version-matched `SpireHost` dist directory |
| `SPIRE_GAME_DIR` | Path to the prepared STS2 v0.114.0 game directory |
| `SPIRE_LLM_BASE_URL` | OpenAI-compatible LLM endpoint |
| `SPIRE_LLM_MODEL` | Model id |
| `SPIRE_LLM_REASONING_EFFORT` | Reasoning effort, e.g. `xhigh` |

The native runtime is not committed to this repository. Version, `vocab`, and `reset_flags` must match the target model and simulator.

## Repository layout

```text
configs/                 experiment defaults
docs/                    plan and environment notes
src/spire_rsi/           Python package
  cli.py                 command-line entry point
  config.py              environment/config loading
  doctor.py              readiness checks
  interfaces.py          env/harness/eval protocols
  envs/                  adapters (native + mock)
  baselines/             SpireNet v2.2 baseline evaluator
  harness/               harness artifact schema
tests/                   unit tests that run without the native runtime
```

## Non-goals for the first phase

- Running SpireNet as the LLM's action selector in the main arm.
- Fine-tuning LLM weights.
- Claiming cross-game generalization from STS2 alone.
- Committing binaries, model weights, or private credentials.
