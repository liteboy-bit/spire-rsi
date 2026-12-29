"""Versioned strategic skill cards and deterministic activation.

A skill is a small, testable strategy unit (not an atomic-action handler).
Online retrieval may surface a skill, but only offline evolution promotes new
versions after tests and holdout evaluation.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from typing import Any

SkillPredicate = Callable[[Mapping[str, Any]], bool]
SkillApply = Callable[[Mapping[str, Any]], Any]


@dataclass(frozen=True)
class Skill:
    name: str
    version: str = "0.1"
    description: str = ""
    preconditions: tuple[str, ...] = ()
    effect: str = ""
    tags: tuple[str, ...] = ()
    enabled: bool = True
    provenance: str = "offline"
    evidence: tuple[str, ...] = ()
    predicate: SkillPredicate | None = field(default=None, compare=False, repr=False)
    apply: SkillApply | None = field(default=None, compare=False, repr=False)

    @property
    def key(self) -> tuple[str, str]:
        return self.name, self.version

    def matches(self, state: Mapping[str, Any]) -> bool:
        if not self.enabled or self.predicate is None:
            return self.enabled
        try:
            return bool(self.predicate(state))
        except Exception:  # noqa: BLE001 - a broken skill must not break a run
            return False

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload.pop("predicate", None)
        payload.pop("apply", None)
        payload["preconditions"] = list(self.preconditions)
        payload["tags"] = list(self.tags)
        payload["evidence"] = list(self.evidence)
        return payload


class SkillLibrary:
    """A small registry with one enabled version per skill name."""

    def __init__(self, skills: Iterable[Skill] = ()) -> None:
        self._skills: dict[tuple[str, str], Skill] = {}
        self._active: dict[str, tuple[str, str]] = {}
        for skill in skills:
            self.register(skill)

    def __len__(self) -> int:
        return len(self._skills)

    def register(self, skill: Skill) -> Skill:
        if not skill.name:
            raise ValueError("skill name must not be empty")
        if skill.key in self._skills:
            raise ValueError(f"duplicate skill version {skill.name}@{skill.version}")
        self._skills[skill.key] = skill
        if skill.enabled:
            self._active[skill.name] = skill.key
        return skill

    def get(self, name: str, version: str | None = None) -> Skill:
        key = (name, version) if version is not None else self._active.get(name)
        if key is None or key not in self._skills:
            raise KeyError(f"unknown skill {name!r} version {version!r}")
        return self._skills[key]

    def enable(self, name: str, version: str) -> Skill:
        skill = self.get(name, version)
        updated = replace(skill, enabled=True)
        self._skills[skill.key] = updated
        self._active[name] = updated.key
        return updated

    def disable(self, name: str, version: str | None = None) -> Skill:
        skill = self.get(name, version)
        updated = replace(skill, enabled=False)
        self._skills[skill.key] = updated
        if self._active.get(name) == skill.key:
            self._active.pop(name, None)
        return updated

    def available(
        self, state: Mapping[str, Any], *, limit: int = 8
    ) -> tuple[Skill, ...]:
        matched = [
            skill
            for name in sorted(self._active)
            if (skill := self.get(name)).matches(state)
        ]
        matched.sort(key=lambda skill: (-len(skill.tags), skill.name))
        return tuple(matched[:limit])

    def execute(self, name: str, state: Mapping[str, Any], version: str | None = None) -> Any:
        skill = self.get(name, version)
        if not skill.matches(state):
            raise ValueError(f"skill {name!r} preconditions are not satisfied")
        if skill.apply is None:
            raise ValueError(f"skill {name!r} has no implementation")
        return skill.apply(state)

    def report(self) -> dict[str, Any]:
        counts = Counter(key[0] for key in self._skills)
        return {
            "versions": dict(sorted(counts.items())),
            "active": {
                name: list(self._active[name]) for name in sorted(self._active)
            },
            "skills": [skill.as_dict() for skill in self._skills.values()],
        }
