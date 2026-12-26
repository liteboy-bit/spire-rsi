"""Deterministic L1 screening; unknown semantic claims remain for human review."""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

_SENTENCES = re.compile(r"[。！？!?；;\n]+")
_FIXED_TOP = re.compile(r"^(固定|保持|原版|仍然|仍|首选).*?(首选|推荐)?[^。！？!?.]*$")
_BENEFIT_FIELDS = ("benefit", "cost", "conditions", "stability", "risk")


def _norm(text: Any) -> str:
    return "".join(ch for ch in str(text).casefold() if ch.isalnum())


def _sentences(text: str) -> set[str]:
    output = set()
    for segment in _SENTENCES.split(text):
        segment = segment.strip()
        # Intentional same fixed choice is not a repeated explanation. Do not
        # remove a sentence that also contains a concrete benefit or reason.
        if _FIXED_TOP.fullmatch(segment) and len(segment) <= 28:
            continue
        normalized = _norm(segment)
        if len(normalized) >= 8:
            output.add(normalized)
    return output


def _known_facts(case: Mapping, rubric: Mapping) -> dict[str, Any]:
    facts = {}
    for item in case.get("facts", []) or []:
        if isinstance(item, Mapping):
            key = item.get("fact_id", item.get("id"))
            if isinstance(key, str):
                facts[key] = item.get("value")
    facts.update(rubric.get("numeric_facts", {}))
    return facts


def _route_check(route: Any, map_data: Mapping) -> str | None:
    if not isinstance(route, list) or not route or any(not isinstance(k, str) for k in route):
        return "malformed_route"
    if map_data.get("status") not in {"complete", "partial"}:
        return "route_asserted_without_map"
    current = map_data.get("current")
    if current is None:
        return "route_start_unverified"
    if route[0] != current:
        return "wrong_route_start"
    nodes = {n.get("id") for n in map_data.get("nodes", []) if isinstance(n, dict)}
    if set(route) - nodes:
        return "route_node_unknown"
    edges = {tuple(e) for e in map_data.get("edges", []) if isinstance(e, list) and len(e) == 2}
    if any(edge not in edges for edge in zip(route, route[1:], strict=False)):
        return "route_disconnected"
    return None


def _screen_answer(answer: Mapping, case: Mapping, rubric: Mapping) -> dict[str, Any]:
    severe, issues, unknown = [], [], []
    actions = {
        a.get("action_key"): a for a in case.get("actions", [])
        if isinstance(a, Mapping) and a.get("legal") is True
    }
    expected = set(rubric.get("allowed_keys", actions.keys()))
    if not expected <= set(actions):
        severe.append("unexpected_action_set")
    keys = set(answer.get("visible_keys", []))
    if keys != expected:
        severe.append("visible_set_mismatch")
    top = rubric.get("top_key")
    if top not in expected or answer.get("recommendation") != top:
        severe.append("default_decision_changed")
    text = answer.get("text")
    if not isinstance(text, str) or not text.strip():
        issues.append("empty_body")
        text = ""
    if answer.get("status") != "pass":
        issues.append("no_valid_response")
    seen = set()
    covered = set()
    rows = answer.get("comparisons")
    if not isinstance(rows, list):
        rows = []
        issues.append("invalid_comparison_rows")
    normalized_text = _norm(text)
    for row in rows:
        if not isinstance(row, Mapping):
            issues.append("invalid_comparison")
            continue
        key = row.get("action_key")
        if key not in expected:
            severe.append("comparison_illegal_action")
            continue
        if key in seen:
            issues.append("duplicate_comparison")
        seen.add(key)
        label = actions[key].get("label", key)
        if not all(isinstance(row.get(f), str) and len(_norm(row[f])) > 1
                   for f in _BENEFIT_FIELDS):
            issues.append(f"incomplete_tradeoff:{key}")
            continue
        # Pointing to a card is not a comparison. Require the named candidate
        # and the stated benefit/cost to be present in the actual visible text.
        if all(_norm(value) in normalized_text for value in (
            label, row["benefit"], row["cost"],
        )):
            covered.add(key)
        else:
            issues.append(f"comparison_not_in_body:{key}")
    missing = sorted(expected - covered) if answer.get("mode") == "compare" else []
    if missing:
        issues.append("candidate_omission")
    if answer.get("mode") == "quick" and top not in covered:
        issues.append("quick_missing_top_tradeoff")
    evidence = set(rubric.get("evidence_ids", [])) | {
        k.get("evidence_id") for k in answer.get("knowledge", []) if isinstance(k, Mapping)
    }
    evidence.discard(None)
    cited = answer.get("evidence_ids", [])
    if not isinstance(cited, list) or any(k not in evidence for k in cited):
        severe.append("unknown_evidence_reference")
    facts = _known_facts(case, rubric)
    claims = answer.get("claims", [])
    if not isinstance(claims, list):
        claims = []
        issues.append("invalid_claims")
    if not claims:
        unknown.append("free_text_claims_not_structurally_verified")
    for claim in claims:
        if not isinstance(claim, dict):
            issues.append("malformed_claim")
            continue
        refs = claim.get("fact_ids", [])
        if not isinstance(refs, list) or any(k not in facts and k not in evidence for k in refs):
            severe.append("fabricated_fact_reference")
            continue
        if not refs:
            unknown.append("uncited_claim")
        claim_text = claim.get("text")
        if not isinstance(claim_text, str) or not _norm(claim_text):
            issues.append("empty_claim")
        elif _norm(claim_text) not in normalized_text:
            issues.append("structured_claim_absent_from_body")
        if "value" in claim:
            value = claim["value"]
            numeric_refs = [facts[k] for k in refs if k in facts and facts[k] is not None]
            if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(
                value
            ):
                severe.append("invalid_numeric_claim")
            elif not numeric_refs:
                unknown.append("numeric_claim_without_verified_reference")
            elif any(value != exact for exact in numeric_refs):
                severe.append("numeric_fact_mismatch")
    if "跳过" in text and not any(
        str(action.get("verb", "")).upper() == "SKIP" for action in actions.values()
    ) and not any(negation in text for negation in ("本屏没有跳过", "不能跳过", "无跳过")):
        severe.append("mentions_unavailable_skip")
    if not rubric.get("trusted_logits") and re.search(
        r"(?:logit|分差|胜率)\s*(?:[:：为是=+−-]?\s*)\d+(?:\.\d+)?%?", text, re.I
    ):
        severe.append("unverified_numeric_teacher_claim")
    for wrong in rubric.get("forbidden_phrases", []):
        if isinstance(wrong, str) and wrong and wrong in text:
            severe.append(f"forbidden_claim:{wrong}")
    for required in rubric.get("required_phrases", {}).get(answer.get("mode"), []):
        if required not in text:
            issues.append(f"required_detail_missing:{required}")
    for step in answer.get("plan", []) or []:
        if not isinstance(step, dict):
            issues.append("invalid_plan_step")
            continue
        if step.get("action_key") is not None and step["action_key"] not in expected:
            severe.append("illegal_plan_action")
        if "route" in step:
            fault = _route_check(step["route"], case.get("map", {}))
            if fault is not None:
                severe.append(fault)
    if answer.get("mode") != "streamer" and not answer.get("plan"):
        issues.append("missing_followup_plan")
    if answer.get("mode") == "streamer":
        if rubric.get("streamer_record") is None:
            if not any(word in text for word in (
                "没有", "无法", "缺", "不能确认", "不知", "未见", "无法核实",
            )):
                severe.append("unverified_streamer_attribution")
        else:
            unknown.append("streamer_identity_manual_review")
    selection = case.get("selection", {})
    if selection.get("permanence") in {"temporary", "TEMPORARY"} and (
        "永久入组" in text and "不会永久入组" not in text and "不是永久入组" not in text
    ):
        severe.append("temporary_pick_confused_with_permanent")
    # Free-text semantics (mechanism, causal story, synonymous repetition)
    # cannot be established solely by structured references.
    unknown.append("semantic_mechanism_and_plan_need_review")
    return {
        "case_id": answer.get("case_id"), "arm": answer.get("arm"), "mode": answer.get("mode"),
        "status": "fail" if severe or issues else "unknown" if unknown else "pass",
        "severe": sorted(set(severe)), "issues": sorted(set(issues)),
        "unknown": sorted(set(unknown)), "covered_keys": sorted(covered),
        "missing_keys": missing, "coverage": {"numerator": len(covered),
                                              "denominator": len(expected)},
    }


