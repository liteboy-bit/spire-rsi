"""Latency/quality experiment: actual first verified display time is not proxy time."""
from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from statistics import mean
from typing import Any

ARMS = ("low+EX0", "low+EX2", "xhigh+EX0", "xhigh+EX2")
MAIN = ("low+EX2", "xhigh+EX0")


def schedule(group_ids: Sequence[str]) -> list[dict[str, Any]]:
    """Balanced cyclic order for a four-arm within-group comparison."""
    if len(set(group_ids)) != len(group_ids) or not all(group_ids):
        raise ValueError("duplicate_or_empty_groups")
    return [
        {"group_id": key, "order": list(ARMS[i % 4:]) + list(ARMS[:i % 4])}
        for i, key in enumerate(group_ids)
    ]


def _valid_num(value: Any, *, upper: float | None = None) -> bool:
    return (
        type(value) in (int, float) and math.isfinite(value) and value >= 0
        and (upper is None or value <= upper)
    )


def _quantile(values: Sequence[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    # Interpolated quantiles, defined explicitly for reproducibility.
    pos = (len(values) - 1) * p
    low, high = math.floor(pos), math.ceil(pos)
    return ordered[low] + (pos - low) * (ordered[high] - ordered[low])


def _timing(samples: Sequence[Mapping], field: str) -> dict[str, Any]:
    values = [s[field] for s in samples if _valid_num(s.get(field))]
    return {"n": len(values), "p50": _quantile(values, 0.5), "p95": _quantile(values, 0.95)}


def _first(sample: Mapping) -> float | None:
    first = sample.get("display_first_verified_seconds")
    if (
        sample.get("consumer_verified") is not True
        or sample.get("first_segment_kind") != "verified_substantive"
        or sample.get("status") != "pass"
        or not _valid_num(first)
        or not _valid_num(sample.get("display_complete_seconds"))
        or first > sample["display_complete_seconds"]
    ):
        return None
    return first


def _aggregate(samples: Sequence[Mapping]) -> dict[str, Any]:
    first = [v for sample in samples if (v := _first(sample)) is not None]
    completions = [
        s["display_complete_seconds"] for s in samples
        if s.get("status") == "pass" and s.get("consumer_verified") is True
        and _valid_num(s.get("display_complete_seconds"))
    ]
    costs = [s["cost"] for s in samples if _valid_num(s.get("cost"))]
    tokens = [s["total_tokens"] for s in samples if type(s.get("total_tokens")) is int
              and s["total_tokens"] >= 0]
    n = len(samples)
    return {
        "n": n,
        "verified_first": {"n": len(first), "p50": _quantile(first, .5),
                           "p95": _quantile(first, .95)},
        "verified_complete": {"n": len(completions), "p50": _quantile(completions, .5),
                              "p95": _quantile(completions, .95)},
        "proxy_completion": _timing(samples, "proxy_seconds"),
        "failures": sum(s.get("status") != "pass" for s in samples),
        "timeouts": sum(s.get("error") == "timeout" for s in samples),
        "disconnects": sum(s.get("error") == "disconnect" for s in samples),
        "fallbacks": sum(s.get("fallback") is True for s in samples),
        "failure_rate": sum(s.get("status") != "pass" for s in samples) / n if n else None,
        "fallback_rate": sum(s.get("fallback") is True for s in samples) / n if n else None,
        "cache": dict(Counter(s.get("cache_status", "unknown") for s in samples)),
        "known_tokens": sum(tokens), "unknown_token_samples": n - len(tokens),
        "cost": sum(costs) if len(costs) == n and n else None,
    }


def paired_interval(
    differences: Sequence[float], *, repetitions: int = 2000, seed: int = 20261226,
) -> dict[str, Any]:
    """Bootstrap independent group means (not individual requests or duplicates)."""
    if not differences or repetitions < 100:
        return {"n": len(differences), "mean": None, "lower": None, "upper": None}
    if any(not isinstance(x, int | float) or not math.isfinite(x) for x in differences):
        raise ValueError("invalid_difference")
    rng = random.Random(seed)
    n = len(differences)
    resampled = [
        sum(rng.choice(differences) for _ in range(n)) / n for _ in range(repetitions)
    ]
    return {
        "n": n, "mean": mean(differences),
        "lower": _quantile(resampled, 0.025), "upper": _quantile(resampled, 0.975),
        "repetitions": repetitions, "seed": seed,
    }


def summarize(
    samples: Sequence[Mapping[str, Any]], *, min_groups: int = 12,
    repetitions: int = 2000, seed: int = 20261226,
) -> dict[str, Any]:
    """Assess the pre-registered low+EX2 versus xhigh+EX0 comparison.

    Every row includes source, group_id, verified identity/parameter support,
    consumer display times (optional), proxy time, human score (0..10), severe
    error and failure indicators. Other arms are separate factorial controls.
    A fake clock or fixture can exercise the gate but never pass real latency.
    """
    if min_groups < 2:
        raise ValueError("min_groups_too_small")
    rows = list(samples)
    if any(s.get("arm") not in {*ARMS, "low+EX3", "xhigh+EX3"} or not s.get("group_id")
           for s in rows):
        raise ValueError("invalid_latency_sample")
    by_arm = defaultdict(list)
    for row in rows:
        by_arm[row["arm"]].append(row)
    stats = {arm: _aggregate(by_arm[arm]) for arm in (*ARMS, "low+EX3", "xhigh+EX3")
             if arm in by_arm or arm in ARMS}
    by_group = defaultdict(lambda: defaultdict(list))
    for row in rows:
        by_group[row["group_id"]][row["arm"]].append(row)
    differences = []
    exclusions = []
    factorial_complete = 0
    for group, arms in by_group.items():
        if all(arms.get(arm) for arm in ARMS):
            factorial_complete += 1
        a, b = (arms.get(arm, []) for arm in MAIN)
        if not a or not b:
            exclusions.append({"group_id": group, "reason": "missing_main_arm"})
            continue
        if any(s.get("status") != "pass" or not _valid_num(s.get("score"), upper=10)
               or s.get("human_reviewed") is not True for s in [*a, *b]):
            exclusions.append({"group_id": group, "reason": "missing_valid_human_pair"})
            continue
        differences.append(mean(s["score"] for s in a) - mean(s["score"] for s in b))
    paired = paired_interval(differences, repetitions=repetitions, seed=seed)
    main_rows = [s for s in rows if s["arm"] in MAIN]
    real_sources = bool(rows) and all(s.get("source") == "real_model" for s in rows)
    versions = {s.get("model_version") for s in rows}
    params_known = bool(rows) and len(versions) == 1 and None not in versions and all(
        s.get("effort_verified") is True for s in rows
    )
    all_verified = bool(main_rows) and all(_first(s) is not None for s in main_rows)
    severe = sum(s.get("severe_error") is True for s in main_rows)
    severity_known = bool(main_rows) and all(type(s.get("severe_error")) is bool
                                             for s in main_rows)
    p50 = stats["low+EX2"]["verified_first"]["p50"]
    reasons = []
    if not params_known:
        reasons.append("model_or_effort_unverified")
    if not all_verified:
        reasons.append("missing_consumer_substantive_display_timing")
    if paired["n"] < min_groups:
        reasons.append("insufficient_independent_pairs")
    if exclusions:
        reasons.append("incomplete_main_pair_coverage")
    if factorial_complete < len(by_group):
        reasons.append("incomplete_factorial_controls")
    if not severity_known:
        reasons.append("unknown_severity")
    if severe:
        reasons.append("severe_error")
    if p50 is not None and p50 > 3:
        reasons.append("first_verified_p50_above_3s")
    if paired["lower"] is not None and paired["lower"] < -0.5:
        reasons.append("noninferiority_not_met")
    if p50 is None or paired["lower"] is None:
        reasons.append("missing_target_measure")
    hard_fail = severe > 0 or "first_verified_p50_above_3s" in reasons or (
        "noninferiority_not_met" in reasons
    )
    gate = "fail" if hard_fail else "blocked" if reasons else "pass"
    return {
        "schema": "ex.latency_report/1", "main_comparison": list(MAIN),
        "arms": stats, "group_count": len(by_group), "full_factorial_groups": factorial_complete,
        "paired_quality_difference": paired, "excluded_pairs": exclusions,
        "severe_errors": severe, "measurement_reasons": reasons,
        "measurement_gate": gate,
        "real_status": gate if real_sources else "blocked",
        "real_reason": None if real_sources else "non_real_model_or_fixture_measurement",
        "publication_approved": False,
    }
