"""Read-only, full-candidate explanation audit.

Teacher order is authoritative for explanation. Scores never select a new action.
No external services, model loads, or game state changes occur here.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from decimal import Decimal
from typing import Any


def _keys(value: Any, field: str, errors: list[str]) -> list[str]:
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(k, str) or not k for k in value
    ):
        errors.append(f"{field}:invalid_keys")
        return []
    keys = list(value)
    if len(set(keys)) != len(keys):
        errors.append(f"{field}:duplicate_keys")
    return keys


def _banned(value: Any, errors: list[str]) -> dict[str, Any]:
    if isinstance(value, Mapping):
        if not all(isinstance(k, str) and k for k in value):
            errors.append("banned:invalid_keys")
            return {}
        return dict(value)
    if isinstance(value, list):
        if all(isinstance(entry, str) for entry in value):
            return dict.fromkeys(_keys(value, "banned", errors), None)
        result = {}
        for entry in value:
            if not isinstance(entry, Mapping) or not isinstance(entry.get("action_key"), str):
                errors.append("banned:invalid_entry")
                continue
            key = entry["action_key"]
            if key in result:
                errors.append("banned:duplicate_keys")
            result[key] = entry.get("reason")
        return result
    errors.append("banned:invalid")
    return {}


def _label(action: Mapping[str, Any]) -> str:
    target = action.get("target")
    label = action.get("label") or action.get("source") or action["action_key"]
    if isinstance(label, Mapping):
        label = label.get("label") or label.get("canonical_id") or action["action_key"]
    if str(action.get("verb", "")).upper() == "SKIP":
        label = "跳过"
    if isinstance(target, Mapping):
        target = target.get("instance") or target.get("canonical_id")
    if target is not None and str(target) not in str(label):
        return f"{label} → {target}"
    return str(label)


def _score(value: Any) -> float | None:
    if isinstance(value, Mapping):
        # Only declared logits; do not treat probabilities as scores.
        value = value.get("logit")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        result = float(value)
    except OverflowError:
        return None
    return result if math.isfinite(result) else None


def _relation(rank: dict[str, int], key: str, other: str | None) -> str | None:
    if other is None:
        return None
    if key == other:
        return "same"
    return "ahead" if rank[key] < rank[other] else "behind"


def _num(value: float) -> str:
    return f"{value:.12g}"


def _gap(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    diff = float(Decimal(str(a)) - Decimal(str(b)))
    return diff if math.isfinite(diff) else None


def _render(audit: Mapping[str, Any], include_scores: bool) -> str:
    if audit["status"] != "pass":
        return f"暂不解释排序：{audit['reason']}。原版默认动作不由解释器改写。"
    rows = audit["comparisons"]
    top = rows[0]
    reference_key = audit["reference_key"]
    reference = next((r for r in rows if r["action_key"] == reference_key), None)
    lines = [f"{top['label']}。原版首选为{top['label']}。"]
    if audit["forced_key"] is not None:
        lines.append("此首选由护栏强制，不能按分数推断原版偏好。")
    if reference and reference["action_key"] == top["action_key"]:
        alternatives = [row for row in rows[1:] if row["relation_to_reference"] == "behind"]
        if len(alternatives) >= 2:
            a, b = alternatives[:2]
            # Compare the two options, then explicitly compare both with the reference.
            delta = _gap(a.get("score"), b.get("score"))
            if include_scores and audit["score_order_consistent"] and delta is not None:
                if delta > 0:
                    comparison = f"{a['label']} 比 {b['label']} 高 {_num(delta)}"
                elif delta == 0:
                    comparison = f"{a['label']} 与 {b['label']} 分数相同"
                else:
                    comparison = f"{a['label']} 排在 {b['label']} 前"
            else:
                comparison = f"{a['label']} 排在 {b['label']} 前"
            lines.append(f"{comparison}，但两张都排在跳过后面。")
    if reference and reference["action_key"] != top["action_key"]:
        ahead = [
            row["label"]
            for row in rows[1:]
            if row["relation_to_reference"] == "ahead"
        ]
        if ahead:
            lines.append(f"{'、'.join(ahead)}高于跳过，但首选仍是{top['label']}。")
    for row in rows:
        line = f"第{row['rank']}：{row['label']}"
        if row["relation_to_top"] == "behind":
            line += f"，排在原版首选{top['label']}后"
        if reference is not None and row["relation_to_reference"] != "same":
            line += "，排在跳过" + ("前" if row["relation_to_reference"] == "ahead" else "后")
        if include_scores and audit["score_order_consistent"]:
            if row["score_minus_top"] is not None:
                line += f"；相对首选分差 {_num(row['score_minus_top'])}"
            if row["score_minus_reference"] is not None:
                line += f"；相对跳过分差 {_num(row['score_minus_reference'])}"
        lines.append(line + "。")
    if audit["banned"]:
        lines.append("禁选项：" + "、".join(audit["banned_labels"]) + "，不计入可选比较。")
    if audit["near_tie_keys"]:
        labels = [r["label"] for r in rows if r["action_key"] in audit["near_tie_keys"]]
        if len(labels) > 1 and include_scores:
            lines.append("分差小于 0.3 的近并列候选：" + "、".join(labels) + "。")
    if audit["score_order_conflict"]:
        lines.append("分数与最终排序不一致；保留原版首选，不以分数重排。")
    elif audit.get("score_reason") == "guard_rewrite_or_unknown":
        lines.append("护栏发生变化或状态未确认；保留原版顺序，不引用分差。")
    elif not audit["scores_available"] and include_scores:
        lines.append("分数不完整或不可比，只陈述可核验的次序。")
    return "\n".join(lines)


def compare(case: Mapping[str, Any], teacher: Mapping[str, Any]) -> dict[str, Any]:
    """Compare all allowed actions without changing any original ranking.

    Return a classified audit and a separate answer-context projection. The
    projected default omits numerical logits and margins.
    """
    errors: list[str] = []
    actions_value = case.get("actions")
    actions: dict[str, Mapping[str, Any]] = {}
    public_legal: set[str] = set()
    if not isinstance(actions_value, list):
        errors.append("actions:invalid")
    else:
        for action in actions_value:
            if not isinstance(action, Mapping) or not isinstance(action.get("action_key"), str):
                errors.append("actions:invalid_key")
                continue
            key = action["action_key"]
            if not key or key in actions:
                errors.append("actions:duplicate_or_empty_key")
                continue
            actions[key] = action
            if action.get("legal") is True:
                public_legal.add(key)
            elif action.get("legal") is not False:
                errors.append(f"actions:{key}:unknown_legality")
    case_id = case.get("case_id")
    if not case_id or case_id != teacher.get("case_id"):
        errors.append("case_id:mismatch")
    layer = teacher.get("layer")
    if layer not in {"policy", "advisor", "client"}:
        errors.append("layer:invalid")
    ordered = _keys(teacher.get("ordered_keys"), "ordered_keys", errors)
    allowed_list = _keys(teacher.get("allowed_keys"), "allowed_keys", errors)
    allowed = set(allowed_list)
    banned = _banned(teacher.get("banned"), errors)
    banned_set = set(banned)
    if (set(ordered) | allowed | banned_set) - set(actions):
        errors.append("teacher:unknown_action")
    if allowed & banned_set:
        errors.append("teacher:allowed_banned_overlap")
    if allowed != public_legal - banned_set:
        errors.append("teacher:missing_or_extra_allowed_actions")
    if allowed - set(ordered):
        errors.append("ordered_keys:missing_allowed")
    # Banned/illegal actions may be present in the original ordering. Keep
    # that ordering, but use only the allowed subsequence for comparisons.
    filtered = [key for key in ordered if key in allowed]
    forced = teacher.get("forced_key")
    top = teacher.get("top_key")
    if forced is not None and (not isinstance(forced, str) or forced not in allowed):
        errors.append("forced_key:not_allowed")
    if not allowed:
        if top is not None:
            errors.append("top_key:without_legal_action")
        if forced is not None:
            errors.append("forced_key:without_legal_action")
    elif not isinstance(top, str) or top not in allowed:
        errors.append("top_key:not_allowed")
    elif forced is not None and top != forced:
        errors.append("top_key:forced_conflict")
    elif forced is None and filtered and top != filtered[0]:
        errors.append("top_key:order_conflict")
    # Teacher top is authoritative when a valid forced action overrides rank.
    # Preserve the teacher's unmodified allowed original ranking separately.
    display_order = filtered
    if isinstance(forced, str) and top == forced and forced in allowed:
        display_order = [forced, *(key for key in filtered if key != forced)]
    if len(display_order) != len(set(display_order)):
        errors.append("display_order:duplicate_keys")
    ref_candidates = [
        key for key in display_order
        if key in actions and str(actions[key].get("verb", "")).upper() == "SKIP"
    ]
    if len(ref_candidates) > 1:
        errors.append("reference:ambiguous_skip")
    reference = ref_candidates[0] if len(ref_candidates) == 1 else None
    score_value = teacher.get("scores")
    raw_scores = score_value if isinstance(score_value, Mapping) else {}
    if score_value is not None and not isinstance(score_value, Mapping):
        errors.append("scores:invalid_mapping")
    if set(raw_scores) - set(actions):
        errors.append("scores:unknown_action")
    for key, value in raw_scores.items():
        if value is not None and not isinstance(value, Mapping) and _score(value) is None:
            errors.append(f"scores:{key}:non_finite_or_invalid")
        elif isinstance(value, Mapping) and value.get("logit") is not None:
            if _score(value) is None:
                errors.append(f"scores:{key}:non_finite_or_invalid")
    status = "fail" if errors else "pass" if allowed else "blocked"
    reason = "; ".join(errors) if errors else "no_legal_action" if not allowed else None
    # W3 uses score_type; legacy fixtures and W2 used score_kind. An
    # explicit declaration cannot be overridden by a convenient default.
    score_declarations = [
        teacher[field] for field in ("score_type", "score_kind") if field in teacher
    ]
    score_scale = teacher.get("score_scale")
    legacy_implicit_logits = not score_declarations and "same_scale" not in teacher
    score_reason = None
    if any(value != "logit" for value in score_declarations):
        score_reason = "non_logit_or_conflicting_score_type"
    elif not legacy_implicit_logits and teacher.get("same_scale") is not True:
        score_reason = "unconfirmed_same_scale"
    elif score_scale is not None and not isinstance(score_scale, str):
        score_reason = "invalid_score_scale"
    elif any(
        field in teacher and teacher[field] is not False
        for field in ("guard_rewritten", "guard_changed")
    ):
        score_reason = "guard_rewrite_or_unknown"
    comparable_scale = score_reason is None
    scores = {
        key: _score(raw_scores.get(key)) if comparable_scale else None
        for key in allowed
    }
    scores_available = bool(allowed) and all(score is not None for score in scores.values())
    # No logits may be used across changed guard/unknown scale. Reject
    # contradictory order, but leave the teacher top untouched.
    score_order_conflict = False
    if scores_available and display_order and status == "pass":
        score_order_conflict = any(
            scores[a] < scores[b]
            for a, b in zip(display_order, display_order[1:], strict=False)
        )
    score_order_consistent = (
        scores_available and status == "pass" and forced is None and not score_order_conflict
    )
    rank = {key: i + 1 for i, key in enumerate(display_order)}
    rows = []
    margin = None
    margin_bucket = None
    near_tie_keys: list[str] = []
    if status == "pass":
        if score_order_consistent and len(display_order) >= 2:
            best, second = display_order[:2]
            margin = _gap(scores[best], scores[second])
            if margin is not None:
                margin_bucket = "near_tie" if margin < 0.3 else "medium" if margin < 1 else "strong"
                near_tie_keys = [
                    key for key in display_order
                    if (diff := _gap(scores[best], scores[key])) is not None and diff < 0.3
                ]
        for key in display_order:
            score = scores[key] if score_order_consistent else None
            rows.append({
                "action_key": key,
                "label": _label(actions[key]),
                "target": actions[key].get("target"),
                "rank": rank[key],
                "relation_to_top": _relation(rank, key, top),
                "relation_to_reference": _relation(rank, key, reference),
                "score": score,
                "score_minus_top": _gap(score, scores.get(top)),
                "score_minus_reference": _gap(score, scores.get(reference)),
            })
    result: dict[str, Any] = {
        "schema": "ex.audit/1",
        "case_id": case_id,
        "layer": layer,
        "status": status,
        "reason": reason,
        "errors": errors,
        "top_key": top,
        "forced_key": forced,
        "ordered_keys": ordered,
        "allowed_order": filtered,
        "allowed_keys": list(display_order),
        "banned": banned,
        "banned_labels": [_label(actions[key]) for key in banned if key in actions],
        "reference_key": reference,
        "comparisons": rows,
        "scores_available": scores_available,
        "score_reason": score_reason,
        "score_order_consistent": score_order_consistent,
        "score_order_conflict": score_order_conflict,
        "margin": margin,
        "margin_bucket": margin_bucket,
        "near_tie_keys": near_tie_keys,
    }
    result["text"] = _render(result, include_scores=True)
    result["answer_context"] = answer_context(result)
    return result


def answer_context(
    audit: Mapping[str, Any], *, include_score_differences: bool = False,
) -> dict[str, Any]:
    """Only project explicitly allowed explanation evidence, not raw scores."""
    fields = (
        "action_key", "label", "rank", "relation_to_top", "relation_to_reference",
    )
    if include_score_differences:
        fields += ("score_minus_top", "score_minus_reference")
    return {
        "status": audit["status"],
        "reason": audit["reason"],
        "top_key": audit["top_key"],
        "ordered_keys": list(audit["allowed_order"]),
        "allowed_keys": list(audit["allowed_keys"]),
        "reference_key": audit["reference_key"],
        "comparisons": [{key: row[key] for key in fields} for row in audit["comparisons"]],
        "text": _render(audit, include_scores=include_score_differences),
    }
