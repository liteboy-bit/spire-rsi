"""Independent EX answer and blind request construction. No controller imports."""
from __future__ import annotations

import json
import math
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

ARMS = {"EX0", "EX1", "EX2", "EX2-manual", "EX3"}
MODES = {"quick", "compare", "alternative", "streamer", "blind"}
CASE_FIELDS = (
    "case_id", "scene", "role", "act", "floor", "ascension", "game_build",
    "player", "deck", "map", "inventory", "links", "selection", "facts", "missing",
)
ACTION_FIELDS = (
    "action_key", "verb", "source", "target", "instance", "upgrade", "slot",
    "position", "legal", "label", "restriction", "restrictions", "limitation", "target_instance",
)
PRIVATE_FIELDS = {
    "seed", "rng", "rng_state", "hidden", "hidden_state", "future_draws", "draw_order",
    "raw", "payload", "frame_payload", "row", "row_index", "row_to_key", "raw_row",
    "mapping", "by_id", "teacher", "scores", "logit", "logits", "prediction_digest",
    "intervention", "branch", "restricted", "secret", "api_key", "authorization",
    "path", "file_path", "run_path", "key_map", "source_digest",
}
BLIND_FORBIDDEN = {
    "action_key", "top_key", "recommended_key", "forced_key", "ordered_keys",
    "teacher_order", "teacher_top", "answer_context", "banned",
}
TEXTS = {
    "quick": "快评：解释首选的核心取舍、当前战力缺口、眼前打法及下一步。",
    "compare": "这些选项怎么取舍？逐项比较所有合法选项（含跳过/离店）。",
    "alternative": "假设我改拿指定的备选；下一步怎么打、抓什么、何时止损？",
    "streamer": "主播会怎么选？只能用同版本同屏且实际选择的证据；没有则说明缺口。",
    "blind": "仅根据公开局势预测合法短号的排序、并列、干预方向或弃答。",
}
JSON_FORMAT = (
    "仅返回 JSON 对象，含 text（完整中文正文）、recommendation（原版首选键，不改动）、"
    "claims（每项含 text 与 fact_ids）、comparisons（每项含 action_key、benefit、cost、"
    "conditions、stability、risk）、evidence_ids（引用编号列表）、plan（步骤对象列表，"
    "路线用 route 节点列表，若未知只给条件）。不要求给出思维链。"
)
PROMPT = (
    "你只负责解释和规划，不控制游戏。SpireAdvisor保留唯一默认决策权。"
    "原版首选是外部提供的已知结论，不可重排；可以指出风险。"
    "逐项比较眼前收益、兑现条件、稳定性、机会成本及后续打法；"
    "不知道的事实须注明，不虚构牌面、地图、主播操作、胜率或模型动机。"
    "只用给出的公开事实、同版规则及允许的证据。缺同屏实验仅作条件推演。"
    "先回答当前问题，不重复整个上一答。"
)
BLIND_PROMPT = (
    "独立盲预测，不读取或推断隐藏信息。返回 JSON，ordered_prediction、tie_keys "
    "只能包含本题短号；direction、flip、abstain 可用 null/弃答。"
)


def canonical_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":"))


def _reject_private(value: Any, *, blind: bool = False, where: str = "$") -> None:
    blocked = PRIVATE_FIELDS | (BLIND_FORBIDDEN if blind else set())
    if isinstance(value, dict):
        for key, item in value.items():
            map_row = key == "row" and where == "$.map.nodes"
            if not isinstance(key, str) or (key.lower() in blocked and not map_row):
                raise ValueError(f"private_field:{where}.{key}")
            _reject_private(item, blind=blind, where=f"{where}.{key}")
    elif isinstance(value, list):
        for item in value:
            _reject_private(item, blind=blind, where=where)
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"non_finite:{where}")
    elif value is not None and not isinstance(value, str | bool | int | float):
        raise ValueError(f"non_json:{where}")


