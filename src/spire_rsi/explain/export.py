"""Create and verify a local explanation candidate package.

Verification has separate research-integrity and consumer-admission results.
No code runs inside a consumer, no state is changed, and no automatic release
or re-ranking is performed. A content hash is not an authenticity proof.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from .knowledge import _restricted

_VERSION_FIELDS = {"game_build", "advisor_version", "codec", "resource_digest"}
_REQUIRED_TOP = {
    "schema", "artifact_id", "parent", "version", "entries", "evidence_index",
    "evaluation", "cost", "approval", "expiry", "rollback", "digest",
}
_ENTRY_FIELDS = {
    "schema", "evidence_id", "evidence_ids", "scope", "version", "role", "scene",
    "competitors", "comparison", "match_any", "conditions", "resource_limits",
    "facts", "delta", "exceptions", "limitations", "next_step", "stop_condition",
    "status", "source", "source_split", "source_case_ids", "source_group_ids",
    "case_id", "parent_version", "independent_groups", "support", "opposite",
    "unchanged", "invalid", "anomaly_status", "proof", "requires_complete_deck",
    "mechanism_summary", "mechanism_exception", "conflict_key", "direction",
    "expiry", "holdout_gain",
}
_CONTROL_FIELDS = {
    "default_action", "default_key", "action_bias", "reorder", "rank_override",
    "force_action", "ban_action", "controller", "auto_execute", "auto_click",
    "action_map", "prompt_override", "tool_permissions",
}


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"),
    ).encode("utf-8")


def _digest(package: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical({
        key: value for key, value in package.items() if key != "digest"
    })).hexdigest()


def create_package(
    artifact_id: str,
    entries: Sequence[Mapping[str, Any]],
    version: Mapping[str, Any],
    *,
    parent: str | None = None,
    evaluation: Mapping[str, Any] | None = None,
    cost: Mapping[str, Any] | None = None,
    approval: Mapping[str, Any] | None = None,
    expiry: str | None = None,
    rollback: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Make locally reviewable immutable content, not a ready-to-use release."""
    payload = {
        "schema": "ex.package/1",
        "artifact_id": artifact_id,
        "parent": parent,
        "version": deepcopy(dict(version)),
        "entries": deepcopy(list(entries)),
        "evidence_index": sorted({
            identifier
            for entry in entries
            for identifier in [entry["evidence_id"], *(entry.get("evidence_ids") or [])]
        }),
        "evaluation": deepcopy(dict(evaluation or {})),
        "cost": deepcopy(dict(cost or {})),
        "approval": deepcopy(dict(approval or {"status": "pending"})),
        "expiry": expiry,
        "rollback": deepcopy(dict(rollback or {"previous_id": parent, "fallback": "no_knowledge"})),
    }
    payload["digest"] = _digest(payload)
    return payload


def _control_field(value: Any) -> bool:
    if isinstance(value, Mapping):
        return any(
            str(key).casefold() in _CONTROL_FIELDS or _control_field(nested)
            for key, nested in value.items()
        )
    return isinstance(value, (list, tuple)) and any(_control_field(item) for item in value)


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result if result.tzinfo is not None else None
    except ValueError:
        return None


