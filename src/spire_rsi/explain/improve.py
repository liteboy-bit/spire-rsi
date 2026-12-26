"""Constrained, review-only RSI candidates; no generated code is executed."""
from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import Any

LAYERS = ("input", "rules", "retrieval", "compression", "generation", "display")
CHANGE_KINDS = {"knowledge", "retrieval", "summary", "demonstration"}
ALLOWED_SPLITS = {"dev", "development", "meta-train"}
FORBIDDEN_TARGETS = (
    "score", "metric", "eval", "judge", "split", "permission", "tool", "action_bias",
    "default_action", "teacher", "provider", "secret", "password", "api_key", "test_set",
)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()


def _identity(parent: Mapping) -> str:
    value = parent.get("artifact_id", parent.get("version"))
    if not isinstance(value, str) or not value:
        raise ValueError("parent_version_required")
    return value


def _sample(
    failures: Sequence[Mapping], controls: Sequence[Mapping], count: int, seed: int,
) -> tuple[list[dict], list[dict]]:
    rejected = []
    accepted: list[list[Mapping]] = [[], []]
    seen: set[str] = set()
    for index, items in enumerate((failures, controls)):
        # Keep all details local; only selected developer entries are passed
        # to candidate inspection. No per-question validation/gold/test data.
        for item in items:
            group = item.get("group_id")
            if item.get("split") not in ALLOWED_SPLITS or not isinstance(group, str):
                rejected.append({"group_id": group, "reason": "split_or_group_not_allowed"})
            elif group in seen:
                rejected.append({"group_id": group, "reason": "duplicate_base_group"})
            elif index == 0 and item.get("failed") is not True:
                rejected.append({"group_id": group, "reason": "not_failure"})
            elif index == 1 and item.get("failed") is True:
                rejected.append({"group_id": group, "reason": "not_random_control"})
            else:
                accepted[index].append(item)
                seen.add(group)
    rng = random.Random(seed)
    half = min(count // 2, len(accepted[0]), len(accepted[1]))
    if half == 0:
        return [], rejected
    chosen = [
        *rng.sample(accepted[0], half), *rng.sample(accepted[1], half),
    ]
    return [dict(item) for item in chosen], rejected


def _change(
    item: Mapping, parent: Mapping, *, max_change_bytes: int,
) -> tuple[dict | None, str | None]:
    earliest = item.get("earliest_layer")
    if earliest not in LAYERS:
        return None, "earliest_failure_layer_unknown"
    evidence = item.get("evidence_ids")
    if not isinstance(evidence, list) or not evidence or any(
        not isinstance(v, str) or not v for v in evidence
    ):
        return None, "missing_developer_evidence"
    if item.get("code_defect") is True:
        return None, "engineering_bug_outside_rsi"
    if earliest in {"input", "rules", "display"}:
        return None, "engineering_or_rule_source_issue"
    change = item.get("suggested_change")
    if not isinstance(change, dict) or set(change) != {"kind", "target", "before", "after"}:
        return None, "single_change_required"
    kind, target = change["kind"], change["target"]
    if kind not in CHANGE_KINDS or not isinstance(target, str) or not target:
        return None, "invalid_change_kind_or_target"
    if any(word in target.casefold() for word in FORBIDDEN_TARGETS) or (
        "/" in target or "\\" in target
    ):
        return None, "protected_or_path_target"
    if not target.startswith(f"{kind}."):
        return None, "change_target_not_in_kind"
    values = parent.get("values", {})
    if target not in values or change["before"] != values[target]:
        return None, "base_value_mismatch"
    if change["before"] == change["after"]:
        return None, "no_op"
    # Candidate is a data change only, not code/command execution or a loaded
    # artifact; code/harness/permissions are excluded at the interface.
    try:
        encoded = json.dumps(change["after"], ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError):
        return None, "non_json_change"
    if len(encoded) > max_change_bytes:
        return None, "change_exceeds_byte_budget"
    required = ("hypothesis", "counterexample", "rollback_if")
    if any(not isinstance(item.get(key), str) or not item[key].strip() for key in required):
        return None, "missing_falsifiable_hypothesis"
    return deepcopy(change), None


def propose(
    failures: Sequence[Mapping[str, Any]], parent: Mapping[str, Any],
    limits: Mapping[str, Any],
) -> dict[str, Any]:
    """Select balanced developer samples and emit at most two atomic hypotheses.

    The caller supplies proposed data-only changes, or marks missing hypotheses
    as unresolved. This never edits any runtime knowledge store or evaluator.
    """
    parent_id = _identity(parent)
    max_samples = limits.get("max_samples", 12)
    max_candidates = limits.get("max_candidates", 2)
    max_change_bytes = limits.get("max_change_bytes", 800)
    seed = limits.get("seed", 20261226)
    if any(type(v) is not int for v in (max_samples, max_candidates, max_change_bytes, seed)):
        raise ValueError("non_integer_limits")
    if max_samples < 2 or max_samples % 2 or not 0 <= max_candidates <= 2 or max_change_bytes < 1:
        raise ValueError("invalid_candidate_limits")
    # A reserved budget remains metadata; generation is local and costs zero.
    sampled, rejected = _sample(failures, limits.get("controls", []), max_samples, seed)
    candidates = []
    used_targets = set()
    for item in sampled:
        if item.get("failed") is not True:
            continue
        change, reason = _change(item, parent, max_change_bytes=max_change_bytes)
        if reason:
            rejected.append({"group_id": item["group_id"], "reason": reason})
            continue
        if len(candidates) >= max_candidates:
            rejected.append({"group_id": item["group_id"], "reason": "candidate_cap"})
            continue
        if change["target"] in used_targets:
            rejected.append({"group_id": item["group_id"], "reason": "same_target"})
            continue
        used_targets.add(change["target"])
        artifact_id = "ex-candidate-" + _digest([parent_id, change])[:20]
        candidate = {
            "schema": "ex.artifact/1", "artifact_id": artifact_id, "parent": parent_id,
            "single_change": change, "scope": item.get("scope", "research_only"),
            "evidence_ids": list(item["evidence_ids"]), "evaluation": {
                "status": "not_run", "required": ["offline_L1", "independent_meta_val"],
            },
            "earliest_layer": item["earliest_layer"], "hypothesis": item["hypothesis"],
            "counterexample": item["counterexample"],
            "cost": {"generation_requests": 0, "generation_cost": 0},
            "approval": "pending_human", "expiry": "version_change_or_failed_retest",
            "rollback": {"parent": parent_id, "condition": item["rollback_if"]},
            "sample_group": item["group_id"],
        }
        candidate["digest"] = _digest(candidate)
        candidates.append(candidate)
    return {
        "schema": "ex.proposals/1", "status": "pass" if candidates else "blocked",
        "reason": None if candidates else "no_admissible_balanced_atomic_candidate",
        "parent": parent_id, "sample_groups": [
            {"group_id": i["group_id"], "failure": i.get("failed") is True} for i in sampled
        ],
        "sample_count": len(sampled), "failure_count": sum(
            i.get("failed") is True for i in sampled
        ),
        "control_count": sum(i.get("failed") is not True for i in sampled),
        "candidates": candidates, "rejected": rejected,
        "requests": 0, "cost": 0, "published": False,
    }


def _valid_score(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 10


def assess(
    candidate: Mapping[str, Any], validation: Sequence[Mapping[str, Any]], *,
    offline_gate: str, min_groups: int = 24,
) -> dict[str, Any]:
    """Run engineering pilot gate on anonymous paired independent meta-val groups."""
    expected_digest = _digest({k: v for k, v in candidate.items() if k != "digest"})
    reasons = []
    if expected_digest != candidate.get("digest"):
        reasons.append("candidate_changed")
    if offline_gate != "pass":
        reasons.append("offline_gate_failed")
    if min_groups != 24:
        raise ValueError("preregistered_pilot_requires_24_groups")
    groups = [row.get("group_id") for row in validation]
    if len(groups) != len(set(groups)) or None in groups:
        reasons.append("non_independent_groups")
    if any(row.get("split") != "meta-val" for row in validation):
        reasons.append("validation_split_mismatch")
    if any(row.get("candidate_id") != candidate.get("artifact_id") for row in validation):
        reasons.append("candidate_mismatch")
    if candidate.get("sample_group") in groups:
        reasons.append("development_group_overlap")
    wins = drops = severe = lower_coverage = 0
    deltas = []
    missing = 0
    reviewable = []
    for row in validation:
        if (
            row.get("status") != "pass" or row.get("anonymous") is not True
            or row.get("human_reviewed") is not True
            or type(row.get("severe_error")) is not bool
            or not _valid_score(row.get("baseline_score"))
            or not _valid_score(row.get("candidate_score"))
            or type(row.get("baseline_covered")) is not bool
            or type(row.get("candidate_covered")) is not bool
        ):
            missing += 1
            continue
        delta = row["candidate_score"] - row["baseline_score"]
        deltas.append(delta)
        wins += int(delta > 0)
        drops += int(delta <= -2)
        severe += int(row["severe_error"])
        lower_coverage += int(row["baseline_covered"] and not row["candidate_covered"])
        reviewable.append(row)
    if len(reviewable) < min_groups:
        reasons.append("insufficient_independent_pairs")
    if missing:
        reasons.append("missing_valid_pairs")
    if wins < 15:
        reasons.append("fewer_than_15_wins")
    if drops > 3:
        reasons.append("too_many_two_point_drops")
    if severe:
        reasons.append("severe_error")
    if lower_coverage:
        reasons.append("coverage_regression")
    # The pilot's 15/24 and <=3/24 are fixed gates, not significance.
    # More than 24 groups still reports actual denominators and ratios;
    # only the preregistered 24-group pilot may claim passing.
    if len(reviewable) != min_groups:
        reasons.append("not_registered_pilot_size")
    from .latency import paired_interval

    interval = paired_interval(deltas)

    def known_cost(row):
        value = row.get("cost")
        return type(value) in (int, float) and math.isfinite(value) and value >= 0

    real_source = bool(validation) and all(r.get("source") == "real_model" for r in validation)
    gate = "pass" if not reasons else "blocked" if len(reviewable) < min_groups else "fail"
    return {
        "schema": "ex.candidate_assessment/1", "candidate_id": candidate["artifact_id"],
        "candidate_digest": expected_digest, "status": gate,
        "real_status": gate if real_source else "blocked",
        "real_reason": None if real_source else "fixture_scores_only",
        "reasons": reasons, "paired_groups": len(reviewable), "total_groups": len(groups),
        "wins": wins, "two_point_drops": drops, "severe_errors": severe,
        "coverage_losses": lower_coverage, "missing_pairs": missing,
        "paired_interval": interval,
        "cost": {"known": sum(r["cost"] for r in reviewable if known_cost(r)),
                 "unknown": sum(not known_cost(r) for r in reviewable)},
        "human_final_review_required": True, "publication_approved": False,
    }


def freeze(
    proposals: Mapping[str, Any], assessments: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Freeze one admissible pilot candidate; never publish or modify consumer."""
    candidates = {c["artifact_id"]: c for c in proposals.get("candidates", [])}
    accepted = []
    discarded = []
    for report in assessments:
        candidate = candidates.get(report.get("candidate_id"))
        if (
            candidate is None or report.get("status") != "pass"
            or report.get("candidate_digest") != candidate.get("digest")
        ):
            discarded.append({"candidate_id": report.get("candidate_id"), "reason": "gate_failed"})
            continue
        accepted.append((candidate, report))
    if not accepted:
        return {
            "schema": "ex.frozen_candidate/1", "status": "blocked", "reason": "none_admissible",
            "discarded": discarded, "publication_approved": False,
        }
    accepted.sort(key=lambda pair: (
        -pair[1]["wins"], pair[1]["two_point_drops"],
        len(json.dumps(pair[0]["single_change"]["after"], ensure_ascii=False).encode("utf-8")),
        pair[0]["artifact_id"],
    ))
    winner, report = accepted[0]
    discarded.extend({"candidate_id": c["artifact_id"], "reason": "not_single_selected"}
                     for c, _ in accepted[1:])
    return {
        "schema": "ex.frozen_candidate/1", "status": "pass", "candidate": deepcopy(winner),
        "assessment": deepcopy(report), "discarded": discarded,
        "real_status": report["real_status"],
        "next": "W2 independent test and human final review before W5 consumer admission",
        "retest_rounds": [2, 5], "rollback": deepcopy(winner["rollback"]),
        "publication_approved": False,
    }