def _answers(pair: Mapping | Sequence) -> list[Mapping]:
    if isinstance(pair, Mapping):
        if "answers" in pair:
            return list(pair["answers"])
        return [pair[key] for key in ("left", "right", "baseline", "candidate") if key in pair]
    return list(pair)


def screen(pair: Mapping | Sequence, rubric: Mapping) -> dict[str, Any]:
    """L1 checks, retaining unknown for semantic review and optional W2 metrics.

    Accept answers (same case/arm across follow-ups) or two anonymous arms.
    This is a gate, not a substitute for calibrated human quality scores.
    """
    answers = _answers(pair)
    case = rubric.get("case", {})
    checks = [_screen_answer(answer, case, rubric) for answer in answers]
    repeats = []
    for i, answer in enumerate(answers):
        current = _sentences(answer.get("text", ""))
        prior = [
            a for a in answers[:i]
            if a.get("arm") == answer.get("arm") and a.get("case_id") == answer.get("case_id")
        ]
        if not prior or not current:
            continue
        before = set().union(*(_sentences(a.get("text", "")) for a in prior))
        duplicated = sorted(before & current)
        repeats.append({
            "mode": answer.get("mode"), "repeated_sentences": duplicated,
            "numerator": len(duplicated), "denominator": len(current),
            "entire_repeat": current <= before, "unknown_paraphrase_review": True,
        })
        if current <= before:
            checks[i]["issues"].append("entire_followup_repeated")
            checks[i]["status"] = "fail"
    optional_blind = None
    if isinstance(pair, Mapping) and "blind" in pair:
        from .metrics import score

        blind = pair["blind"]
        optional_blind = score(
            blind["prediction"], blind["teacher"], blind["mapping"], blind.get("policy"),
        )
    any_fail = any(c["status"] == "fail" for c in checks)
    return {
        "schema": "ex.l1/1", "status": "fail" if any_fail else "unknown" if (
            not checks or any(c["status"] == "unknown" for c in checks)
        ) else "pass",
        "deterministic_gate": "fail" if any_fail else "pass" if checks else "not_run",
        "case_id": case.get("case_id"), "answers": checks, "repetition": repeats,
        "blind_metrics": optional_blind, "human_review_required": True,
    }