def _select(obj: Mapping[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    return {key: deepcopy(obj[key]) for key in fields if key in obj}


def _public(case: Mapping[str, Any], *, blind: bool = False) -> tuple[dict, list[str]]:
    expected = "ex.blind_question/1" if blind else "ex.case/1"
    if case.get("schema") != expected:
        raise ValueError(f"expected_{expected}")
    if blind:
        from .splits import digest

        if case.get("question_id") != digest({
            k: v for k, v in case.items() if k != "question_id"
        }):
            raise ValueError("unverified_blind_question")
    public = _select(case, CASE_FIELDS + (("question_id",) if blind else ()))
    if not public.get("case_id"):
        raise ValueError("missing_case_id")
    actions = case.get("actions")
    if not isinstance(actions, list) or not actions:
        raise ValueError("missing_actions")
    id_field = "id" if blind else "action_key"
    action_fields = tuple(field for field in ACTION_FIELDS if field != "action_key")
    if not blind:
        action_fields += ("action_key",)
    else:
        action_fields += ("id",)
    checked = []
    keys = []
    seen = set()
    for action in actions:
        if not isinstance(action, dict):
            raise ValueError("bad_action")
        key = action.get(id_field)
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError("ambiguous_action")
        seen.add(key)
        if blind and "action_key" in action:
            raise ValueError("blind_contains_real_key")
        if action.get("legal", True) is not True:
            continue
        checked.append(_select(action, action_fields))
        keys.append(key)
    if not keys:
        raise ValueError("no_legal_actions")
    public["actions"] = checked
    _reject_private(public, blind=blind)
    return public, keys


def _knowledge(raw: Any, arm: str) -> tuple[list, dict]:
    # Retrieval is an upstream EX concern; retain local safety cap on the exact
    # serialized block. UTF-8 bytes are a conservative proxy, NOT model token usage.
    if isinstance(raw, dict):
        entries = raw.get("entries", [])
    else:
        entries = raw or []
    if not isinstance(entries, list):
        raise ValueError("knowledge_not_list")
    chosen: list[Any] = []
    dropped = []
    if arm == "EX0":
        return [], {"meter": "utf8_bytes_proxy", "items": 0, "bound": 0,
                    "excluded": [{"index": i, "reason": "EX0"} for i in range(len(entries))]}
    allowed = (
        "rule_id", "evidence_id", "scope", "version", "role", "scene", "conditions",
        "condition", "facts", "mechanism", "exception", "exceptions", "limitations",
        "limitation", "advice", "text", "risk", "stop", "status", "candidate",
        "candidates", "reference", "references", "comparison", "applies",
        "counterexample", "counterexamples", "title", "statement", "source",
        "next_step", "stop_condition", "anomaly_status",
    )
    for index, value in enumerate(entries):
        if isinstance(value, dict):
            item = _select(value, allowed)
        elif isinstance(value, str):
            item = {"text": value}
        else:
            dropped.append({"index": index, "reason": "wrong_type"})
            continue
        _reject_private(item)
        if not item:
            dropped.append({"index": index, "reason": "no_visible_fields"})
        elif len(chosen) >= 4:
            dropped.append({"index": index, "reason": "item_cap"})
        elif len(canonical_json({"knowledge": chosen + [item]}).encode("utf-8")) > 800:
            dropped.append({"index": index, "reason": "knowledge_cap"})
        else:
            chosen.append(item)
    return chosen, {
        "meter": "utf8_bytes_proxy", "items": len(chosen),
        "bound": len(canonical_json({"knowledge": chosen}).encode("utf-8")) if chosen else 0,
        "excluded": dropped,
        "retrieval_decisions": deepcopy(raw.get("decisions", [])) if isinstance(raw, dict) else [],
    }


def compose(case: Mapping[str, Any], mode: str, context: Mapping[str, Any]) -> dict[str, Any]:
    """Construct a new model-visible request from allowlisted EX fields.

    context may contain arm, top_key, answer_context, knowledge, history,
    assumed_key, and a public short follow-up. The blind entry accepts only the
    W2 blinded question, never the disclosure context or true-key mapping.
    """
    if mode not in MODES:
        raise ValueError("unknown_mode")
    arm = context.get("arm", "EX0")
    if arm not in ARMS:
        raise ValueError("unknown_arm")
    blind = mode == "blind"
    public, keys = _public(case, blind=blind)
    if blind and any(k not in {"arm", "knowledge"} for k in context):
        raise ValueError("blind_context_leak")
    knowledge, knowledge_ledger = _knowledge(context.get("knowledge"), arm)
    if blind:
        _reject_private(knowledge, blind=True)
        if knowledge:
            # Knowledge may contain canonical references, but must come from W5's
            # independently filtered pool. Do not accept raw answer-context objects.
            if not isinstance(context.get("knowledge"), dict):
                raise ValueError("blind_knowledge_requires_filtered_pool")
    payload: dict[str, Any] = {"case": public}
    messages = []
    hypothesis = None
    top_key = None
    if not blind:
        ranking = context.get("answer_context") or {}
        top_key = context.get("top_key", ranking.get("top_key"))
        if top_key not in keys:
            raise ValueError("missing_or_illegal_teacher_top")
        payload["original_choice"] = top_key
        if ranking:
            order = ranking.get("ordered_keys", [])
            if not isinstance(order, list) or any(k not in keys for k in order):
                raise ValueError("bad_answer_context_order")
            comparisons = []
            for item in ranking.get("comparisons", []):
                if item.get("action_key") in keys:
                    comparisons.append(_select(item, (
                        "action_key", "label", "rank", "relation_to_top",
                        "relation_to_reference", "reference_key",
                    )))
            allowed = ranking.get("allowed_keys", keys)
            if not isinstance(allowed, list) or top_key not in allowed or any(
                key not in keys for key in allowed
            ):
                raise ValueError("bad_allowed_keys")
            payload["allowed_comparisons"] = {
                "order": order, "comparisons": comparisons,
                "allowed_keys": allowed,
                "excluded_keys": [key for key in keys if key not in allowed],
            }
            keys = allowed
        history = context.get("history") or []
        if not isinstance(history, list):
            raise ValueError("bad_history")
        # Same screen and arm only. A switch drops stale history/hypothesis,
        # rather than letting the new screen inherit the old selection.
        for prior in history[-6:]:
            if prior.get("case_id") != public["case_id"] or prior.get("arm") != arm:
                continue
            if prior.get("mode") == "blind" or not isinstance(prior.get("text"), str):
                continue
            messages.extend([
                {"role": "user", "content": TEXTS.get(prior.get("mode"), TEXTS["quick"])},
                {"role": "assistant", "content": prior["text"]},
            ])
        assumed = context.get("assumed_key")
        if assumed is not None:
            if context.get("assumption_case_id") != public["case_id"]:
                assumed = None
            elif assumed not in keys:
                raise ValueError("illegal_alternative")
        if mode == "alternative":
            if assumed is None:
                raise ValueError("missing_current_alternative")
            hypothesis = assumed
        elif assumed is not None and mode != "streamer":
            hypothesis = assumed
        if hypothesis is not None:
            payload["hypothetical_choice"] = hypothesis
        if mode == "streamer":
            # Only explicit matching actual operation, not a generic lesson.
            record = context.get("streamer_record")
            matched = (
                isinstance(record, dict)
                and record.get("case_id") == public["case_id"]
                and record.get("game_build") == public.get("game_build")
                and record.get("game_build") is not None
                and record.get("actual_choice") in keys
                and set(record.get("visible_keys", [])) == set(keys)
                and record.get("same_screen_verified") is True
                and record.get("evidence_id")
            )
            payload["streamer_record"] = _select(record, (
                "actual_choice", "evidence_id", "actor", "source", "game_build",
            )) if matched else None
            if matched:
                _reject_private(payload["streamer_record"])
    if knowledge:
        payload["knowledge"] = knowledge
    prompt = BLIND_PROMPT if blind else PROMPT + JSON_FORMAT
    question_text = TEXTS[mode]
    if mode == "alternative" and hypothesis is not None:
        name = next((a.get("label", hypothesis) for a in public["actions"]
                     if a.get("action_key") == hypothesis), hypothesis)
        question_text = f"我拿了{name}，第一张抓什么？何时止损或改线？"
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": canonical_json(payload)},
        *messages,
        {"role": "user", "content": question_text},
    ]
    return {
        "schema": "ex.request/1", "case_id": public["case_id"], "arm": arm, "mode": mode,
        "messages": messages, "visible_keys": keys, "top_key": top_key,
        "hypothesis": hypothesis, "knowledge": knowledge, "knowledge_ledger": knowledge_ledger,
    }
