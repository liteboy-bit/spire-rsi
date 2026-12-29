"""Typed, bounded input packet for the online strategic LLM.

The packet replaces the old "last three calls" transcript with a deliberate
view: trigger, public observation, current plan, execution report, retrieved
active memory, available plan updates, and remaining budget.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from .memory import MemoryItem, MemoryQuery, MemoryStore
from .run_plan import RunPlan

PLAN_SECTIONS = (
    "archetype",
    "deck",
    "route",
    "resources",
    "combat_stance",
    "review",
)


@dataclass(frozen=True)
class ExecutionReport:
    decisions: int = 0
    grid_decisions: int = 0
    llm_calls: int = 0
    plan_revisions: int = 0
    infeasible_instructions: int = 0
    low_confidence_decisions: int = 0
    invalid_instructions: int = 0
    last_reason: str = ""
    last_cell: str = ""
    last_route: str = ""
    plan_follow_rate: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StrategicPacket:
    trigger: str
    priority: int
    detail: str
    act: int
    kind_name: str
    step_id: int
    observation: str
    plan: Mapping[str, Any]
    execution_report: Mapping[str, Any]
    memory: tuple[MemoryItem, ...] = ()
    available_updates: tuple[str, ...] = PLAN_SECTIONS
    budget: Mapping[str, Any] = field(default_factory=dict)
    recent_calls: tuple[Mapping[str, Any], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "trigger": self.trigger,
            "priority": self.priority,
            "detail": self.detail,
            "act": self.act,
            "kind_name": self.kind_name,
            "step_id": self.step_id,
            "observation": self.observation,
            "plan": dict(self.plan),
            "execution_report": dict(self.execution_report),
            "memory": [item.as_dict() for item in self.memory],
            "available_updates": list(self.available_updates),
            "budget": dict(self.budget),
            "recent_calls": [dict(call) for call in self.recent_calls],
        }

    def render(self) -> str:
        """Render the packet as compact, model-readable JSON sections."""
        sections = {
            "trigger": {
                "name": self.trigger,
                "priority": self.priority,
                "detail": self.detail,
                "act": self.act,
                "kind": self.kind_name,
                "step_id": self.step_id,
            },
            "plan": dict(self.plan),
            "execution_report": dict(self.execution_report),
            "memory": [item.as_dict() for item in self.memory],
            "available_updates": list(self.available_updates),
            "budget": dict(self.budget),
            "observation": self.observation,
        }
        if self.recent_calls:
            sections["recent_calls"] = [dict(call) for call in self.recent_calls]
        return json.dumps(sections, ensure_ascii=False, separators=(",", ":"))


class StrategicPacketBuilder:
    """Build one bounded packet per strategic call."""

    def __init__(
        self,
        memory: MemoryStore | None = None,
        *,
        max_memory_items: int = 8,
        max_memory_chars: int = 2400,
        max_observation_chars: int = 12000,
        include_recent_calls: int = 0,
    ) -> None:
        self.memory = memory or MemoryStore()
        self.max_memory_items = max(0, int(max_memory_items))
        self.max_memory_chars = max(0, int(max_memory_chars))
        self.max_observation_chars = max(200, int(max_observation_chars))
        self.include_recent_calls = max(0, int(include_recent_calls))

    def build(
        self,
        *,
        trigger: str,
        priority: int,
        detail: str,
        act: int,
        kind_name: str,
        step_id: int,
        observation: str,
        plan: RunPlan,
        execution_report: ExecutionReport | Mapping[str, Any],
        budget: Mapping[str, Any] | None = None,
        recent_calls: Sequence[Mapping[str, Any]] = (),
    ) -> StrategicPacket:
        report = (
            execution_report.as_dict()
            if isinstance(execution_report, ExecutionReport)
            else dict(execution_report)
        )
        query = MemoryQuery(
            act=act,
            archetype=plan.archetype.primary,
            trigger=trigger,
            step=step_id,
            limit=self.max_memory_items,
            max_chars=self.max_memory_chars,
        )
        memory = self.memory.retrieve(query) if self.max_memory_items else ()
        recent = tuple(
            dict(call)
            for call in recent_calls[-self.include_recent_calls :]
        ) if self.include_recent_calls else ()
        observation_text = str(observation)
        if len(observation_text) > self.max_observation_chars:
            observation_text = (
                observation_text[: self.max_observation_chars - 3] + "..."
            )
        return StrategicPacket(
            trigger=trigger,
            priority=int(priority),
            detail=str(detail),
            act=int(act),
            kind_name=str(kind_name),
            step_id=int(step_id),
            observation=observation_text,
            plan=plan.to_dict(),
            execution_report=report,
            memory=memory,
            available_updates=PLAN_SECTIONS,
            budget=dict(budget or {}),
            recent_calls=recent,
        )
