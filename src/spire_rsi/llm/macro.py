"""Macro-decision policy layer for hybrid LLM runs.

The host protocol exposes one legal action at a time, so a macro step is a
scheduler decision rather than a host primitive.  This module invokes the LLM
only for selected observable decision kinds and asks a low-latency local
executor to propose an action for every host decision.  The executor proposal
is always produced first, even when the LLM action is kept, because the
SpireNet AdvisorEngine keeps episode history across consecutive frames.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class ActionExecutor(Protocol):
    """Return one host action row without mutating the host process."""

    def select_action(
        self,
        frame: Any,
        *,
        prev_action: int,
        req_id: int,
        game: str,
        action_count: int,
    ) -> int: ...

    def metadata(self) -> dict[str, Any]: ...


class SpireNetExecutor:
    """Adapter around the frozen SpireNet v2.2 AdvisorEngine."""

    def __init__(self, baseline: Any) -> None:
        self.baseline = baseline
        self._engine: Any | None = None

    @property
    def engine(self) -> Any:
        if self._engine is None:
            self._engine = self.baseline.create_engine()
        return self._engine

    def select_action(
        self,
        frame: Any,
        *,
        prev_action: int,
        req_id: int,
        game: str,
        action_count: int,
    ) -> int:
        response = self.engine.infer(
            req_id=req_id,
            game=game,
            frame_bytes=bytes(frame.payload),
            prev_action=prev_action,
            peek=False,
        )
        if not response.get("ok"):
            raise RuntimeError(f"macro executor inference failed: {response}")
        candidates = [
            action
            for action in response.get("actions", [])
            if not action.get("banned") and float(action.get("prob", 0.0)) > 0.0
        ]
        if not candidates:
            raise RuntimeError(
                f"macro executor found no selectable action: "
                f"{response.get('actions', [])[:3]}"
            )
        action = int(max(candidates, key=lambda item: item["prob"])["row"])
        if action < 0 or action >= action_count:
            raise RuntimeError(
                f"macro executor returned out-of-range row {action} "
                f"for {action_count} legal actions"
            )
        return action

    def metadata(self) -> dict[str, Any]:
        return {
            "name": "spirenet-v2.2",
            "character": self.baseline.character,
            "checkpoint": str(self.baseline.checkpoint),
            "checkpoint_name": self.baseline.checkpoint.name,
        }


@dataclass(frozen=True)
class MacroPolicy:
    """Call the LLM only on the named public decision kinds."""

    llm_kinds: frozenset[str]
    executor: ActionExecutor

    @classmethod
    def from_csv(
        cls,
        value: str,
        *,
        executor: ActionExecutor,
    ) -> MacroPolicy:
        kinds = frozenset(
            part.strip().upper() for part in value.split(",") if part.strip()
        )
        return cls(llm_kinds=kinds, executor=executor)

    def should_call_llm(self, kind_name: str) -> bool:
        return kind_name.upper() in self.llm_kinds

    def metadata(self) -> dict[str, Any]:
        return {
            "mode": "spirenet_executor",
            "llm_kinds": sorted(self.llm_kinds),
            "executor": self.executor.metadata(),
        }
