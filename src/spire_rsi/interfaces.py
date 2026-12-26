"""Small, dependency-light protocols shared by the research code.

These are intentionally narrower than the SpireAdvisor runtime protocol: the
experiment runner only needs a public observation, legal actions, and a step
result. A game-specific adapter can translate to/from Spire frames.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class Action:
    id: int
    label: str
    kind: str = "unknown"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Observation:
    episode_id: int
    step_id: int
    public_state: dict[str, Any]
    legal_actions: tuple[Action, ...]
    done: bool = False
    outcome: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StepResult:
    observation: Observation | None
    reward: float
    done: bool
    info: dict[str, Any] = field(default_factory=dict)


class EnvAdapter(Protocol):
    """Minimal synchronous adapter over one or more game episodes."""

    def reset(self, seed: int, character: str | None = None, ascension: int = 0) -> Observation:
        ...

    def step(self, episode_id: int, action_id: int) -> StepResult:
        ...

    def close(self) -> None:
        ...


@dataclass(frozen=True)
class HarnessArtifact:
    """A versioned, inspectable harness snapshot.

    The first version is deliberately a plain dict so an experiment can log the
    exact prompt/skill/memory/tool policy it evaluated. Later versions can add
    richer validation while keeping the same version identity.
    """

    version: str
    parent: str | None = None
    kind: str = "seed"
    content: dict[str, Any] = field(default_factory=dict)
    note: str = ""


@dataclass(frozen=True)
class EvalResult:
    candidate: str
    seed_count: int
    win_rate: float
    average_floor: float
    boss_win_rate: float
    invalid_action_rate: float
    llm_calls_per_game: float
    tokens_per_game: float
    wall_clock_seconds: float
    details: dict[str, Any] = field(default_factory=dict)
