"""Configuration loading for the spire-rsi research scaffold.

The defaults are intentionally small. Runtime/model paths are supplied through
environment variables or local YAML overrides so that large and version-specific
artifacts stay out of git.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def _path_from(value: Any) -> Path | None:
    if value in (None, ""):
        return None
    return Path(str(value)).expanduser()


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return _path_from(value) if value else None


def _existing(path: Path) -> Path | None:
    return path if path.exists() else None


def _newest_host_dist() -> Path | None:
    dist_root = REPO_ROOT / "vendor" / "spirenet" / "host" / "dist"
    dists = [exe.parent for exe in dist_root.glob("*/SpireHost.exe")]
    return max(dists, key=lambda path: path.name) if dists else None


@dataclass(frozen=True)
class RuntimeConfig:
    library: Path | None = None
    vocab_dir: Path | None = None
    threads: int = 4
    # SpireNet v2.2 weights were trained with Calc6r4 (134216475), not Calc6r6.
    reset_flags: int = 134216475
    max_decisions: int = 30000
    expected_abi_version: int = 2


@dataclass(frozen=True)
class SpireConfig:
    advisor_server: Path | None = None
    train_dir: Path | None = None
    checkpoint: Path | None = None
    models_dir: Path | None = None
    host_dist: Path | None = None
    game_dir: Path | None = None


@dataclass(frozen=True)
class LLMConfig:
    provider: str = "openai-compatible"
    base_url: str | None = None
    model: str | None = None
    api_key_env: str = "SPIRE_LLM_API_KEY"
    reasoning_effort: str | None = None
    temperature: float = 0.0
    max_tokens: int = 512
    timeout_seconds: int = 60


@dataclass(frozen=True)
class EvalConfig:
    characters: list[str] = field(default_factory=list)
    ascension: int = 10
    seeds: list[int] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RSIConfig:
    enabled: bool = True
    max_rounds: int = 5
    candidates_per_round: int = 4
    validation_seeds: list[int] = field(default_factory=list)
    test_seeds: list[int] = field(default_factory=list)
    gate: str = "paired_bootstrap"


@dataclass(frozen=True)
class AppConfig:
    project: dict[str, Any]
    runtime: RuntimeConfig
    spire: SpireConfig
    llm: LLMConfig
    eval: EvalConfig
    rsi: RSIConfig


def default_config_path() -> Path:
    return REPO_ROOT / "configs" / "default.yaml"


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load YAML defaults, then apply environment overrides."""

    config_path = Path(path) if path else default_config_path()
    raw: dict[str, Any] = {}
    if config_path.is_file():
        loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded

    runtime_raw = raw.get("runtime") or {}
    spire_raw = raw.get("spire") or {}
    llm_raw = raw.get("llm") or {}
    eval_raw = raw.get("eval") or {}
    rsi_raw = raw.get("rsi") or {}

    runtime = RuntimeConfig(
        library=_env_path("SPIRE_FAST_RUNTIME") or _path_from(runtime_raw.get("library")),
        vocab_dir=_env_path("SPIRE_VOCAB_DIR")
        or _path_from(runtime_raw.get("vocab_dir"))
        or _existing(REPO_ROOT / "runtime" / "vocab" / "spirenet-v2.2"),
        threads=int(runtime_raw.get("threads", 4)),
        reset_flags=int(runtime_raw.get("reset_flags", 134216475)),
        max_decisions=int(runtime_raw.get("max_decisions", 30000)),
        expected_abi_version=int(runtime_raw.get("expected_abi_version", 2)),
    )

    spire = SpireConfig(
        advisor_server=_env_path("SPIRE_ADVISOR_SERVER")
        or _path_from(spire_raw.get("advisor_server"))
        or _existing(REPO_ROOT / "vendor" / "spire-advisor-server"),
        train_dir=_env_path("SPIRE_TRAIN_DIR")
        or _path_from(spire_raw.get("train_dir"))
        or _existing(REPO_ROOT / "vendor" / "spirenet"),
        checkpoint=_env_path("SPIRE_CHECKPOINT") or _path_from(spire_raw.get("checkpoint")),
        models_dir=_env_path("SPIRE_MODELS_DIR")
        or _path_from(spire_raw.get("models_dir"))
        or _existing(REPO_ROOT / "runtime" / "models" / "spirenet-v2.2"),
        host_dist=_env_path("SPIRE_HOST_DIST")
        or _path_from(spire_raw.get("host_dist"))
        or _newest_host_dist(),
        game_dir=_env_path("SPIRE_GAME_DIR")
        or _path_from(spire_raw.get("game_dir"))
        or _existing(REPO_ROOT / "vendor" / "spirenet" / "host" / "game"),
    )

    llm = LLMConfig(
        provider=str(llm_raw.get("provider", "openai-compatible")),
        base_url=os.environ.get("SPIRE_LLM_BASE_URL") or llm_raw.get("base_url"),
        model=os.environ.get("SPIRE_LLM_MODEL") or llm_raw.get("model"),
        api_key_env=str(
            os.environ.get("SPIRE_LLM_API_KEY_ENV")
            or llm_raw.get("api_key_env", "SPIRE_LLM_API_KEY")
        ),
        reasoning_effort=os.environ.get("SPIRE_LLM_REASONING_EFFORT")
        or llm_raw.get("reasoning_effort"),
        temperature=float(llm_raw.get("temperature", 0.0)),
        max_tokens=int(llm_raw.get("max_tokens", 512)),
        timeout_seconds=int(llm_raw.get("timeout_seconds", 60)),
    )

    return AppConfig(
        project=raw.get("project") or {"name": "spire-rsi", "stage": "M0"},
        runtime=runtime,
        spire=spire,
        llm=llm,
        eval=EvalConfig(
            characters=list(eval_raw.get("characters") or []),
            ascension=int(eval_raw.get("ascension", 10)),
            seeds=[int(seed) for seed in (eval_raw.get("seeds") or [])],
            metrics=list(eval_raw.get("metrics") or []),
        ),
        rsi=RSIConfig(
            enabled=bool(rsi_raw.get("enabled", True)),
            max_rounds=int(rsi_raw.get("max_rounds", 5)),
            candidates_per_round=int(rsi_raw.get("candidates_per_round", 4)),
            validation_seeds=[int(seed) for seed in (rsi_raw.get("validation_seeds") or [])],
            test_seeds=[int(seed) for seed in (rsi_raw.get("test_seeds") or [])],
            gate=str(rsi_raw.get("gate", "paired_bootstrap")),
        ),
    )
