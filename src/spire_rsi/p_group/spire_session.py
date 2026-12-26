"""Host-backed Spire session for the restricted P-group MCP interface."""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..baselines.spirenet import SpireNetRuntimePaths, _host_env, resolve_runtime_paths
from ..config import REPO_ROOT, load_config
from ..floor_progress import FloorProgress
from ..llm.spire_obs import PublicFrameRenderer
from .mcp_server import ActionError

EPISODE_SCHEMA_VERSION = "spire-p-group-episode-v1"
TOOL_CALL_SCHEMA_VERSION = "spire-p-group-tool-call-v1"
DECISION_SCHEMA_VERSION = "spire-p-group-decision-v1"
RESULT_NAMES = {0: "IN_PROGRESS", 1: "WIN", 2: "LOSS", 3: "ABORTED"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


class SpireHostSession:
    """One SpireHost game exposed through public observations and legal actions."""

    def __init__(
        self,
        *,
        config_path: str | Path | None,
        seed: int,
        character: str,
        ascension: int,
        max_decisions: int,
        output_dir: str | Path,
        product_label: str = "dsh",
        model_label: str = "deepseek-v4.1-flash",
        reasoning_effort: str = "medium",
    ) -> None:
        if max_decisions <= 0:
            raise ValueError("max_decisions must be positive")
        app = load_config(config_path)
        paths: SpireNetRuntimePaths = resolve_runtime_paths(app)
        self._renderer = PublicFrameRenderer(paths)
        self._character = character.upper()
        self._seed = int(seed)
        self._ascension = int(ascension)
        self._max_decisions = int(max_decisions)
        self._output_dir = Path(output_dir).resolve()
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._decision_path = self._output_dir / "decisions.jsonl"
        self._tool_call_path = self._output_dir / "tool_calls.jsonl"
        self._summary_path = self._output_dir / "summary.json"
        self._decision_path.write_text("", encoding="utf-8")
        self._tool_call_path.write_text("", encoding="utf-8")
        self._floor = FloorProgress()
        self._decisions = 0
        self._closed = False
        self._started_monotonic = time.perf_counter()
        self._summary: dict[str, Any] = {
            "schema_version": EPISODE_SCHEMA_VERSION,
            "product": product_label,
            "model": model_label,
            "reasoning_effort": reasoning_effort,
            "adapter": "restricted-spire-mcp-stdio",
            "seed": self._seed,
            "character": self._character,
            "ascension": self._ascension,
            "max_decisions": self._max_decisions,
            "completed": False,
            "terminal": False,
            "truncated": False,
            "limit_reached": False,
            "result": None,
            "result_name": "IN_PROGRESS",
            "terminal_reason": None,
            "decisions": 0,
            "tool_calls_total": 0,
            "tool_call_counts": {},
            "tool_errors_total": 0,
            "tool_error_counts": {},
            "invalid_actions": 0,
            "exposed_tools": ["observe", "step"],
            "exposed_resources": [],
            "started_at": _now(),
            "finished_at": None,
            "wall_seconds": 0.0,
            "error": None,
            **self._floor.as_summary_fields(),
        }
        self._write_summary()

        character_id = int(self._renderer.vocab.id("character", self._character))
        if str(paths.server_dir) not in sys.path:
            sys.path.insert(0, str(paths.server_dir))
        from spire.host import HostConfig, HostProcess  # type: ignore
        from spire.schema import G  # type: ignore

        self._G = G
        host_config = HostConfig(
            command=(str(paths.host_dist / "SpireHost.exe"), "--serve"),
            cwd=str(REPO_ROOT / "vendor" / "spirenet"),
            env=_host_env(paths.game_dir),
            start_timeout=180.0,
            reset_timeout=180.0,
            step_timeout=30.0,
            verify_hashes=True,
            expected_hashes=(self._renderer.vocab.hash, self._renderer.catalog.hash),
            name=f"p-group-{self._character.lower()}-{self._seed}",
            transport="stdio",
            log_path=str(self._output_dir / "spire_host.log"),
        )
        self._host: Any = HostProcess(host_config)
        try:
            self._host.__enter__()
            self._frame = self._host.reset(
                self._seed,
                [character_id],
                ascension=self._ascension,
                flags=int(app.runtime.reset_flags),
            )
            self._floor.observe(int(self._frame.gvals[G.TOTAL_FLOOR]))
            self._summary.update(self._floor.as_summary_fields())
            self._write_summary()
        except Exception as exc:  # noqa: BLE001 - preserve a machine-readable failure
            self._summary["error"] = f"{type(exc).__name__}: {exc}"
            self._summary["finished_at"] = _now()
            self._summary["wall_seconds"] = round(
                time.perf_counter() - self._started_monotonic, 3
            )
            self._write_summary()
            try:
                self._host.__exit__(type(exc), exc, exc.__traceback__)
            except Exception:  # noqa: BLE001 - keep the original startup error
                pass
            raise

    # ------------------------------------------------------------------ files
    def _write_summary(self) -> None:
        self._summary["wall_seconds"] = round(
            time.perf_counter() - self._started_monotonic, 3
        )
        _atomic_write_json(self._summary_path, self._summary)

    def _record_decision(
        self,
        *,
        action_index: int,
        label: str,
        kind: int,
        step_id: int,
        act: int,
        act_floor: int,
        total_floor: int,
        after_total_floor: int,
    ) -> None:
        record = {
            "schema_version": DECISION_SCHEMA_VERSION,
            "decision": self._decisions + 1,
            "action_index": action_index,
            "label": label,
            "kind": kind,
            "step_id": step_id,
            "act": act,
            "act_floor": act_floor,
            "total_floor": total_floor,
            "after_total_floor": after_total_floor,
            "at": _now(),
        }
        _append_jsonl(self._decision_path, record)

    # --------------------------------------------------------------- rendered
    def _state_text(self, prefix: str | None = None) -> str:
        observation, action_labels = self._renderer.render(self._frame, max_actions=1000)
        if self._frame.is_terminal:
            status = RESULT_NAMES.get(int(self._frame.result), str(self._frame.result))
        elif self._summary["limit_reached"]:
            status = "LIMIT_REACHED"
        else:
            status = "IN_PROGRESS"
        lines: list[str] = []
        if prefix:
            lines.append(prefix)
        lines.append(observation)
        lines.append(f"LEGAL_ACTION_COUNT: {len(action_labels)}")
        lines.append(f"STATUS: {status}")
        lines.append(f"DECISIONS: {self._decisions}")
        lines.append(f"FURTHEST_FLOOR: {self._summary['furthest_floor']}")
        lines.append(f"FINAL_FLOOR: {self._summary['final_floor']}")
        return "\n".join(lines)

    def observe(self) -> str:
        if self._closed:
            raise ActionError("The session is closed.")
        return self._state_text()

    def step(self, action_index: int) -> str:
        if self._closed:
            raise ActionError("The session is closed.")
        if self._frame.is_terminal:
            raise ActionError("The run is already terminal. Do not call step again.")
        if self._decisions >= self._max_decisions:
            self._summary["limit_reached"] = True
            self._summary["truncated"] = True
            self._summary["result_name"] = "LIMIT_REACHED"
            self._write_summary()
            raise ActionError(
                f"Decision limit {self._max_decisions} reached. Do not call step again."
            )
        _, action_labels = self._renderer.render(self._frame, max_actions=1000)
        if isinstance(action_index, bool) or not isinstance(action_index, int):
            raise ActionError("action_index must be an integer.")
        if not 0 <= action_index < len(action_labels):
            last = len(action_labels) - 1
            raise ActionError(
                f"Invalid action_index {action_index}. Legal indices are 0 through {last}."
            )

        label = action_labels[action_index]
        kind = int(self._frame.gvals[self._G.KIND])
        step_id = int(self._frame.step_id)
        act = int(self._frame.gvals[self._G.ACT_INDEX]) + 1
        act_floor = int(self._frame.gvals[self._G.ACT_FLOOR])
        total_floor = int(self._frame.gvals[self._G.TOTAL_FLOOR])
        try:
            self._frame = self._host.step(action_index)
        except Exception as exc:  # noqa: BLE001 - preserve the failed action
            self._summary["error"] = f"{type(exc).__name__}: {exc}"
            self._write_summary()
            raise
        self._decisions += 1
        self._floor.observe(int(self._frame.gvals[self._G.TOTAL_FLOOR]))
        after_total_floor = int(self._frame.gvals[self._G.TOTAL_FLOOR])
        self._record_decision(
            action_index=action_index,
            label=label,
            kind=kind,
            step_id=step_id,
            act=act,
            act_floor=act_floor,
            total_floor=total_floor,
            after_total_floor=after_total_floor,
        )
        self._summary["decisions"] = self._decisions
        self._summary.update(self._floor.as_summary_fields())
        if self._frame.is_terminal:
            result = int(self._frame.result)
            self._summary["terminal"] = True
            self._summary["completed"] = True
            self._summary["result"] = result
            self._summary["result_name"] = RESULT_NAMES.get(result, str(result))
            self._summary["terminal_reason"] = int(self._frame.gvals[self._G.TERMINAL_REASON])
        self._write_summary()
        return self._state_text(f"APPLIED_ACTION: [{action_index}] {label}")

    def record_tool_call(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        ok: bool,
        error: str | None,
    ) -> None:
        self._summary["tool_calls_total"] += 1
        counts = self._summary["tool_call_counts"]
        counts[name] = int(counts.get(name, 0)) + 1
        if not ok:
            self._summary["tool_errors_total"] += 1
            errors = self._summary["tool_error_counts"]
            errors[name] = int(errors.get(name, 0)) + 1
            if name == "step":
                self._summary["invalid_actions"] += 1
        _append_jsonl(
            self._tool_call_path,
            {
                "schema_version": TOOL_CALL_SCHEMA_VERSION,
                "call": self._summary["tool_calls_total"],
                "name": name,
                "arguments": arguments,
                "ok": ok,
                "error": error,
                "at": _now(),
            },
        )
        self._write_summary()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if not self._summary["terminal"] and self._summary["error"] is None:
            self._summary["truncated"] = True
            if self._summary["result_name"] == "IN_PROGRESS":
                self._summary["result_name"] = (
                    "LIMIT_REACHED" if self._summary["limit_reached"] else "INCOMPLETE"
                )
        try:
            self._host.__exit__(None, None, None)
        except Exception as exc:  # noqa: BLE001 - keep close failures in the summary
            if self._summary["error"] is None:
                self._summary["error"] = f"{type(exc).__name__}: {exc}"
        self._summary["finished_at"] = _now()
        self._write_summary()


class LazySpireSession:
    """Start SpireHost only after the MCP controller calls a tool.

    The DSH MCP client probes stdio servers with initialize/tools-list before
    starting the serving process. Lazy startup keeps that probe from allocating a
    second game and overwriting the real run's artifacts.
    """

    def __init__(self, factory: Callable[[], SpireHostSession]) -> None:
        self._factory = factory
        self._session: SpireHostSession | None = None
        self._failed = False
        self._pending_calls: list[
            tuple[str, dict[str, Any], bool, str | None]
        ] = []

    def _ensure(self) -> SpireHostSession:
        if self._session is not None:
            return self._session
        if self._failed:
            raise RuntimeError("Spire session initialization failed")
        try:
            self._session = self._factory()
        except Exception:
            self._failed = True
            raise
        pending = self._pending_calls
        self._pending_calls = []
        for name, arguments, ok, error in pending:
            self._session.record_tool_call(name, arguments, ok=ok, error=error)
        return self._session

    def observe(self) -> str:
        return self._ensure().observe()

    def step(self, action_index: int) -> str:
        return self._ensure().step(action_index)

    def record_tool_call(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        ok: bool,
        error: str | None,
    ) -> None:
        if self._session is None:
            self._pending_calls.append((name, dict(arguments), ok, error))
            return
        self._session.record_tool_call(name, arguments, ok=ok, error=error)

    def close(self) -> None:
        if self._session is not None:
            self._session.close()
