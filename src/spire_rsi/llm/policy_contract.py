"""Pluggable low-level policy contract and deterministic routing.

The LLM strategic layer owns ``RunPlan``; low-level policies execute atomic
actions.  Keeping this contract small lets a local grid, a learned policy, a
tabular foundation model, or a value-search wrapper share one interface without
changing episode plumbing.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from .policy_grid import GridDecision
from .run_plan import RunPlan


@dataclass(frozen=True)
class PolicyBudget:
    """Runtime budget visible to a low-level policy."""

    decisions_remaining: int | None = None
    llm_calls_remaining: int | None = None
    max_search_branches: int = 0
    max_search_depth: int = 0
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PolicyContext:
    """Strategic context passed to a low-level policy.

    ``demos`` and ``memory`` are bounded, already-filtered public summaries.
    A policy must not mutate them or reach into the host process.
    """

    plan: RunPlan
    skills: tuple[Any, ...] = ()
    demos: tuple[Any, ...] = ()
    memory: tuple[Any, ...] = ()
    budget: PolicyBudget = field(default_factory=PolicyBudget)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RouteContext:
    """Cheap fields available before an atomic action is selected."""

    act: int
    kind_name: str
    plan: RunPlan
    step_id: int = 0
    metadata: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class LowLevelPolicy(Protocol):
    """Atomic-action policy interface."""

    name: str

    def select(
        self,
        frame: Any,
        kind_name: str,
        plan: RunPlan,
        action_labels: list[str],
        context: PolicyContext | None = None,
    ) -> GridDecision:
        """Return one legal action and a diagnostic decision record."""


@dataclass(frozen=True)
class RouteRule:
    """First matching rule wins; the default policy is the fallback."""

    name: str
    predicate: Callable[[RouteContext], bool]
    policy: str
    priority: int = 0


class PolicyRouter:
    """Route each decision to one registered low-level policy.

    The router is deliberately deterministic and side-effect free apart from
    diagnostics counters.  Rules are evaluated by priority then declaration
    order.  A single-policy router is the compatibility path for the existing
    policy grid.
    """

    def __init__(
        self,
        policies: Mapping[str, LowLevelPolicy],
        *,
        default: str | None = None,
        rules: Sequence[RouteRule] = (),
    ) -> None:
        if not policies:
            raise ValueError("policy router requires at least one policy")
        self.policies = dict(policies)
        self.default = default or next(iter(self.policies))
        if self.default not in self.policies:
            raise ValueError(f"default policy {self.default!r} is not registered")
        self.rules = tuple(sorted(rules, key=lambda rule: (-rule.priority, rule.name)))
        for rule in self.rules:
            if rule.policy not in self.policies:
                raise ValueError(f"route rule {rule.name!r} references unknown policy")
        self.route_counts: Counter[str] = Counter()
        self.last_route: str | None = None

    def route(self, context: RouteContext) -> tuple[str, str]:
        for rule in self.rules:
            if rule.predicate(context):
                return rule.policy, rule.name
        return self.default, "default"

    def select(
        self,
        frame: Any,
        kind_name: str,
        plan: RunPlan,
        action_labels: list[str],
        context: PolicyContext | None = None,
        *,
        route_context: RouteContext | None = None,
    ) -> GridDecision:
        route_ctx = route_context or RouteContext(
            act=int(context.metadata.get("act", 0)) if context is not None else 0,
            kind_name=kind_name,
            plan=plan,
            step_id=(
                int(context.metadata.get("step_id", 0))
                if context is not None
                else 0
            ),
            metadata=context.metadata if context is not None else {},
        )
        policy_name, rule_name = self.route(route_ctx)
        self.last_route = policy_name
        self.route_counts[f"{policy_name}:{rule_name}"] += 1
        policy = self.policies[policy_name]
        return policy.select(frame, kind_name, plan, action_labels, context)

    def report(self) -> dict[str, Any]:
        return {
            "default": self.default,
            "policies": sorted(self.policies),
            "rules": [
                {"name": rule.name, "policy": rule.policy, "priority": rule.priority}
                for rule in self.rules
            ],
            "routes": dict(sorted(self.route_counts.items())),
            "last_route": self.last_route,
        }


class HeuristicGrid:
    """Compatibility adapter exposing the existing ``PolicyGrid`` by contract."""

    name = "heuristic_grid"

    def __init__(self, grid: Any) -> None:
        self.grid = grid

    def select(
        self,
        frame: Any,
        kind_name: str,
        plan: RunPlan,
        action_labels: list[str],
        context: PolicyContext | None = None,
    ) -> GridDecision:
        return self.grid.select(frame, kind_name, plan, action_labels, context)
