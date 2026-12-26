"""Evidence records separate verified facts from hypotheses and scope.

No local observation is promoted into a cross-run or causal claim by this
module. An intervention is only a local directional comparison when all
required validation and calibration fields are present.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any


def _id(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    return "ev-" + hashlib.sha256(encoded).hexdigest()[:24]


def _version(case: Mapping[str, Any]) -> dict[str, Any]:
    return {
        name: case[name]
        for name in ("game_build", "advisor_version", "codec", "resource_digest")
        if case.get(name) is not None
    }


def _base(
    case: Mapping[str, Any], scope: str, competitors: list[str],
) -> dict[str, Any]:
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or not case_id:
        raise ValueError("case_id is required")
    group_id = case.get("group_id")
    return {
        "schema": "ex.evidence/1",
        "case_id": case_id,
        "scope": scope,
        "version": _version(case),
        "role": case.get("role"),
        "scene": case.get("scene"),
        "competitors": competitors,
        "parent_version": "evidence-v1",
        "conditions": "仅限当前局面及记录版本。",
        "resource_limits": {},
        "source_case_ids": [case_id],
        "source_group_ids": [group_id] if group_id else [],
        "source_split": case.get("split", "development"),
        "independent_groups": 0,
        "support": 0,
        "opposite": 0,
        "unchanged": 0,
        "invalid": 0,
        "next_step": "核对当前合法行动与局势条件。",
        "stop_condition": "缺少同版证据时不外推。",
        "exceptions": "其他候选、费用、目标或护栏变化需重新比较。",
    }


def build(
    case: Mapping[str, Any],
    comparisons: Mapping[str, Any] | Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Build local ranked-pair evidence, never cross-run or weight explanations.

    The recommended input is the complete result from audit.compare(). An
    explicit comparison sequence is supported for a verified caller, provided
    it contains every public legal action and a coherent top/reference.
    """
    if isinstance(comparisons, Mapping):
        if comparisons.get("status") != "pass" or comparisons.get("case_id") != case.get("case_id"):
            raise ValueError("audit must pass and match the case")
        rows = comparisons.get("comparisons") or []
        expected = comparisons.get("allowed_keys") or []
        top = comparisons.get("top_key")
        ref = comparisons.get("reference_key")
        allowed_score = comparisons.get("score_order_consistent") is True
        layer = comparisons.get("layer")
    else:
        rows = list(comparisons)
        expected = [
            action["action_key"]
            for action in case.get("actions", [])
            if action.get("legal") is True
        ]
        top = next((row["action_key"] for row in rows if row.get("rank") == 1), None)
        ref = next(
            (row["action_key"] for row in rows if row.get("relation_to_reference") == "same"),
            None,
        )
        # Bare sequences do not convey score provenance/layer.
        allowed_score = False
        layer = None
    keys = [row.get("action_key") for row in rows]
    if (
        not rows or top not in keys or len(keys) != len(set(keys))
        or set(keys) != set(expected)
        or (ref is not None and ref not in keys)
    ):
        raise ValueError("comparison set is incomplete or ambiguous")
    by_key = {row["action_key"]: row for row in rows}
    if by_key[top].get("rank") != 1:
        raise ValueError("comparison top must be first in final ranking")
    if set(row.get("rank") for row in rows) != set(range(1, len(rows) + 1)):
        raise ValueError("comparison ranks ambiguous")
    action_map = {action["action_key"]: action for action in case.get("actions", [])}
    if any(key not in action_map or action_map[key].get("legal") is not True for key in keys):
        raise ValueError("comparison includes non-public or illegal action")
    if ref is not None and str(action_map[ref].get("verb", "")).upper() != "SKIP":
        raise ValueError("reference is not usable skip")
    result = []
    for row in rows:
        key = row["action_key"]
        for other, relation_field, delta_field in (
            (top, "relation_to_top", "score_minus_top"),
            (ref, "relation_to_reference", "score_minus_reference"),
        ):
            if (
                other is None or other == key
                or (other == top and relation_field != "relation_to_top")
            ):
                continue
            assert other in by_key
            relation = row.get(relation_field)
            expected_relation = "ahead" if row["rank"] < by_key[other]["rank"] else "behind"
            if relation != expected_relation:
                raise ValueError("comparison relation conflicts with ranking")
            evidence = _base(case, "same_screen", [key, other])
            evidence.update({
                "comparison": [key, other],
                "facts": {
                    "action_key": key, "reference_key": other, "relation": relation,
                    "layer": layer,
                },
                "delta": row.get(delta_field) if allowed_score else None,
                "limitations": "排序只描述原版同屏偏好；分差不是胜率，不证明网络选择理由。",
                "status": "valid",
                "source": "candidate_audit",
            })
            evidence["evidence_id"] = _id(evidence)
            result.append(evidence)
    return result


