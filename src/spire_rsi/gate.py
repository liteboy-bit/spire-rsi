"""Paired statistical gate for M2 harness candidates (M2-03).

The gate is deliberately independent of any model runner.  It accepts complete
``meta-val`` aggregate summaries and decides whether a candidate may become the
next incumbent.  All model-visible content is outside this module.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from random import Random
from typing import Any

from .splits import load_data_splits

GATE_SCHEMA_VERSION = "spire-statistical-gate-v1"
PRIMARY_METRIC = "furthest_floor"
PRIMARY_IS_DIAGNOSTIC = True
GATE_ALPHA = 0.05
BOOTSTRAP_REPETITIONS = 10_000
BOOTSTRAP_SEED = 20261227
SIGN_FLIP_SEED = 20261228

WIN_RATE_MARGIN = 0.0
INVALID_REPLY_RATE_MARGIN = 0.02
FALLBACK_RATE_MARGIN = 0.01
COST_RELATIVE_MARGIN = 0.25


class GateError(ValueError):
    """Raised when gate inputs violate the registered evaluation contract."""


@dataclass(frozen=True)
class GatePolicy:
    """Pre-registered gate thresholds fixed by ADAPT-004."""

    alpha: float = GATE_ALPHA
    bootstrap_repetitions: int = BOOTSTRAP_REPETITIONS
    bootstrap_seed: int = BOOTSTRAP_SEED
    sign_flip_seed: int = SIGN_FLIP_SEED
    win_rate_margin: float = WIN_RATE_MARGIN
    invalid_reply_rate_margin: float = INVALID_REPLY_RATE_MARGIN
    fallback_rate_margin: float = FALLBACK_RATE_MARGIN
    cost_relative_margin: float = COST_RELATIVE_MARGIN


@dataclass(frozen=True)
class GateRun:
    """Validated aggregate measurements for one candidate or the incumbent."""

    run_id: str
    floors: tuple[tuple[int, int], ...]
    wins: int
    completed: int
    decisions: int
    requests: int
    invalid_replies: int
    fallbacks: int
    total_tokens: int
    total_wall_seconds: float

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not self.run_id.strip():
            raise GateError("run_id must be non-empty")
        for label in (
            "wins",
            "completed",
            "decisions",
            "requests",
            "invalid_replies",
            "fallbacks",
            "total_tokens",
        ):
            _nonnegative_int(getattr(self, label), label)
        if not math.isfinite(self.total_wall_seconds) or self.total_wall_seconds < 0:
            raise GateError("total_wall_seconds must be finite and non-negative")
        if self.completed != len(self.floors):
            raise GateError("completed must equal the number of floor rows")
        seeds = [seed for seed, _ in self.floors]
        if len(set(seeds)) != len(seeds):
            raise GateError("duplicate seed in floors")
        for seed, floor in self.floors:
            if isinstance(seed, bool) or not isinstance(seed, int):
                raise GateError("floor seeds must be integers")
            _nonnegative_int(floor, "furthest_floor")
        if self.wins > self.completed:
            raise GateError("wins cannot exceed completed episodes")
        if self.invalid_replies > self.requests:
            raise GateError("invalid_replies cannot exceed requests")
        if self.fallbacks > self.decisions:
            raise GateError("fallbacks cannot exceed decisions")

    @property
    def floor_map(self) -> dict[int, int]:
        return dict(self.floors)

    @classmethod
    def from_aggregate(cls, run_id: str, aggregate: Mapping[str, Any]) -> GateRun:
        """Build a run from a successful ``spire-eval-aggregate-v1`` summary."""

        if not isinstance(run_id, str) or not run_id.strip():
            raise GateError("run_id must be non-empty")
        if not isinstance(aggregate, Mapping):
            raise GateError("aggregate must be a mapping")
        if aggregate.get("schema_version") != "spire-eval-aggregate-v1":
            raise GateError("unsupported aggregate schema")
        attempted = _nonnegative_int(aggregate.get("n_attempted"), "n_attempted")
        completed = _nonnegative_int(aggregate.get("n_completed"), "n_completed")
        errors = _nonnegative_int(aggregate.get("n_errors"), "n_errors")
        if errors or attempted != completed or completed == 0:
            raise GateError("aggregate must contain only completed, error-free episodes")
        raw_floors = aggregate.get("furthest_floor_by_seed")
        if not isinstance(raw_floors, Mapping):
            raise GateError("aggregate is missing furthest_floor_by_seed")
        floors: dict[int, int] = {}
        for raw_seed, raw_floor in raw_floors.items():
            if isinstance(raw_seed, bool) or isinstance(raw_floor, bool):
                raise GateError("seed and floor must be integers")
            if isinstance(raw_seed, int):
                seed = raw_seed
            elif isinstance(raw_seed, str):
                try:
                    seed = int(raw_seed)
                except ValueError as exc:
                    raise GateError("seed and floor must be integers") from exc
            else:
                raise GateError("seed and floor must be integers")
            if not isinstance(raw_floor, int):
                raise GateError("seed and floor must be integers")
            if seed in floors:
                raise GateError("duplicate seed in furthest_floor_by_seed")
            if raw_floor < 0:
                raise GateError("furthest_floor must be non-negative")
            floors[seed] = raw_floor
        if len(floors) != completed:
            raise GateError("every completed episode needs a furthest_floor value")

        wall = aggregate.get("total_episode_wall_seconds")
        if isinstance(wall, bool) or not isinstance(wall, (int, float)):
            raise GateError("total_episode_wall_seconds must be numeric")
        if not math.isfinite(float(wall)) or wall < 0:
            raise GateError("total_episode_wall_seconds must be finite and non-negative")

        return cls(
            run_id=run_id,
            floors=tuple(sorted(floors.items())),
            wins=_nonnegative_int(aggregate.get("wins"), "wins"),
            completed=completed,
            decisions=_nonnegative_int(aggregate.get("decisions"), "decisions"),
            requests=_nonnegative_int(aggregate.get("requests"), "requests"),
            invalid_replies=_nonnegative_int(
                aggregate.get("invalid_replies"), "invalid_replies"
            ),
            fallbacks=_nonnegative_int(aggregate.get("fallbacks"), "fallbacks"),
            total_tokens=_nonnegative_int(aggregate.get("total_tokens"), "total_tokens"),
            total_wall_seconds=float(wall),
        )


def _nonnegative_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise GateError(f"{label} must be a non-negative integer")
    return value


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _percentile(ordered: Sequence[float], q: float) -> float:
    point = (len(ordered) - 1) * q
    left = int(point)
    if left + 1 == len(ordered):
        return ordered[left]
    return ordered[left] + (point - left) * (ordered[left + 1] - ordered[left])


def _bootstrap_ci(diffs: Sequence[float], *, repetitions: int, seed: int) -> list[float]:
    rng = Random(seed)
    n = len(diffs)
    draws = sorted(_mean(rng.choices(diffs, k=n)) for _ in range(repetitions))
    return [_percentile(draws, 0.025), _percentile(draws, 0.975)]


def _sign_flip_p(diffs: Sequence[float], *, repetitions: int, seed: int) -> float:
    rng = Random(seed)
    observed = abs(_mean(diffs))
    extreme = 0
    for _ in range(repetitions):
        flipped = [value if rng.random() < 0.5 else -value for value in diffs]
        if abs(_mean(flipped)) >= observed - 1e-12:
            extreme += 1
    return (1 + extreme) / (1 + repetitions)


def _holm_adjust(p_values: Sequence[float]) -> list[float]:
    count = len(p_values)
    order = sorted(range(count), key=lambda index: (p_values[index], index))
    adjusted = [1.0] * count
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, p_values[index] * (count - rank))
        adjusted[index] = min(1.0, running)
    return adjusted


def _rate(numerator: int, denominator: int, label: str) -> float:
    if denominator <= 0:
        raise GateError(f"{label} denominator must be positive")
    return numerator / denominator


def _guardrail_checks(baseline: GateRun, candidate: GateRun, policy: GatePolicy) -> list[dict]:
    base_rates = {
        "win_rate": _rate(baseline.wins, baseline.completed, "baseline win rate"),
        "invalid_reply_rate": _rate(
            baseline.invalid_replies, baseline.requests, "baseline invalid reply rate"
        ),
        "fallback_rate": _rate(baseline.fallbacks, baseline.decisions, "baseline fallback rate"),
    }
    cand_rates = {
        "win_rate": _rate(candidate.wins, candidate.completed, "candidate win rate"),
        "invalid_reply_rate": _rate(
            candidate.invalid_replies, candidate.requests, "candidate invalid reply rate"
        ),
        "fallback_rate": _rate(
            candidate.fallbacks, candidate.decisions, "candidate fallback rate"
        ),
    }
    absolute_margins = {
        "win_rate": policy.win_rate_margin,
        "invalid_reply_rate": policy.invalid_reply_rate_margin,
        "fallback_rate": policy.fallback_rate_margin,
    }
    checks: list[dict] = []
    for name in ("win_rate", "invalid_reply_rate", "fallback_rate"):
        delta = cand_rates[name] - base_rates[name]
        if name == "win_rate":
            passed = delta >= -absolute_margins[name]
        else:
            passed = delta <= absolute_margins[name]
        checks.append(
            {
                "name": name,
                "baseline": base_rates[name],
                "candidate": cand_rates[name],
                "delta": delta,
                "margin": absolute_margins[name],
                "passed": passed,
            }
        )

    base_costs = {
        "tokens_per_game": baseline.total_tokens / baseline.completed,
        "wall_seconds_per_game": baseline.total_wall_seconds / baseline.completed,
    }
    cand_costs = {
        "tokens_per_game": candidate.total_tokens / candidate.completed,
        "wall_seconds_per_game": candidate.total_wall_seconds / candidate.completed,
    }
    for name in ("tokens_per_game", "wall_seconds_per_game"):
        base_value = base_costs[name]
        cand_value = cand_costs[name]
        if base_value == 0:
            relative = 0.0 if cand_value == 0 else None
        else:
            relative = (cand_value - base_value) / base_value
        passed = relative is not None and relative <= policy.cost_relative_margin
        checks.append(
            {
                "name": name,
                "baseline": base_value,
                "candidate": cand_value,
                "relative_change": relative,
                "margin": policy.cost_relative_margin,
                "passed": passed,
            }
        )
    return checks


def _incomplete(candidate: GateRun, reasons: Sequence[str]) -> dict:
    return {
        "candidate_id": candidate.run_id,
        "decision": "incomplete",
        "eligible": False,
        "reasons": list(reasons),
    }


def evaluate_gate(
    baseline: GateRun,
    candidates: Sequence[GateRun],
    *,
    policy: GatePolicy | None = None,
) -> dict[str, Any]:
    """Evaluate all candidates as one Holm-corrected family.

    The expected seeds are always the complete official ``meta-val`` split.
    Incomplete candidates remain visible but are not statistically tested.
    """

    policy = policy or GatePolicy()
    if policy.bootstrap_repetitions < 100 or policy.sign_flip_seed < 0:
        raise GateError("invalid gate policy")
    if not 0 < policy.alpha < 1:
        raise GateError("alpha must be between 0 and 1")
    expected_tuple = tuple(sorted(load_data_splits().seeds("meta-val")))
    expected_set = set(expected_tuple)
    if len(expected_tuple) < 2:
        raise GateError("gate needs at least two paired seeds")
    baseline_map = baseline.floor_map
    if len(baseline_map) != len(baseline.floors):
        raise GateError("baseline contains duplicate floor seeds")
    if set(baseline_map) != expected_set:
        raise GateError("baseline floors must match the expected meta-val seeds")
    if baseline.completed != len(baseline_map):
        raise GateError("baseline completed count disagrees with floors")
    if baseline.requests <= 0 or baseline.decisions <= 0:
        raise GateError("baseline is missing a rate denominator")

    seen_ids = {baseline.run_id}
    results: list[dict] = []
    complete_indices: list[int] = []
    candidates_by_id: dict[str, GateRun] = {}
    for candidate in candidates:
        if candidate.run_id in seen_ids:
            raise GateError(f"duplicate run id {candidate.run_id!r}")
        seen_ids.add(candidate.run_id)
        candidates_by_id[candidate.run_id] = candidate
        candidate_map = candidate.floor_map
        missing = sorted(expected_set - set(candidate_map))
        extra = sorted(set(candidate_map) - expected_set)
        reasons: list[str] = []
        if missing:
            reasons.append("missing_seeds")
        if extra:
            reasons.append("extra_seeds")
        if len(candidate_map) != len(candidate.floors):
            reasons.append("duplicate_floor_seeds")
        if candidate.completed != len(candidate_map):
            reasons.append("completed_floor_mismatch")
        if candidate.requests <= 0 or candidate.decisions <= 0:
            reasons.append("missing_rate_denominator")
        if reasons:
            results.append(_incomplete(candidate, reasons))
            continue
        diffs = [candidate_map[seed] - baseline_map[seed] for seed in expected_tuple]
        results.append(
            {
                "candidate_id": candidate.run_id,
                "decision": "pending",
                "eligible": False,
                "reasons": [],
                "primary": {
                    "metric": PRIMARY_METRIC,
                    "paired_differences": {
                        str(seed): diff for seed, diff in zip(expected_tuple, diffs, strict=True)
                    },
                    "mean_difference": _mean(diffs),
                    "paired_ci95": _bootstrap_ci(
                        diffs,
                        repetitions=policy.bootstrap_repetitions,
                        seed=policy.bootstrap_seed,
                    ),
                    "raw_p": _sign_flip_p(
                        diffs,
                        repetitions=policy.bootstrap_repetitions,
                        seed=policy.sign_flip_seed,
                    ),
                },
            }
        )
        complete_indices.append(len(results) - 1)

    p_values = [results[index]["primary"]["raw_p"] for index in complete_indices]
    adjusted = _holm_adjust(p_values)
    for index, adj_p in zip(complete_indices, adjusted, strict=True):
        result = results[index]
        candidate = candidates_by_id[result["candidate_id"]]
        primary = result["primary"]
        primary["holm_adjusted_p"] = adj_p
        guardrails = _guardrail_checks(baseline, candidate, policy)
        result["guardrails"] = guardrails
        reasons = []
        if primary["mean_difference"] <= 0:
            reasons.append("primary_difference_not_positive")
        if primary["paired_ci95"][0] <= 0:
            reasons.append("primary_ci_lower_not_positive")
        if adj_p > policy.alpha:
            reasons.append("holm_adjusted_p_above_alpha")
        failed_guardrails = [check["name"] for check in guardrails if not check["passed"]]
        if failed_guardrails:
            reasons.append("guardrail_failed:" + ",".join(failed_guardrails))
        result["eligible"] = not reasons
        result["decision"] = "eligible" if not reasons else "not_eligible"
        result["reasons"] = reasons

    eligible = [result for result in results if result["eligible"]]
    selected = None
    if eligible:
        best_difference = max(result["primary"]["mean_difference"] for result in eligible)
        selected = min(
            result["candidate_id"]
            for result in eligible
            if result["primary"]["mean_difference"] == best_difference
        )

    return {
        "schema_version": GATE_SCHEMA_VERSION,
        "primary_metric": PRIMARY_METRIC,
        "primary_is_diagnostic": PRIMARY_IS_DIAGNOSTIC,
        "split": "meta-val",
        "expected_seeds": list(expected_tuple),
        "baseline_id": baseline.run_id,
        "policy": {
            "alpha": policy.alpha,
            "multiple_comparison": "holm_bonferroni",
            "bootstrap_repetitions": policy.bootstrap_repetitions,
            "bootstrap_seed": policy.bootstrap_seed,
            "sign_flip_seed": policy.sign_flip_seed,
            "win_rate_margin": policy.win_rate_margin,
            "invalid_reply_rate_margin": policy.invalid_reply_rate_margin,
            "fallback_rate_margin": policy.fallback_rate_margin,
            "cost_relative_margin": policy.cost_relative_margin,
        },
        "n_candidates_submitted": len(candidates),
        "n_candidates_complete": len(complete_indices),
        "candidates": results,
        "selected_candidate": selected,
    }
