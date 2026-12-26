"""Batch wrapper over multiple SpireHost stdio processes.

SpireNet v2.2 does not ship the optional ``fast_native_runtime`` binary in this
workspace, so M0-06 uses the verified SpireHost transport as the executable
batch backend.  Each slot owns one host subprocess; ``reset_many``,
``step_many`` and ``release`` mirror the native batch API while keeping the
host protocol and hash checks identical to the single-episode path.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..baselines.spirenet import SpireNetRuntimePaths, _host_env
from ..config import REPO_ROOT
from ..llm.spire_obs import PublicFrameRenderer


@dataclass
class HostSlot:
    """One live SpireHost process and its current public frame."""

    index: int
    seed: int
    host: Any
    frame: Any
    decisions: int = 0
    terminal: bool = False


class SpireHostBatchEnv:
    """A small concurrent batch of independent SpireHost episodes."""

    def __init__(
        self,
        paths: SpireNetRuntimePaths,
        *,
        character: str = "IRONCLAD",
        ascension: int = 10,
        flags: int = 134216475,
        log_dir: str | Path | None = None,
        workers: int = 4,
    ) -> None:
        if str(paths.server_dir) not in sys.path:
            sys.path.insert(0, str(paths.server_dir))
        self.paths = paths
        self.character = character.upper()
        self.ascension = int(ascension)
        self.flags = int(flags)
        self.workers = max(1, int(workers))
        self.log_dir = (
            Path(log_dir)
            if log_dir is not None
            else REPO_ROOT / "artifacts" / "throughput"
        )
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._renderer = PublicFrameRenderer(paths)
        self.character_id = int(self._renderer.vocab.id("character", self.character))
        self._host_config_cls, self._host_process_cls = self._load_host_types()
        self._slots: list[HostSlot | None] = []

    def _load_host_types(self) -> tuple[Any, Any]:
        from spire.host import HostConfig, HostProcess  # type: ignore

        return HostConfig, HostProcess

    def _make_config(self, index: int, seed: int) -> Any:
        log_path = (
            self.log_dir
            / (
                f"SpireHost-batch-{self.character.lower()}-slot{index}-"
                f"seed{seed}-{os.getpid()}.stderr.log"
            )
        )
        try:
            log_path.unlink()
        except FileNotFoundError:
            pass
        return self._host_config_cls(
            command=(str(self.paths.host_dist / "SpireHost.exe"), "--serve"),
            cwd=str(REPO_ROOT / "vendor" / "spirenet"),
            env=_host_env(self.paths.game_dir),
            start_timeout=180.0,
            reset_timeout=180.0,
            step_timeout=30.0,
            verify_hashes=True,
            expected_hashes=(self._renderer.vocab.hash, self._renderer.catalog.hash),
            name=f"batch-{self.character.lower()}-slot{index}",
            transport="stdio",
            log_path=str(log_path),
        )

    def _create_slot(self, index: int, seed: int) -> HostSlot:
        host = self._host_process_cls(self._make_config(index, seed))
        try:
            frame = host.reset(
                int(seed),
                [self.character_id],
                ascension=self.ascension,
                flags=self.flags,
            )
        except Exception:
            host.close()
            raise
        return HostSlot(
            index=index,
            seed=int(seed),
            host=host,
            frame=frame,
            terminal=bool(frame.is_terminal),
        )

    @property
    def slots(self) -> list[HostSlot | None]:
        return list(self._slots)

    @property
    def host_pids(self) -> list[int]:
        pids: list[int] = []
        for slot in self._slots:
            if slot is not None and getattr(slot.host, "pid", None):
                pids.append(int(slot.host.pid))
        return pids

    def reset_many(self, seeds: Sequence[int]) -> list[Any]:
        """Reset a fresh batch of host slots and return their frames."""

        values = [int(seed) for seed in seeds]
        self.release_all()
        self._slots = [None] * len(values)
        if not values:
            return []

        def start(index: int) -> HostSlot:
            return self._create_slot(index, values[index])

        try:
            with ThreadPoolExecutor(
                max_workers=min(self.workers, len(values))
            ) as pool:
                futures = [pool.submit(start, i) for i in range(len(values))]
                for index, future in enumerate(futures):
                    self._slots[index] = future.result()
        except Exception:
            self.release_all()
            raise
        return [slot.frame for slot in self._slots if slot is not None]

    def reset_at(self, index: int, seed: int) -> Any:
        """Release one slot and reset it at a new seed."""

        index = int(index)
        if index < 0:
            raise IndexError(index)
        while len(self._slots) <= index:
            self._slots.append(None)
        self.release([index])
        slot = self._create_slot(index, int(seed))
        self._slots[index] = slot
        return slot.frame

    def step_many(self, actions: Sequence[int | None]) -> list[Any | None]:
        """Step every active slot; ``None`` leaves a released slot untouched."""

        if len(actions) != len(self._slots):
            raise ValueError("actions must align with batch slots")
        active: list[tuple[int, int]] = []
        for index, action in enumerate(actions):
            slot = self._slots[index]
            if action is not None and slot is not None and not slot.terminal:
                active.append((index, int(action)))

        def advance(item: tuple[int, int]) -> tuple[int, Any | None]:
            index, action = item
            slot = self._slots[index]
            assert slot is not None
            frame = slot.host.step(action)
            slot.frame = frame
            slot.decisions += 1
            slot.terminal = bool(frame.is_terminal)
            return index, frame

        if active:
            with ThreadPoolExecutor(
                max_workers=min(self.workers, len(active))
            ) as pool:
                for index, frame in pool.map(advance, active):
                    assert self._slots[index] is not None
                    self._slots[index].frame = frame
        return [slot.frame if slot is not None else None for slot in self._slots]

    def release(self, indices: Sequence[int]) -> None:
        for index in indices:
            index = int(index)
            if 0 <= index < len(self._slots):
                slot = self._slots[index]
                if slot is not None:
                    slot.host.close()
                    self._slots[index] = None

    def release_all(self) -> None:
        self.release(list(range(len(self._slots))))
        self._slots = []

    def close(self) -> None:
        self.release_all()

    def __enter__(self) -> SpireHostBatchEnv:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
