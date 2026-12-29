"""Offline demonstration bank and harness-evolution primitives.

This module never calls a live game or an online LLM.  It turns failures and
successful demonstrations into clustered, attributable candidate changes; a
separate sandboxed evaluator must pass unit tests and holdout evaluation before
a candidate can be promoted.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from .skills import SkillLibrary


@dataclass(frozen=True)
class DemoCase:
    demo_id: str
    state: Mapping[str, Any]
    action: str
    outcome: str = "success"
    score: float = 0.0
    tags: tuple[str, ...] = ()
    provenance: str = ""

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["tags"] = list(self.tags)
        return payload


class DemoBank:
    """Small retrieval bank for successful demonstrations."""

    def __init__(self, demos: Iterable[DemoCase] = ()) -> None:
        self._demos: dict[str, DemoCase] = {}
        for demo in demos:
            self.add(demo)

    def __len__(self) -> int:
        return len(self._demos)

    def add(self, demo: DemoCase) -> DemoCase:
        if not demo.demo_id:
            raise ValueError("demo_id must not be empty")
        if demo.demo_id in self._demos:
            raise ValueError(f"duplicate demo id {demo.demo_id!r}")
        self._demos[demo.demo_id] = demo
        return demo

    def retrieve(
        self,
        *,
        tags: Iterable[str] = (),
        state: Mapping[str, Any] | None = None,
        limit: int = 8,
        successful_only: bool = True,
    ) -> tuple[DemoCase, ...]:
        wanted = {str(tag).lower() for tag in tags}
        scored: list[tuple[float, DemoCase]] = []
        for demo in self._demos.values():
            if successful_only and demo.outcome != "success":
                continue
            overlap = wanted & {str(tag).lower() for tag in demo.tags}
            if wanted and not overlap:
                continue
            score = float(demo.score) + 0.5 * len(overlap)
            if state:
                for key, value in state.items():
                    if demo.state.get(key) == value:
                        score += 0.1
            scored.append((score, demo))
        scored.sort(key=lambda pair: (-pair[0], pair[1].demo_id))
        return tuple(demo for _, demo in scored[: max(0, limit)])

    def report(self) -> dict[str, Any]:
        return {
            "size": len(self._demos),
            "outcomes": dict(
                sorted(Counter(demo.outcome for demo in self._demos.values()).items())
            ),
        }


@dataclass(frozen=True)
class FailureCase:
    failure_id: str
    category: str
    summary: str
    state: Mapping[str, Any] = field(default_factory=dict)
    expected: str = ""
    observed: str = ""
    evidence: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["evidence"] = list(self.evidence)
        payload["tags"] = list(self.tags)
        return payload


@dataclass(frozen=True)
class HarnessCandidate:
    candidate_id: str
    kind: str
    description: str
    patch: str = ""
    evidence: tuple[str, ...] = ()
    status: str = "proposed"
    score: float | None = None
    tests: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["evidence"] = list(self.evidence)
        payload["tests"] = dict(self.tests)
        return payload


_ATTRIBUTION = {
    "strategy": "strategic_packet",
    "plan": "plan_contract",
    "trigger": "trigger_policy",
    "execution": "low_level_policy",
    "memory": "memory_store",
    "skill": "skill_library",
    "feature": "feature_encoder",
    "unknown": "manual_review",
}

_PROPOSAL_TEMPLATES = {
    "strategic_packet": (
        "strategic",
        "Add the missing typed evidence to the strategic packet and tighten retrieval.",
        "strategic_packet: add field + regression test",
    ),
    "plan_contract": (
        "plan_contract",
        "Add a validator case or a plan delta constraint for the failing instruction.",
        "run_plan: validator + unit test",
    ),
    "trigger_policy": (
        "trigger",
        "Adjust the trigger predicate and add a deterministic trigger test.",
        "strategy: trigger predicate + unit test",
    ),
    "low_level_policy": (
        "policy",
        "Add the failing state/action contrast to the low-level policy or feature set.",
        "policy_grid: feature/scorer + replay test",
    ),
    "memory_store": (
        "memory",
        "Tighten memory promotion or retrieval with provenance and expiry tests.",
        "memory: retrieval/promotion + unit test",
    ),
    "skill_library": (
        "skill",
        "Add or revise a versioned skill card and its activation test.",
        "skills: versioned card + unit test",
    ),
    "feature_encoder": (
        "feature",
        "Add an entity-aware feature and a holdout regression check.",
        "entity_features: encoder + holdout check",
    ),
    "manual_review": (
        "manual",
        "Cluster this failure with human review before changing the harness.",
        "manual: attribution note",
    ),
}


class HarnessEvolver:
    """Failure clustering -> attribution -> candidate proposal -> gate."""

    def __init__(
        self,
        demo_bank: DemoBank | None = None,
        skill_library: SkillLibrary | None = None,
        *,
        offline: bool = True,
    ) -> None:
        if not offline:
            raise RuntimeError("HarnessEvolver is offline-only")
        self.demo_bank = demo_bank or DemoBank()
        self.skill_library = skill_library or SkillLibrary()
        self._candidates: dict[str, HarnessCandidate] = {}
        self._next_id = 1

    def cluster_failures(
        self, failures: Sequence[FailureCase | Mapping[str, Any]]
    ) -> dict[str, list[FailureCase]]:
        clusters: dict[str, list[FailureCase]] = {}
        for raw in failures:
            failure = (
                raw
                if isinstance(raw, FailureCase)
                else FailureCase(
                    failure_id=str(raw.get("failure_id", f"failure-{len(clusters)}")),
                    category=str(raw.get("category", "unknown")),
                    summary=str(raw.get("summary", "")),
                    state=dict(raw.get("state", {})),
                    expected=str(raw.get("expected", "")),
                    observed=str(raw.get("observed", "")),
                    evidence=tuple(raw.get("evidence", ())),
                    tags=tuple(raw.get("tags", ())),
                )
            )
            clusters.setdefault(failure.category, []).append(failure)
        return {key: clusters[key] for key in sorted(clusters)}

    def attribute(
        self, failures: Sequence[FailureCase | Mapping[str, Any]]
    ) -> dict[str, Any]:
        clusters = self.cluster_failures(failures)
        return {
            "counts": {key: len(value) for key, value in clusters.items()},
            "components": {
                key: _ATTRIBUTION.get(key, "manual_review") for key in clusters
            },
            "examples": {
                key: [failure.summary for failure in value[:3]]
                for key, value in clusters.items()
            },
        }

    def propose(
        self,
        failures: Sequence[FailureCase | Mapping[str, Any]],
        *,
        limit: int = 5,
    ) -> tuple[HarnessCandidate, ...]:
        clusters = self.cluster_failures(failures)
        proposals: list[HarnessCandidate] = []
        for category in sorted(
            clusters, key=lambda key: (-len(clusters[key]), key)
        ):
            component = _ATTRIBUTION.get(category, "manual_review")
            kind, description, patch = _PROPOSAL_TEMPLATES[component]
            evidence = tuple(
                f"{failure.failure_id}:{failure.summary}"
                for failure in clusters[category][:5]
            )
            candidate = HarnessCandidate(
                candidate_id=f"cand-{self._next_id:06d}",
                kind=kind,
                description=description,
                patch=patch,
                evidence=evidence,
            )
            self._next_id += 1
            self._candidates[candidate.candidate_id] = candidate
            proposals.append(candidate)
            if len(proposals) >= max(0, limit):
                break
        return tuple(proposals)

    def evaluate(
        self,
        candidate_id: str,
        acceptance: Callable[[HarnessCandidate], Mapping[str, Any]],
    ) -> HarnessCandidate:
        candidate = self._get(candidate_id)
        try:
            result = dict(acceptance(candidate))
        except Exception as exc:  # noqa: BLE001 - failed gates stay rejected
            result = {"passed": False, "error": str(exc), "evidence": []}
        passed = bool(result.get("passed", False))
        raw_evidence = result.get("evidence", ())
        if isinstance(raw_evidence, str):
            extra_evidence = (raw_evidence,)
        else:
            extra_evidence = tuple(map(str, raw_evidence))
        updated = replace(
            candidate,
            status="promoted" if passed else "rejected",
            score=(
                float(result["score"])
                if result.get("score") is not None
                else candidate.score
            ),
            tests=result,
            evidence=tuple(dict.fromkeys((*candidate.evidence, *extra_evidence))),
        )
        self._candidates[candidate_id] = updated
        return updated

    def promote(self, candidate_id: str, *, evidence: Iterable[str] = ()) -> HarnessCandidate:
        candidate = self._get(candidate_id)
        updated = replace(
            candidate,
            status="promoted",
            evidence=tuple(dict.fromkeys((*candidate.evidence, *map(str, evidence)))),
        )
        self._candidates[candidate_id] = updated
        return updated

    def _get(self, candidate_id: str) -> HarnessCandidate:
        try:
            return self._candidates[candidate_id]
        except KeyError as exc:
            raise KeyError(f"unknown candidate {candidate_id!r}") from exc

    def report(self) -> dict[str, Any]:
        return {
            "demos": self.demo_bank.report(),
            "skills": self.skill_library.report(),
            "candidates": [candidate.as_dict() for candidate in self._candidates.values()],
            "statuses": dict(
                sorted(Counter(c.status for c in self._candidates.values()).items())
            ),
        }
