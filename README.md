# spire-rsi

Research code for the study:

> **Frozen LLM + Harness-RSI vs. SpireNet PPO on Slay the Spire 2**

The repository tracks the research plan, environment setup, experiment protocol, and implementation milestones for comparing a frozen language model plus recursive self-improvement (RSI) against SpireNet v2.2 as a specialized RL upper bound.

- Canonical plan: [docs/LLM-RSI-Research-Plan.md](docs/LLM-RSI-Research-Plan.md)
- Environment notes: [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md)
- GitHub: <https://github.com/liteboy-bit/spire-rsi>

## Current status

- Paper/plan: v0.1, ready for iteration.
- Code: M0 scaffold.
- Environment: Python 3.12 / `uv` ready; native runtime and training stack are pending.
- Main experiment: not started yet.

## Quick start

```powershell
uv sync --extra dev
uv run spire-rsi doctor
uv run pytest -q
```

`doctor` reports core Python readiness and the optional Spire runtime/model/training paths. Add `--strict` when you want missing runtime inputs to produce a non-zero exit code.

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
| `SPIRE_TRAIN_DIR` | Path to the training code / environment wrapper |
| `SPIRE_CHECKPOINT` | Path to the SpireNet v2.2 checkpoint |
| `SPIRE_LLM_BASE_URL` | Optional OpenAI-compatible LLM endpoint |
| `SPIRE_LLM_MODEL` | Optional model name |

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
  harness/               harness artifact schema
tests/                   unit tests that run without the native runtime
```

## Non-goals for the first phase

- Running SpireNet as the LLM's action selector in the main arm.
- Fine-tuning LLM weights.
- Claiming cross-game generalization from STS2 alone.
- Committing binaries, model weights, or private credentials.