def _decimal(value: Any) -> Decimal | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        if not math.isfinite(float(value)):
            return None
    except OverflowError:
        return None
    return Decimal(str(value))


def intervention(
    case: Mapping[str, Any], observation: Mapping[str, Any],
) -> dict[str, Any]:
    """Classify local evidence only, with explicit missing/invalid branches.

    A caller supplies pre-registered reference pairs and all validated
    before/after keys, calibrated tolerance and provenance. No fabricated
    direction follows from a teacher's answer string.
    """
    compared = observation.get("comparison")
    if not isinstance(compared, list) or len(compared) != 2 or compared[0] == compared[1]:
        raise ValueError("intervention requires an explicit ordered action pair")
    result = _base(case, "same_screen", compared)
    result.update({
        "comparison": compared,
        "pair_id": observation.get("pair_id"),
        "source": "intervention",
        "facts": {},
        "delta": None,
        "direction": None,
        "limitations": "仅限该局面对照，不能作为普遍因果结论。",
        "status": "unknown",
    })
    reasons = []
    if observation.get("status") not in {"pass", "valid"}:
        reasons.append("invalid_or_unvalidated_intervention")
    if observation.get("pre_registered") is not True:
        reasons.append("missing_preregistration")
    if observation.get("single_factor_verified") is not True:
        reasons.append("single_factor_unverified")
    if observation.get("same_version_layer_scale") is not True:
        reasons.append("unmatched_version_or_score_layer")
    if observation.get("baseline_reproduced") is not True:
        reasons.append("baseline_unverified")
    before_keys, after_keys = observation.get("before_allowed"), observation.get("after_allowed")
    if (
        not isinstance(before_keys, list) or not isinstance(after_keys, list)
        or len(before_keys) != len(set(before_keys))
        or len(after_keys) != len(set(after_keys))
        or set(before_keys) != set(after_keys)
        or not set(compared).issubset(before_keys)
    ):
        reasons.append("allowed_set_changed_or_missing")
    before = observation.get("before_scores")
    after = observation.get("after_scores")
    band = _decimal(observation.get("calibrated_tolerance"))
    if (not isinstance(before, Mapping) or not isinstance(after, Mapping)):
        reasons.append("missing_scores")
    if band is None or band < 0 or not observation.get("calibration_fingerprint"):
        reasons.append("uncalibrated")
    if not reasons:
        values = [
            _decimal(scores.get(key))
            for scores in (before, after) for key in compared
        ]
        if any(value is None for value in values):
            reasons.append("missing_or_nonfinite_pair_score")
        else:
            old = values[0] - values[1]
            new = values[2] - values[3]
            delta = new - old
            direction = "unchanged" if abs(delta) <= band else "up" if delta > 0 else "down"
            result.update({
                "facts": {
                    "before_gap": float(old), "after_gap": float(new),
                    "calibrated_tolerance": float(band),
                },
                "delta": float(delta),
                "direction": direction,
                "status": "valid",
                "unchanged": int(direction == "unchanged"),
                "support": int(direction == "up"),
                "opposite": int(direction == "down"),
            })
    if reasons:
        result["facts"] = {"reasons": reasons}
        if (
            observation.get("status") in {"fail", "invalid"}
            or "allowed_set_changed_or_missing" in reasons
        ):
            result["status"] = "invalid"
            result["invalid"] = 1
    result["evidence_id"] = _id(result)
    return result


def attribution(
    pair_evidence: Mapping[str, Any], skip_evidence: Mapping[str, Any] | None = None,
) -> dict[str, str]:
    """Gate a proposed single-factor directional reason (e.g. T3).

    Against-reference and against-competitor are two different hypotheses.
    A shared increase relative to skip cannot justify between-card ordering.
    """
    if pair_evidence.get("status") != "valid":
        return {"status": "unknown", "reason": "competitor_comparison_unverified"}
    pair_direction = pair_evidence.get("direction")
    if pair_direction == "unchanged":
        shared = bool(
            skip_evidence is not None and skip_evidence.get("status") == "valid"
            and skip_evidence.get("direction") == "up"
            and skip_evidence.get("pair_id") == pair_evidence.get("pair_id")
        )
        return {
            "status": "withdraw_single_factor_claim",
            "reason": "common_benefit_vs_skip" if shared else "no_pair_direction_change",
        }
    if pair_direction in {"up", "down"}:
        return {"status": "local_direction_only", "reason": str(pair_direction)}
    return {"status": "unknown", "reason": "direction_unavailable"}