def _finite(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _research_errors(package: Mapping[str, Any]) -> list[str]:
    failures = []
    if set(package) != _REQUIRED_TOP or package.get("schema") != "ex.package/1":
        failures.append("package_schema")
    try:
        if package.get("digest") != _digest(package):
            failures.append("digest_mismatch")
    except (TypeError, ValueError, OverflowError):
        failures.append("not_canonical_json")
    if (not isinstance(package.get("artifact_id"), str)) or not package.get("artifact_id"):
        failures.append("artifact_identity")
    version = package.get("version")
    if (
        not isinstance(version, Mapping) or set(version) != _VERSION_FIELDS
        or any(not isinstance(value, str) or not value for value in version.values())
    ):
        failures.append("version_fingerprint")
    entries = package.get("entries")
    ids = set()
    index = set()
    if not isinstance(entries, list) or not entries:
        failures.append("empty_or_invalid_entries")
    else:
        for entry in entries:
            if not isinstance(entry, Mapping) or set(entry) - _ENTRY_FIELDS:
                failures.append("entry_schema")
                continue
            identifier = entry.get("evidence_id")
            if not isinstance(identifier, str) or not identifier or identifier in ids:
                failures.append("entry_identity")
                continue
            ids.add(identifier)
            index.add(identifier)
            if not isinstance(entry.get("evidence_ids", []), list) or any(
                not isinstance(key, str) or not key for key in entry.get("evidence_ids", [])
            ):
                failures.append("merged_evidence_identity")
            else:
                index.update(entry.get("evidence_ids", []))
            if entry.get("status") not in {"pass", "valid"}:
                failures.append("invalid_evidence")
            if entry.get("source_split") in {"test", "gold", "sealed", "meta-test", "meta-val"}:
                failures.append("sealed_material")
            if entry.get("source") in {"teacher_answer", "answer", "judge", "test", "private"}:
                failures.append("forbidden_source")
            if entry.get("scope") not in {
                "mechanism", "same_screen", "cross_run", "branch", "risk",
            }:
                failures.append("unknown_scope")
            if (
                entry.get("scope") == "branch"
                and entry.get("proof", {}).get("real_host") is not True
            ):
                failures.append("unverified_branch")
            declared = entry.get("version")
            if isinstance(declared, Mapping):
                if not declared or any(version.get(key) != val for key, val in declared.items()):
                    failures.append("evidence_version_mismatch")
            elif declared != "conditional_local_rules" or entry.get("source") != "manual_condition":
                failures.append("evidence_version_mismatch")
    if package.get("evidence_index") != sorted(index):
        failures.append("evidence_index_mismatch")
    if _restricted(package):
        failures.append("private_material")
    if _control_field(entries):
        failures.append("decision_control_field")
    if package.get("expiry") is not None and _time(package["expiry"]) is None:
        failures.append("invalid_expiry")
    rollback = package.get("rollback")
    if not isinstance(rollback, Mapping) or (
        rollback.get("previous_id") != package.get("parent")
        or rollback.get("fallback") != "no_knowledge"
    ):
        failures.append("rollback_pointer")
    return sorted(set(failures))


def _shadow_pass(shadow: Mapping[str, Any]) -> bool:
    if shadow.get("source") != "real_consumer" or shadow.get("same_screen_version") is not True:
        return False
    expected, observed = shadow.get("expected"), shadow.get("observed")
    if not isinstance(expected, Mapping) or not isinstance(observed, Mapping):
        return False
    fields = {
        "top_key", "ordered_keys", "allowed_keys", "target",
        "followup_branch", "selection_effect",
    }
    if not fields.issubset(expected) or not fields.issubset(observed):
        return False
    # Order is part of SpireAdvisor's output, not a set that EX may reorder.
    return all(expected[key] == observed[key] for key in fields)


def verify(
    package: Mapping[str, Any] | None,
    consumer: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Evaluate independent package and consumer gates, defaulting to disabled.

    Integrity checks do not independently prove that consumer evidence is true.
    Consumers must pass records from actual, independently verified runs.
    """
    result = {
        "schema": "ex.export-verification/1",
        "status": "blocked",
        "research_status": "blocked",
        "consumer_status": "blocked",
        "approved": False,
        "action": "disable_knowledge_keep_original",
        "reasons": [],
        "default_decision_authority": "SpireAdvisor",
    }
    if package is None:
        result["reasons"] = ["missing_package"]
        return result
    if not isinstance(package, Mapping):
        result.update(status="fail", research_status="fail", reasons=["invalid_package"])
        return result
    try:
        failures = _research_errors(package)
    except (TypeError, ValueError, AttributeError, KeyError, OverflowError):
        failures = ["malformed_package"]
    if failures:
        result.update(status="fail", research_status="fail", reasons=failures)
        return result
    result["research_status"] = "pass"
    consumer = consumer or {}
    reasons = []
    failures = []
    if consumer.get("load_status") in {"timeout", "error", "fail"}:
        failures.append("consumer_load_failed")
    if package.get("version") != consumer.get("version"):
        reasons.append("consumer_version_missing_or_mismatched")
    expiry = _time(package.get("expiry"))
    now = _time(consumer.get("as_of")) or datetime.now(UTC)
    if expiry is None:
        reasons.append("expiry_missing")
    elif expiry <= now:
        reasons.append("expired")
    approval = package.get("approval")
    if (
        not isinstance(approval, Mapping) or approval.get("status") != "approved"
        or approval.get("human_review") is not True
        or consumer.get("approval_verified") is not True
    ):
        reasons.append("human_approval_unverified")
    evaluation = package.get("evaluation")
    if not isinstance(evaluation, Mapping):
        evaluation = {}
    sample_count = evaluation.get("independent_groups")
    if (
        evaluation.get("source") != "real_independent_eval"
        or evaluation.get("frozen_candidate") is not True
        or evaluation.get("holdout_sealed_until_frozen") is not True
        or not isinstance(sample_count, int) or isinstance(sample_count, bool)
        or sample_count < 24
    ):
        reasons.append("independent_evaluation_unverified")
    if evaluation.get("severe_errors") is None:
        reasons.append("severe_errors_unknown")
    elif evaluation.get("severe_errors") != 0:
        failures.append("severe_errors")
    lower = evaluation.get("quality_ci_lower")
    if not _finite(lower):
        reasons.append("quality_interval_missing")
    elif lower < -0.5:
        failures.append("quality_noninferiority_failed")
    if evaluation.get("display_time_actual") is not True:
        reasons.append("actual_display_time_missing")
    p50, p95 = evaluation.get("display_p50_seconds"), evaluation.get("display_p95_seconds")
    if not _finite(p50) or not _finite(p95) or not 0 <= p50 <= p95:
        reasons.append("latency_distribution_missing")
    elif p50 > 3:
        failures.append("display_latency_failed")
    shadows = consumer.get("shadow_comparisons")
    if not isinstance(shadows, list) or not shadows:
        reasons.append("same_version_shadow_missing")
    elif any(not isinstance(shadow, Mapping) or not _shadow_pass(shadow) for shadow in shadows):
        failures.append("shadow_mismatch")
    rollback = consumer.get("rollback_check")
    if not isinstance(rollback, Mapping):
        reasons.append("rollback_unverified")
    elif (
        rollback.get("source") != "real_consumer"
        or rollback.get("status") != "pass"
        or rollback.get("previous_id") != package["parent"]
        or rollback.get("default_unchanged") is not True
        or rollback.get("knowledge_disabled_on_failure") is not True
    ):
        failures.append("rollback_failed")
    verdict = "fail" if failures else "blocked" if reasons else "pass"
    result.update(
        status=verdict,
        consumer_status=verdict,
        reasons=sorted(set(failures + reasons)),
        approved=verdict == "pass",
        action="admit_explanation_only" if verdict == "pass" else "disable_knowledge_keep_original",
    )
    return result
