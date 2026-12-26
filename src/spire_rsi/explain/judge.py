"""L2 anonymous two-order judge calibration. No external client is constructed."""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from .records import loads

FACETS = (
    "fact_accuracy", "candidate_tradeoffs", "situation_sensitivity",
    "followup_plan", "answers_current_question",
)
_ARM_MARKER = re.compile(r"\bEX(?:0|1|2|3|2-manual)\b", re.I)


@dataclass(frozen=True)
class JudgeSpec:
    family: str
    model_version: str
    answer_family: str
    temperature: float = 0.0
    reasoning_effort: str = "fixed"
    max_tokens: int = 800
    max_requests: int = 24
    source: str = "fixture"
    max_total_tokens: int | None = None


def _digest(data: Any) -> str:
    return hashlib.sha256(json.dumps(
        data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")).hexdigest()


def _body(item: Any) -> str:
    text = item.get("text") if isinstance(item, Mapping) else item
    if not isinstance(text, str) or not text.strip() or _ARM_MARKER.search(text):
        raise ValueError("invalid_or_identifying_body")
    return text


def anonymize(pair: Mapping[str, Any], swapped: bool) -> dict[str, Any]:
    """Create isolated visible pair. Do not send group ID, arm, labels or gold."""
    a, b = _body(pair["a"]), _body(pair["b"])
    return {
        "schema": "ex.judge_question/1",
        "left": b if swapped else a, "right": a if swapped else b,
        "facets": list(FACETS),
        "scale": {"0": "wrong_or_missing", "1": "true_vague", "2": "specific_verifiable"},
        "instruction": (
            "用已提供的公共局势和客观规则判断两个匿名答案。"
            "若没有足够依据，标不确定；严重事实错误必须单独标明。"
            "返回 winner=left/right/tie/unknown，severe 为 left/right 列表。"
        ),
        # The scorer may supply an already-public question; never dump the
        # underlying pair/teacher/score/gold/answer cache.
        "public_question": pair.get("public_question", ""),
    }


def _public_question_ok(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    # This is one layer of the guard; caller is responsible for sourcing only
    # a verified public question, not an arbitrary counterfactual result.
    forbidden = re.compile(r"(?i)(?:api_key|raw_row|logits?|teacher[_ ]?(?:answer|rank)|"
                           r"封存答案|教师排序|隐藏抽牌|种子[:：])")
    return not forbidden.search(value)


def _check_spec(spec: JudgeSpec, allow_live: bool) -> str | None:
    if not spec.family or not spec.model_version or not spec.answer_family:
        return "judge_identity_unknown"
    if spec.family.casefold() == spec.answer_family.casefold():
        return "same_model_family"
    if spec.source not in {"fixture", "real_model"}:
        return "judge_source_unknown"
    if spec.source == "real_model" and (
        not allow_live or spec.max_total_tokens is None or spec.max_total_tokens <= 0
    ):
        return "judge_budget_or_authorization_missing"
    if spec.max_requests < 0 or spec.max_tokens <= 0 or not math.isfinite(spec.temperature):
        return "invalid_judge_parameters"
    return None


def _invoke(
    runner: Callable[[Mapping[str, Any], JudgeSpec], Any], request: dict[str, Any],
    spec: JudgeSpec, swapped: bool, clock: Callable[[], float],
) -> tuple[dict, dict]:
    started = clock()
    row = {
        "source": spec.source, "model_requested": spec.model_version, "swapped": swapped,
        "request": request, "status": "fail", "raw_response": None,
        "model_seen": None, "usage": None, "elapsed_seconds": 0.0,
    }
    outcome: dict[str, Any] = {"winner": "unknown", "severe": [], "valid": False}
    try:
        raw = runner(request, spec)
        if isinstance(raw, str):
            row["raw_response"] = raw
            result = loads(raw)
        elif isinstance(raw, Mapping):
            # Only visible fields. Do not record reasoning or opaque provider
            # metadata in the original response.
            result = {key: raw[key] for key in (
                "winner", "severe", "scores", "reason", "model_version", "usage",
                "finish_reason",
            ) if key in raw}
            row["raw_response"] = json.dumps(result, ensure_ascii=False, allow_nan=False)
        else:
            raise ValueError("judge_response_type")
        if not isinstance(result, dict):
            raise ValueError("judge_response_shape")
        row["model_seen"] = result.get("model_version")
        usage = result.get("usage")
        if isinstance(usage, dict):
            row["usage"] = {
                key: value for key, value in usage.items() if key in {
                    "prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens",
                } and type(value) is int and value >= 0
            }
        if row["model_seen"] != spec.model_version:
            raise ValueError("judge_model_mismatch")
        if result.get("finish_reason", "stop") != "stop":
            raise ValueError("judge_truncated")
        winner = result.get("winner")
        severe = result.get("severe")
        if winner not in {"left", "right", "tie", "unknown"} or not isinstance(severe, list):
            raise ValueError("judge_invalid_verdict")
        if not set(severe) <= {"left", "right"}:
            raise ValueError("judge_invalid_severe")
        scores = result.get("scores")
        if scores is not None:
            if not isinstance(scores, dict) or set(scores) != {"left", "right"}:
                raise ValueError("judge_invalid_scores")
            for position in ("left", "right"):
                vector = scores[position]
                if (
                    not isinstance(vector, dict) or set(vector) != set(FACETS)
                    or any(type(v) is not int or not 0 <= v <= 2 for v in vector.values())
                ):
                    raise ValueError("judge_bad_facets")
            diff = sum(scores["left"].values()) - sum(scores["right"].values())
            calculated = "left" if diff > 0 else "right" if diff < 0 else "tie"
            if winner not in {calculated, "unknown"}:
                raise ValueError("judge_score_verdict_conflict")
        rename = {"left": "b" if swapped else "a", "right": "a" if swapped else "b"}
        outcome = {
            "winner": rename.get(winner, winner),
            "severe": sorted({rename[value] for value in severe}),
            "valid": winner != "unknown",
        }
        row["status"] = "pass" if outcome["valid"] else "unknown"
    except Exception as exc:
        row["error"] = str(exc) if isinstance(exc, ValueError) and str(exc).startswith(
            "judge_"
        ) else type(exc).__name__
    row["elapsed_seconds"] = max(0.0, clock() - started)
    return outcome, row


def _account(ledger: list[dict]) -> dict[str, Any]:
    defined = [
        item["usage"]["total_tokens"] for item in ledger
        if item.get("usage") is not None and "total_tokens" in item["usage"]
    ]
    return {"requests": len(ledger), "known_total_tokens": sum(defined),
            "unknown_usage_requests": len(ledger) - len(defined), "cost": None,
            "elapsed_seconds": sum(item["elapsed_seconds"] for item in ledger)}


def _pair(
    pair: Mapping, runner: Callable, spec: JudgeSpec, ledger: list,
    clock: Callable[[], float],
) -> list[dict]:
    outcomes = []
    for swapped in (False, True):
        request = anonymize(pair, swapped)
        if not _public_question_ok(request["public_question"]):
            raise ValueError("unverified_public_judge_question")
        usage = _account(ledger)
        upper_input = len(json.dumps(request, ensure_ascii=False).encode("utf-8"))
        if len(ledger) >= spec.max_requests or (
            spec.max_total_tokens is not None and (
                usage["unknown_usage_requests"]
                or usage["known_total_tokens"] + upper_input + spec.max_tokens >
                spec.max_total_tokens
            )
        ):
            outcomes.append({"winner": "unknown", "severe": [], "valid": False,
                             "reason": "judge_budget_exhausted"})
            continue
        outcome, record = _invoke(runner, request, spec, swapped, clock)
        ledger.append(record)
        outcomes.append(outcome)
    return outcomes


def calibrate(
    gold: Sequence[Mapping[str, Any]], runner: Callable | None, spec: JudgeSpec,
    *, allow_live: bool = False, clock: Callable[[], float] = time.perf_counter,
) -> dict[str, Any]:
    """12 independent gold pairs, pass only >=10 twice-correct and 0 severe misses."""
    blocked = _check_spec(spec, allow_live)
    groups = [item.get("group_id") for item in gold]
    if len(gold) != 12 or len(set(groups)) != 12 or None in groups:
        blocked = blocked or "requires_12_independent_gold_groups"
    if any(item.get("split") != "gold" for item in gold):
        blocked = blocked or "gold_split_required"
    if runner is None:
        blocked = blocked or "judge_service_unavailable"
    result: dict[str, Any] = {
        "schema": "ex.judge_calibration/1", "spec": asdict(spec),
        "status": "blocked", "reason": blocked, "gold_groups": groups,
        "rows": [], "ledger": [], "twice_correct": 0, "severe_misses": 0,
        "planned_requests": 24,
    }
    if blocked is None:
        for item in gold:
            expected = item.get("gold_winner")
            severe = item.get("gold_severe")
            if expected not in {"a", "b", "tie"} or not isinstance(severe, list) or not set(
                severe
            ) <= {"a", "b"}:
                result["reason"] = "gold_label_invalid"
                break
            try:
                outcomes = _pair(item, runner, spec, result["ledger"], clock)
            except (ValueError, KeyError, TypeError):
                outcomes = [{"winner": "unknown", "severe": [], "valid": False}] * 2
            correct = all(
                x["valid"] and x["winner"] == expected for x in outcomes
            )
            # Each severe error must be detected in both anonymous orders.
            missed = sum(len(set(severe) - set(x["severe"])) for x in outcomes)
            result["twice_correct"] += int(correct)
            result["severe_misses"] += missed
            result["rows"].append({
                "group_id": item["group_id"], "gold_winner": expected,
                "gold_severe": severe, "outcomes": outcomes, "twice_correct": correct,
                "severe_misses": missed,
            })
        enough = len(result["rows"]) == 12 and result["twice_correct"] >= 10
        if enough and result["severe_misses"] == 0 and len(result["ledger"]) == 24:
            result["status"] = "pass"
            result["reason"] = None
        else:
            result["status"] = "fail" if len(result["ledger"]) == 24 else "blocked"
            result["reason"] = result["reason"] or "judge_uncalibrated"
    result["accounting"] = _account(result["ledger"])
    result["calibration_digest"] = _digest(result)
    result["real_calibration_status"] = (
        result["status"] if spec.source == "real_model" else "blocked"
    )
    # Digest must include status fields except digest itself.
    result["calibration_digest"] = _digest({
        k: v for k, v in result.items() if k != "calibration_digest"
    })
    return result


def evaluate(
    pair: Mapping[str, Any], calibration: Mapping[str, Any], runner: Callable | None,
    spec: JudgeSpec, *, allow_live: bool = False, manual_risk: bool = False,
    random_audit: bool = False, clock: Callable[[], float] = time.perf_counter,
) -> dict[str, Any]:
    """Eligible only for initial screening; all candidates still require humans."""
    reason = _check_spec(spec, allow_live)
    if calibration.get("calibration_digest") != _digest({
        k: v for k, v in calibration.items() if k != "calibration_digest"
    }):
        reason = reason or "calibration_changed"
    if calibration.get("spec") != asdict(spec) or calibration.get("status") != "pass":
        reason = reason or "judge_uncalibrated"
    if pair.get("group_id") in calibration.get("gold_groups", []) or pair.get("split") == "gold":
        reason = reason or "gold_group_overlap"
    if runner is None:
        reason = reason or "judge_service_unavailable"
    ledger: list[dict] = []
    outcomes: list[dict] = []
    if reason is None:
        try:
            outcomes = _pair(pair, runner, spec, ledger, clock)
        except (ValueError, TypeError, KeyError):
            reason = "invalid_pair"
        if outcomes:
            if not all(x["valid"] for x in outcomes):
                reason = reason or "judge_unavailable_or_unknown"
            elif outcomes[0]["winner"] != outcomes[1]["winner"]:
                reason = "position_disagreement"
            elif outcomes[0]["winner"] == "tie":
                reason = "tie_manual_review"
            elif any(x["severe"] for x in outcomes) or manual_risk:
                reason = "severe_or_material_risk"
            elif random_audit:
                reason = "random_manual_review"
    return {
        "schema": "ex.judge_screen/1", "status": "pass" if reason is None else "blocked",
        "winner": outcomes[0]["winner"] if reason is None and outcomes else None,
        "reason": reason, "outcomes": outcomes,
        "human_final_review_required": True, "source": spec.source,
        "ledger": ledger, "accounting": _account(ledger),
    }
