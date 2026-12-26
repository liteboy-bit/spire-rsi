"""Environment and runtime readiness checks for M0."""

from __future__ import annotations

import ctypes
import importlib.util
import json
import os
import platform
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import REPO_ROOT, AppConfig

CORE_PACKAGES = ("numpy", "pydantic", "yaml", "httpx", "rich")


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # ok | missing | warning | error
    detail: str
    category: str = "core"  # core | optional | artifact

    @property
    def ok(self) -> bool:
        return self.status == "ok"


@dataclass(frozen=True)
class DoctorReport:
    checks: list[Check]
    ready_for_m0: bool

    def to_dict(self) -> dict:
        return {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "ready_for_m0": self.ready_for_m0,
            "checks": [asdict(check) for check in self.checks],
        }


def _package_check(name: str) -> Check:
    if importlib.util.find_spec(name) is None:
        return Check(f"python:{name}", "missing", f"package {name!r} is not importable")
    return Check(f"python:{name}", "ok", "importable")


def _runtime_check(cfg: AppConfig) -> Check:
    path = cfg.runtime.library
    if path is None:
        return Check(
            "runtime:fast_native_runtime",
            "missing",
            "optional private accelerator; default M0 path uses C# SpireHost",
            category="artifact",
        )
    if not path.is_file():
        return Check(
            "runtime:fast_native_runtime",
            "missing",
            f"file not found: {path}",
            category="artifact",
        )
    try:
        lib = ctypes.CDLL(str(path.resolve()))
        fn = lib.ft_abi_version_v2
        fn.argtypes = []
        fn.restype = ctypes.c_uint32
        abi = int(fn())
    except Exception as exc:  # pragma: no cover - depends on a real binary
        return Check(
            "runtime:fast_native_runtime",
            "error",
            f"loaded but ABI probe failed: {exc}",
            category="artifact",
        )
    expected = cfg.runtime.expected_abi_version
    if abi != expected:
        return Check(
            "runtime:fast_native_runtime",
            "error",
            f"ABI mismatch: got {abi}, expected {expected}",
            category="artifact",
        )
    return Check(
        "runtime:fast_native_runtime",
        "ok",
        f"ABI {abi}; {path}",
        category="artifact",
    )


def _path_check(name: str, path: Path | None, expected: str, category: str) -> Check:
    if path is None:
        return Check(name, "missing", f"not configured; set {expected}", category=category)
    if not path.exists():
        return Check(name, "missing", f"path not found: {path}", category=category)
    return Check(name, "ok", str(path), category=category)


def _server_check(cfg: AppConfig) -> Check:
    path = cfg.spire.advisor_server
    if path is None:
        sibling = REPO_ROOT.parent / "spire-advisor" / "server"
        if sibling.exists():
            path = sibling
    if path is None:
        return Check(
            "spire:advisor_server",
            "missing",
            "set SPIRE_ADVISOR_SERVER to spire-advisor/server for frame parsing",
            category="artifact",
        )
    if not path.exists():
        return Check(
            "spire:advisor_server",
            "missing",
            f"path not found: {path}",
            category="artifact",
        )
    proto = path / "spire" / "proto.py"
    if not proto.is_file():
        return Check(
            "spire:advisor_server",
            "error",
            f"spire/proto.py not found under {path}",
            category="artifact",
        )
    detail = str(path)
    if cfg.spire.advisor_server is None:
        detail += " (auto-detected sibling)"
    return Check("spire:advisor_server", "ok", detail, category="artifact")


def _models_check(cfg: AppConfig) -> Check:
    path = cfg.spire.models_dir
    if path is None:
        return Check(
            "spire:checkpoints",
            "missing",
            "set SPIRE_MODELS_DIR to the six v2.2 checkpoint files",
            category="artifact",
        )
    if not path.is_dir():
        return Check(
            "spire:checkpoints",
            "missing",
            f"models directory not found: {path}",
            category="artifact",
        )
    checkpoints = sorted(path.glob("*-ema.pt")) or sorted(path.glob("*.pt"))
    if not checkpoints:
        return Check(
            "spire:checkpoints",
            "missing",
            f"no .pt checkpoints under {path}",
            category="artifact",
        )
    return Check(
        "spire:checkpoints",
        "ok",
        f"{len(checkpoints)} checkpoint(s): {', '.join(item.name for item in checkpoints)}",
        category="artifact",
    )


def _host_check(cfg: AppConfig) -> Check:
    path = cfg.spire.host_dist
    if path is None:
        return Check(
            "spire:host_dist",
            "missing",
            "set SPIRE_HOST_DIST to a SpireHost dist directory",
            category="artifact",
        )
    exe = path / "SpireHost.exe"
    if not exe.is_file():
        return Check(
            "spire:host_dist",
            "missing",
            f"SpireHost.exe not found under {path}",
            category="artifact",
        )
    return Check("spire:host_dist", "ok", str(exe), category="artifact")


