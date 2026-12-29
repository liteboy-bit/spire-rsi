"""Run the v2.2 SpireNet policy through the public SpireHost subprocess.

The public SpireNet release contains the C# host and the training entrypoint,
but its source predates the Calc5/Calc6 observations used by the released
weights.  SpireAdvisor v1.7.4 ships the matching inference package.  This module
loads that package, loads a v2.2 checkpoint on CPU, and drives one prepared
SpireHost episode at a time.  It is the baseline arm for the LLM + RSI study,
not a source of action labels for the LLM arms.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import REPO_ROOT, AppConfig
from ..floor_progress import FloorProgress

DEFAULT_CHARACTERS = ("IRONCLAD", "SILENT", "DEFECT", "REGENT", "NECROBINDER", "FOOL")
RESULT_NAMES = {0: "IN_PROGRESS", 1: "WIN", 2: "LOSS", 3: "ABORTED"}
G_TERMINAL_REASON = 49
G_POLICY_DECISIONS = 51


@dataclass(frozen=True)
class SpireNetRuntimePaths:
    server_dir: Path
    vocab_dir: Path
    models_dir: Path
    host_dist: Path
    game_dir: Path

    def to_dict(self) -> dict[str, str]:
        return {
            "server_dir": str(self.server_dir),
            "vocab_dir": str(self.vocab_dir),
            "models_dir": str(self.models_dir),
            "host_dist": str(self.host_dist),
            "game_dir": str(self.game_dir),
        }


def resolve_runtime_paths(
    cfg: AppConfig,
    *,
    server_dir: str | Path | None = None,
    vocab_dir: str | Path | None = None,
    models_dir: str | Path | None = None,
    host_dist: str | Path | None = None,
    game_dir: str | Path | None = None,
) -> SpireNetRuntimePaths:
    """Resolve explicit args, then config/env values, then raise clearly."""

    def pick(explicit: str | Path | None, configured: Path | None, label: str) -> Path:
        value = Path(explicit).expanduser() if explicit is not None else configured
        if value is None:
            raise FileNotFoundError(
                f"{label} is not configured; pass it explicitly "
                "or set the matching environment variable"
            )
        return value.resolve()

    paths = SpireNetRuntimePaths(
        server_dir=pick(server_dir, cfg.spire.advisor_server, "SpireAdvisor server directory"),
        vocab_dir=pick(vocab_dir, cfg.runtime.vocab_dir, "SpireNet vocab directory"),
        models_dir=pick(models_dir, cfg.spire.models_dir, "SpireNet models directory"),
        host_dist=pick(host_dist, cfg.spire.host_dist, "SpireHost dist directory"),
        game_dir=pick(game_dir, cfg.spire.game_dir, "STS2 prepared game directory"),
    )
    checks = (
        (paths.server_dir / "infer.py", "SpireAdvisor infer.py"),
        (paths.vocab_dir / "removal-ratings.json", "v2.2 removal-ratings.json"),
        (paths.host_dist / "SpireHost.exe", "SpireHost.exe"),
        (paths.host_dist / "vocab" / "vocab.json", "SpireHost vocab.json"),
        (paths.host_dist / "vocab" / "catalog.json", "SpireHost catalog.json"),
        (paths.game_dir / "sts2.dll", "prepared game sts2.dll"),
    )
    for path, label in checks:
        if not path.is_file():
            raise FileNotFoundError(f"missing {label}: {path}")
    if not paths.models_dir.is_dir():
        raise FileNotFoundError(f"models directory not found: {paths.models_dir}")
    return paths


def resolve_checkpoint(
    models_dir: Path,
    character: str,
    checkpoint: Path | None = None,
) -> Path:
    """Resolve a release checkpoint by character, never silently mixing roles."""

    if checkpoint is not None:
        path = checkpoint.expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"checkpoint not found: {path}")
        return path
    upper = character.upper()
    matches = sorted(models_dir.glob(f"{upper}-*-ema.pt"))
    if not matches:
        matches = sorted(models_dir.glob(f"{upper}-*.pt"))
    if not matches:
        raise FileNotFoundError(f"no checkpoint for {upper} under {models_dir}")
    return matches[0]


def _host_env(game_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["SPIREHOST_GAME_DIR"] = str(game_dir)
    dotnet_root = os.environ.get("DOTNET_ROOT")
    if not dotnet_root:
        local = REPO_ROOT.parent / "tools" / "dotnet"
        if local.is_dir():
            dotnet_root = str(local)
    if dotnet_root:
        env["DOTNET_ROOT"] = dotnet_root
        env["PATH"] = dotnet_root + os.pathsep + env.get("PATH", "")
    return env


class SpireNetBaseline:
    """Loaded v2.2 checkpoint plus the matching v1.7.4 inference engine."""

    def __init__(
        self,
        paths: SpireNetRuntimePaths,
        character: str,
        *,
        checkpoint: Path | None = None,
        device: str = "cpu",
        ux_guard: bool = False,
        log_dir: str | Path | None = None,
    ) -> None:
        self.paths = paths
        self.character = character.upper()
        self.checkpoint = resolve_checkpoint(paths.models_dir, self.character, checkpoint)
        self.ux_guard = ux_guard
        self.log_dir = (
            Path(log_dir) if log_dir is not None else REPO_ROOT / "artifacts" / "baseline"
        )
        self.log_dir.mkdir(parents=True, exist_ok=True)

        if str(paths.server_dir) not in sys.path:
            sys.path.insert(0, str(paths.server_dir))
        # Preserve the original runtime initialization order for the vendor imports.
        # isort: off
        import torch  # type: ignore

        import infer  # type: ignore
        from spire.host import HostConfig, HostProcess  # type: ignore
        from spire.vocab import Catalog, Vocab  # type: ignore
        # isort: on

        self._infer = infer
        self._host_config_cls = HostConfig
        self._host_process_cls = HostProcess

        self.vocab = Vocab.load(paths.host_dist / "vocab" / "vocab.json")
        self.catalog = Catalog.load(paths.host_dist / "vocab" / "catalog.json", self.vocab)
        self.model = infer.load_model(
            self.checkpoint,
            device=torch.device(device),
            weights="ema",
            vocab_dir=paths.vocab_dir,
        )
        self.character_id = self.vocab.id("character", self.character)

    def create_engine(self) -> Any:
        """Create a stateful inference engine bound to the already loaded model."""

        return self._infer.AdvisorEngine.from_loaded_model(
            self.model,
            ux_guard=self.ux_guard,
        )

    def run_episode(
        self,
        *,
        seed: int,
        ascension: int,
        max_decisions: int = 30_000,
    ) -> dict[str, Any]:
        """Run one host episode and return a JSON-serializable record."""

        log_path = (
            self.log_dir
            / f"SpireHost-{self.character.lower()}-{seed}-{os.getpid()}.stderr.log"
        )
        try:
            log_path.unlink()
        except FileNotFoundError:
            pass

        host_config = self._host_config_cls(
            command=(str(self.paths.host_dist / "SpireHost.exe"), "--serve"),
            cwd=str(REPO_ROOT / "vendor" / "spirenet"),
            env=_host_env(self.paths.game_dir),
            start_timeout=180.0,
            reset_timeout=180.0,
            step_timeout=30.0,
            verify_hashes=True,
            expected_hashes=(self.vocab.hash, self.catalog.hash),
            name=f"spirenet-{self.character.lower()}-{seed}",
            transport="stdio",
            log_path=str(log_path),
        )

        started = time.perf_counter()
        floor_progress = FloorProgress()
        summary: dict[str, Any] = {
            "ok": False,
            "character": self.character,
            "character_id": self.character_id,
            "seed": seed,
            "ascension": ascension,
            "max_decisions": max_decisions,
            "checkpoint": str(self.checkpoint),
            "host_dist": str(self.paths.host_dist),
            "game_dir": str(self.paths.game_dir),
            "model_version": int(self.model.version),
            "reset_flags": int(self.model.reset_flags),
            "expected_n_tables": int(self.model.expected_n_tables),
            "decisions": 0,
            "first_action": None,
            "terminal": False,
            "completed": False,
            "truncated": False,
            "result": None,
            "result_name": None,
            "terminal_reason": None,
            "policy_decisions": None,
            "wall_seconds": 0.0,
            "inference_errors": 0,
            "error": None,
            "log": str(log_path),
            **floor_progress.as_summary_fields(),
        }

        decisions = 0
        req_id = 0
        prev_action = -1
        first_action: int | None = None
        frame: Any = None
        try:
            engine = self._infer.AdvisorEngine.from_loaded_model(
                self.model,
                ux_guard=self.ux_guard,
            )
            from spire.schema import G  # type: ignore

            with self._host_process_cls(host_config) as host:
                frame = host.reset(
                    seed,
                    [self.character_id],
                    ascension=ascension,
                    flags=int(self.model.reset_flags),
                )
                floor_progress.observe(int(frame.gvals[G.TOTAL_FLOOR]))
                while not frame.is_terminal and decisions < max_decisions:
                    req_id += 1
                    response = engine.infer(
                        req_id=req_id,
                        game=f"spirenet-eval-{self.character}-{seed}",
                        frame_bytes=bytes(frame.payload),
                        prev_action=prev_action,
                        peek=False,
                    )
                    if not response.get("ok"):
                        raise RuntimeError(f"inference failed: {response}")
                    candidates = [
                        action
                        for action in response.get("actions", [])
                        if not action.get("banned") and float(action.get("prob", 0.0)) > 0.0
                    ]
                    if not candidates:
                        raise RuntimeError(
                            f"no selectable action: {response.get('actions', [])[:3]}"
                        )
                    action = int(max(candidates, key=lambda item: item["prob"])["row"])
                    if first_action is None:
                        first_action = action
                    frame = host.step(action)
                    floor_progress.observe(int(frame.gvals[G.TOTAL_FLOOR]))
                    prev_action = action
                    decisions += 1

            summary["decisions"] = decisions
            summary["first_action"] = first_action
            summary["terminal"] = bool(frame is not None and frame.is_terminal)
            summary["completed"] = summary["terminal"]
            summary["truncated"] = not summary["terminal"]
            if frame is not None and frame.is_terminal:
                result = int(frame.result)
                summary["result"] = result
                summary["result_name"] = RESULT_NAMES.get(result, str(result))
                summary["terminal_reason"] = int(frame.gvals[G_TERMINAL_REASON])
                summary["policy_decisions"] = int(frame.gvals[G_POLICY_DECISIONS])
            else:
                summary["result_name"] = "INCOMPLETE"
            summary["ok"] = bool(summary["terminal"])
        except Exception as exc:  # noqa: BLE001
            summary["inference_errors"] += 1
            summary["error"] = f"{type(exc).__name__}: {exc}"
            summary["decisions"] = decisions
            summary["first_action"] = first_action
            if log_path.is_file():
                summary["log_tail"] = log_path.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()[-20:]

        summary.update(floor_progress.as_summary_fields())
        summary["wall_seconds"] = round(time.perf_counter() - started, 3)
        return summary


def _aggregate(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    completed = [episode for episode in episodes if episode.get("completed")]
    wins = sum(1 for episode in episodes if episode.get("result") == 1)
    losses = sum(1 for episode in completed if episode.get("result") == 2)
    errors = sum(1 for episode in episodes if episode.get("error"))
    truncated = sum(1 for episode in episodes if episode.get("truncated"))
    floor_rows = [
        int(episode["furthest_floor"])
        for episode in episodes
        if not episode.get("error") and episode.get("furthest_floor") is not None
    ]
    return {
        "episodes": len(episodes),
        "completed": len(completed),
        "errors": errors,
        "truncated": truncated,
        "wins": wins,
        "losses": losses,
        "win_rate": wins / len(episodes) if episodes else 0.0,
        "completed_win_rate": wins / len(completed) if completed else 0.0,
        "average_decisions": (
            sum(int(episode["decisions"]) for episode in completed) / len(completed)
            if completed
            else 0.0
        ),
        "mean_furthest_floor": (
            sum(floor_rows) / len(floor_rows) if floor_rows else 0.0
        ),
        "max_furthest_floor": max(floor_rows) if floor_rows else 0,
    }


def evaluate_characters(
    paths: SpireNetRuntimePaths,
    characters: tuple[str, ...] | list[str],
    seeds: list[int],
    *,
    ascension: int,
    max_decisions: int = 30_000,
    device: str = "cpu",
    ux_guard: bool = False,
    checkpoint: Path | None = None,
    log_dir: str | Path | None = None,
    progress: Any = None,
) -> dict[str, Any]:
    """Evaluate checkpoints over the supplied characters and seeds.

    This is a serial baseline evaluator: one checkpoint is loaded once per
    character and reused for all requested seeds.  A parallel runner belongs in
    a later performance pass; keeping this path deterministic makes M0 results
    easy to audit.
    """

    if checkpoint is not None and len(characters) != 1:
        raise ValueError("an explicit --checkpoint can only be used with one character")

    episodes: list[dict[str, Any]] = []
    by_character: dict[str, dict[str, Any]] = {}
    for character in characters:
        if progress:
            progress(f"loading {character.upper()} checkpoint")
        baseline = SpireNetBaseline(
            paths,
            character,
            checkpoint=checkpoint,
            device=device,
            ux_guard=ux_guard,
            log_dir=log_dir,
        )
        character_episodes: list[dict[str, Any]] = []
        for seed in seeds:
            if progress:
                progress(f"{baseline.character} seed={seed} ascension={ascension} start")
            episode = baseline.run_episode(
                seed=seed,
                ascension=ascension,
                max_decisions=max_decisions,
            )
            episodes.append(episode)
            character_episodes.append(episode)
            if progress:
                progress(
                    f"{baseline.character} seed={seed} "
                    f"{episode.get('result_name')} decisions={episode['decisions']} "
                    f"seconds={episode['wall_seconds']}"
                )
        by_character[baseline.character] = _aggregate(character_episodes)

    return {
        "schema": "spirenet-baseline-v1",
        "paths": paths.to_dict(),
        "characters": [character.upper() for character in characters],
        "seeds": list(seeds),
        "ascension": ascension,
        "episodes": episodes,
        "by_character": by_character,
        "summary": _aggregate(episodes),
    }