def _game_check(cfg: AppConfig) -> Check:
    path = cfg.spire.game_dir
    if path is None:
        return Check(
            "spire:game_dir",
            "missing",
            "set SPIRE_GAME_DIR to the prepared STS2 v0.114.0 directory",
            category="artifact",
        )
    dll = path / "sts2.dll"
    if not dll.is_file():
        return Check(
            "spire:game_dir",
            "missing",
            f"sts2.dll not found under {path}",
            category="artifact",
        )
    return Check("spire:game_dir", "ok", str(path), category="artifact")


def _llm_check(cfg: AppConfig) -> Check:
    if not cfg.llm.base_url or not cfg.llm.model:
        return Check(
            "llm:config",
            "missing",
            "set SPIRE_LLM_BASE_URL and SPIRE_LLM_MODEL (or local config)",
            category="artifact",
        )
    effort = f"; reasoning_effort={cfg.llm.reasoning_effort}" if cfg.llm.reasoning_effort else ""
    return Check(
        "llm:config",
        "ok",
        f"{cfg.llm.model} @ {cfg.llm.base_url}{effort}",
        category="artifact",
    )


def _llm_key_check(cfg: AppConfig) -> Check:
    if os.environ.get(cfg.llm.api_key_env):
        return Check(
            "llm:api_key",
            "ok",
            f"{cfg.llm.api_key_env} is set in this process (value not shown)",
            category="artifact",
        )
    return Check(
        "llm:api_key",
        "missing",
        f"{cfg.llm.api_key_env} is not set; use scripts/with_dsh_gateway.ps1",
        category="artifact",
    )


def _optional_tool(name: str) -> Check:
    path = shutil.which(name)
    if path is None:
        return Check(
            f"tool:{name}",
            "warning",
            "not found; optional for the Python adapter",
            category="optional",
        )
    return Check(f"tool:{name}", "ok", path, category="optional")


def _gpu_check() -> Check:
    if importlib.util.find_spec("torch") is None:
        return Check(
            "gpu:torch",
            "warning",
            "torch not installed; CPU-only is fine for M0 scaffolding",
            category="optional",
        )
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            return Check(
                "gpu:torch",
                "ok",
                f"torch {torch.__version__}; CUDA available",
                category="optional",
            )
        return Check(
            "gpu:torch",
            "warning",
            f"torch {torch.__version__}; CUDA unavailable",
            category="optional",
        )
    except Exception as exc:  # pragma: no cover
        return Check(
            "gpu:torch",
            "warning",
            f"torch probe failed: {exc}",
            category="optional",
        )


def run_doctor(cfg: AppConfig) -> DoctorReport:
    checks: list[Check] = []

    version = platform.python_version()
    major_minor = tuple(int(part) for part in version.split(".")[:2])
    if major_minor >= (3, 12):
        checks.append(Check("python:version", "ok", version))
    else:
        checks.append(Check("python:version", "error", f"need >=3.12, got {version}"))

    checks.extend(_package_check(name) for name in CORE_PACKAGES)
    checks.append(_optional_tool("git"))
    checks.append(_optional_tool("uv"))
    checks.append(_optional_tool("rustc"))
    checks.append(_optional_tool("cargo"))
    checks.append(_gpu_check())

    checks.append(_runtime_check(cfg))
    checks.append(
        _path_check("spire:vocab_dir", cfg.runtime.vocab_dir, "SPIRE_VOCAB_DIR", "artifact")
    )
    checks.append(_server_check(cfg))
    checks.append(
        _path_check("spire:train_dir", cfg.spire.train_dir, "SPIRE_TRAIN_DIR", "artifact")
    )
    checks.append(
        _path_check("spire:checkpoint", cfg.spire.checkpoint, "SPIRE_CHECKPOINT", "artifact")
    )
    checks.append(
        _path_check("spire:models_dir", cfg.spire.models_dir, "SPIRE_MODELS_DIR", "artifact")
    )
    checks.append(_models_check(cfg))
    checks.append(_host_check(cfg))
    checks.append(_game_check(cfg))
    checks.append(_llm_check(cfg))
    checks.append(_llm_key_check(cfg))

    core_ok = all(check.ok for check in checks if check.category == "core")
    return DoctorReport(checks=checks, ready_for_m0=core_ok)


def render_report(report: DoctorReport, *, as_json: bool = False) -> str:
    if as_json:
        return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)

    from rich.console import Console
    from rich.table import Table

    console = Console()
    table = Table(title="spire-rsi doctor")
    table.add_column("Check")
    table.add_column("Status")
    table.add_column("Detail")
    for check in report.checks:
        table.add_row(check.name, check.status, check.detail)
    console.print(table)
    console.print(f"ready_for_m0={report.ready_for_m0}")
    return ""
