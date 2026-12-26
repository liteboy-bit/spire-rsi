"""Offline EX-S wire preparation for reviewed historical public screens.

Study metadata, teacher order, case/run identifiers and real action keys are never sent.
This module does not load credentials, contact a service or synthesize an answer.
"""

from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

from .questions import JSON_FORMAT, canonical_json
from .smoke import _parse

ARMS = ("EX0", "EX2-manual")
SLOT = "<PENDING_VALIDATED_QUICK_TEXT_SAME_SCREEN_AND_ARM>"
QUICK = "快评：结合本屏局势说明原推荐、主要代价和下一步；缺失条件不要补造。"
COMPARE = (
    "这些选项怎么取舍？比较每个合法选项的眼前收益、启动费用、稳定性、兑现和止损条件，"
    "说明选择之后怎么打。仅当本屏实际提供时才讨论跳过或离店。"
)
SYSTEM = (
    "你是铁甲战士的临场教练。SpireAdvisor 保留唯一默认决策权，保持给定首选，不代替玩家操作。"
    "用本屏事实把战力、代价、兑现时机、备选与下一步说清；追问逐项比较，不复读快评。"
    "未知地图、牌面、战损不补造；条件规则不能当作权重动机。使用本屏短号。"
    + JSON_FORMAT
)
GROUP_SCALARS = ("status", "reason")
ITEM_SCALARS = (
    "canonical_id",
    "label",
    "upgrade",
    "quantity",
    "level",
    "cost",
    "count",
    "usable",
    "upgradeable",
    "slot",
    "zone",
    "unit",
    "effect",
)
KB_FIELDS = {
    "evidence_id",
    "evidence_ids",
    "scope",
    "conditions",
    "facts",
    "exceptions",
    "limitations",
    "next_step",
    "stop_condition",
    "anomaly_status",
}


def digest(obj):
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def _scalars(obj, names):
    obj = obj or {}
    if not isinstance(obj, dict):
        raise ValueError("bad_public_object")
    out = {}
    for k in names:
        if k in obj:
            value = obj[k]
            if value is not None and type(value) not in (bool, str, float, int):
                raise ValueError(f"non_scalar_public_field:{k}")
            out[k] = value
    return out


def _item(obj):
    item = _scalars(obj, ITEM_SCALARS)
    if "modifiers" in obj:
        if not isinstance(obj["modifiers"], list) or not all(
            isinstance(x, str) for x in obj["modifiers"]
        ):
            raise ValueError("bad_modifiers")
        item["modifiers"] = list(obj["modifiers"])
    if "modifier_amounts" in obj:
        amounts = obj["modifier_amounts"]
        if isinstance(amounts, dict):
            amounts = [{"canonical_id": ident, "amount": n} for ident, n in amounts.items()]
        if not isinstance(amounts, list) or not all(
            isinstance(x, dict)
            and isinstance(x.get("canonical_id"), str)
            and type(x.get("amount")) is int
            for x in amounts
        ):
            raise ValueError("invalid_modifier_amount")
        item["modifier_amounts"] = [_scalars(x, ("canonical_id", "amount")) for x in amounts]
    if "modifier_levels" in obj:
        value = obj["modifier_levels"]
        if not isinstance(value, dict) or not all(
            isinstance(k, str) and type(v) is int for k, v in value.items()
        ):
            raise ValueError("bad_modifier_levels")
        item["modifier_levels"] = dict(value)
    return item


def _case_view(case, teacher):
    from .audit import compare

    audit = compare(case, teacher)
    if audit["status"] != "pass":
        raise ValueError("historical_teacher_audit_failed")
    allowed = set(audit["allowed_keys"])
    actions = [a for a in case["actions"] if a["action_key"] in allowed]
    # Give stable short labels without retaining teacher ranks, input order or logged row.
    actions.sort(
        key=lambda a: canonical_json(
            [
                a.get(k)
                for k in (
                    "verb",
                    "source",
                    "target",
                    "instance",
                    "target_instance",
                    "slot",
                    "upgrade",
                    "position",
                )
            ]
        )
    )
    inverse = {a["action_key"]: f"K{i:02}" for i, a in enumerate(actions, 1)}
    visible = []
    for a in actions:
        short = inverse[a["action_key"]]
        view = _scalars(
            a,
            (
                "verb",
                "source",
                "label",
                "legal",
                "slot",
                "upgrade",
                "cost",
                "restriction",
                "cost_reason",
            ),
        )
        view["action_key"] = short
        if a.get("target") is not None:
            t = a["target"]
            view["target"] = _scalars(t, ("canonical_id", "label")) if isinstance(t, dict) else t
        if a.get("position") is not None:
            pos = a["position"]
            if not isinstance(pos, list) or len(pos) != 2 or not all(type(i) is int for i in pos):
                raise ValueError("bad_public_position")
            view["position"] = list(pos)
        if a.get("instance") is not None:
            view["instance"] = "offer-" + short
        if (
            a.get("target_instance")
            or isinstance(a.get("target"), dict)
            and a["target"].get("instance")
        ):
            view["target_instance"] = "target-" + short
        visible.append(view)
    public = _scalars(case, ("scene", "role", "act", "floor", "ascension", "game_build"))
    public["actions"] = visible
    public["player"] = _scalars(
        case.get("player"), (*GROUP_SCALARS, "hp", "max_hp", "gold", "energy", "block")
    )
    deck = case.get("deck") or {}
    public["deck"] = _scalars(deck, (*GROUP_SCALARS, "total", "observed_total"))
    if "cards" in deck:
        public["deck"]["cards"] = [_item(c) for c in deck["cards"]]
    inv = case.get("inventory") or {}
    public["inventory"] = _scalars(inv, (*GROUP_SCALARS, "potion_capacity"))
    for k in ("relics", "potions"):
        if k in inv:
            public["inventory"][k] = [_item(c) for c in inv[k]]
    public["map"] = _scalars(case.get("map"), GROUP_SCALARS)
    if case.get("map", {}).get("nodes") or case.get("map", {}).get("edges"):
        raise ValueError("unsupported_historical_map_graph")
    public["selection"] = _scalars(
        case.get("selection"),
        (
            *GROUP_SCALARS,
            "subtype",
            "pile",
            "permanence",
            "energy",
            "hand_space",
            "min",
            "max",
            "selected",
            "incoming",
            "trigger",
            "intent",
        ),
    )
    public["links"] = _scalars(case.get("links"), GROUP_SCALARS)
    if "edges" in case.get("links", {}):
        public["links"]["edges"] = [
            _scalars(
                x,
                (
                    "source",
                    "relation",
                    "target",
                    "depth",
                    "label",
                    "cost",
                    "upgrade_delta",
                    "trigger",
                ),
            )
            for x in case["links"]["edges"]
        ]
    public["facts"] = [_scalars(f, ("metric", "value", "entity")) for f in case.get("facts", [])]
    public["missing"] = [_scalars(f, ("field", "reason")) for f in case.get("missing", [])]
    scene = case.get("scene_context")
    if scene:
        public["scene_context"] = _scalars(
            scene,
            (
                "room",
                "boss",
                "mode",
                "second_boss",
                "event",
                "ancient_event",
                "act_floor",
                "map_edges_status",
                "reward_stage",
                "reward_transition",
            ),
        )
        if "map_position" in scene:
            pos = scene["map_position"]
            if isinstance(pos, list) and all(type(k) is int for k in pos):
                public["scene_context"]["map_position"] = pos
            elif isinstance(pos, dict):
                public["scene_context"]["map_position"] = _scalars(pos, ("x", "y", "row", "col"))
    return public, inverse[audit["top_key"]], {v: k for k, v in inverse.items()}


def _reference(reference):
    if not reference:
        return {"applicability": "unknown", "reason": "catalog_not_provided", "entries": []}
    r = _scalars(reference, ("catalog_build", "applicability", "reason"))
    if r.get("applicability") not in ("matched", "conditional", "unknown"):
        raise ValueError("invalid_reference_applicability")
    r["entries"] = [
        _scalars(e, ("canonical_id", "label", "level", "rule", "status", "reference_cost"))
        for e in reference.get("entries", [])
    ]
    r["links"] = [_scalars(e, ("source", "relation", "target")) for e in reference.get("links", [])]
    if "upgrade_previews" in reference:
        r["upgrade_previews"] = [
            _scalars(
                e,
                (
                    "canonical_id",
                    "from_level",
                    "to_level",
                    "after_rule",
                    "after_reference_cost",
                    "status",
                ),
            )
            for e in reference["upgrade_previews"]
        ]
    return r


def _knowledge(kb):
    entries = kb.get("entries")
    if not isinstance(entries, list) or len(entries) > 4:
        raise ValueError("invalid_retrieved_entries")
    for e in entries:
        if not isinstance(e, dict) or e.keys() - KB_FIELDS:
            raise ValueError("nonpublic_knowledge_field")
    size = len(canonical_json({"knowledge": entries}).encode()) if entries else 0
    if size > 800:
        raise ValueError("knowledge_wire_budget_exceeded")
    return deepcopy(entries), size


def _messages(public, top, ref, knowledge, mode):
    from .history_groups import audit_wire

    user = {"case": public, "original_choice": top, "mechanics_reference": ref}
    if knowledge:
        user["knowledge"] = knowledge
    msgs = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": canonical_json(user)},
        {"role": "user", "content": QUICK},
    ]
    if mode == "compare":
        msgs.extend([{"role": "assistant", "content": SLOT}, {"role": "user", "content": COMPARE}])
    if audit_wire(msgs)["status"] != "pass":
        raise ValueError("wire_privacy_audit_failed")
    return msgs


def wire_bytes(payload):
    # Compact UTF-8 encoding used by httpx for its json= argument.
    return json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def gateway_endpoint(raw):
    u = urlsplit(raw or "")
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("explicit_https_gateway_required")
    uri = raw.rstrip("/")
    return uri if uri.endswith("/chat/completions") else uri + "/chat/completions"


def build_plan(
    items,
    *,
    model,
    reasoning_effort="xhigh",
    max_output_tokens=8192,
    retries=0,
    temperature=0.0,
    timeout_seconds=180,
    input_per_million=None,
    output_per_million=None,
    currency=None,
    scope="primary",
    expected_model=None,
    endpoint=None,
):
    """Prepare reviewed bodies; prices are operator inputs, never assumed or fetched."""
    items = list(items)
    limits = (3, 5) if scope == "primary" else (1, 2) if scope == "linked_diagnostic" else None
    if not limits or not limits[0] <= len(items) <= limits[1]:
        raise ValueError("invalid_study_size_or_scope")
    if len({i["group_id"] for i in items}) != len(items) or any(not i["group_id"] for i in items):
        raise ValueError("duplicate_or_missing_group")
    if len({i["case"]["case_id"] for i in items}) != len(items):
        raise ValueError("duplicate_case")
    if not model or not isinstance(model, str) or type(retries) is not int or retries not in (0, 1):
        raise ValueError("invalid_model_or_retry_limit")
    if type(max_output_tokens) is not int or max_output_tokens < 1 or max_output_tokens > 65536:
        raise ValueError("invalid_output_cap")
    if not math.isfinite(temperature) or not 0 <= temperature <= 2 or timeout_seconds <= 0:
        raise ValueError("invalid_parameters")
    if (input_per_million is None) != (output_per_million is None):
        raise ValueError("both_prices_required")
    if input_per_million is not None and (
        not currency
        or any(not math.isfinite(p) or p < 0 for p in (input_per_million, output_per_million))
    ):
        raise ValueError("invalid_prices")
    requests, cases, diffs = [], [], []
    for ix, item in enumerate(items, 1):
        case, teacher = item["case"], item["teacher"]
        if teacher.get("case_id") != case["case_id"] or item.get("split", "dev") != "dev":
            raise ValueError("unmatched_development_case")
        if (
            teacher.get("source") != "historical_decision_v2"
            or teacher.get("top_confirmed") is not True
            or teacher.get("layer") != "advisor"
        ):
            raise ValueError("confirmed_historical_teacher_required")
        public, top, keys = _case_view(case, teacher)
        ref = _reference(item["reference"])
        if ref["applicability"] == "matched" and not case.get("game_build"):
            raise ValueError("unverified_build_cannot_be_matched")
        kb = item["knowledge"]
        entries, size = _knowledge(kb)
        prefix = f"Q{ix:02}"
        cases.append(
            {
                "case_id": case["case_id"],
                "group_id": item["group_id"],
                "short_map": keys,
                "question_code": prefix,
                "original_choice": top,
                "reference_applicability": ref["applicability"],
                "missing": public["missing"],
                "knowledge_status": kb.get("comparison_status"),
                "entries": entries,
                "knowledge_reasons": kb.get("reasons", []),
                "retrieval": kb.get("decisions"),
            }
        )
        by_mode = {}
        for arm in ARMS:
            for mode in ("quick", "compare"):
                request_id = f"{prefix}:{arm}:{mode}"
                msgs = _messages(public, top, ref, entries if arm == "EX2-manual" else [], mode)
                body = {
                    "model": model,
                    "messages": msgs,
                    "temperature": temperature,
                    "max_tokens": max_output_tokens,
                }
                if reasoning_effort:
                    body["reasoning_effort"] = reasoning_effort
                history_cap = 16_384 if mode == "compare" else 0
                static = len(wire_bytes(body))
                # The dynamic string is JSON-escaped: cap its serialized bytes at admission.
                upper = static + history_cap + 256
                requests.append(
                    {
                        "request_id": request_id,
                        "question_code": prefix,
                        "arm": arm,
                        "mode": mode,
                        "original_choice": top,
                        "legal_keys": list(keys),
                        "depends_on": f"{prefix}:{arm}:quick" if history_cap else None,
                        "status": "template_pending_real_quick"
                        if history_cap
                        else "ready_not_sent",
                        "body": body,
                        "body_digest": digest(body),
                        "serialized_body_bytes": static,
                        "history_wire_cap": history_cap,
                        "input_envelope": upper,
                        "output_cap": max_output_tokens,
                        "knowledge_items": len(entries) if arm == "EX2-manual" else 0,
                        "knowledge_wire_bytes": size if arm == "EX2-manual" else 0,
                    }
                )
                by_mode[arm, mode] = msgs
        from .history_knowledge import audit_wire_pair

        for mode in ("quick", "compare"):
            pair = audit_wire_pair(by_mode["EX0", mode], by_mode["EX2-manual", mode], entries)
            diffs.append({"question_code": prefix, "mode": mode, "audit": pair})
    extra = retries + 1
    upper_in = sum(r["input_envelope"] for r in requests) * extra
    upper_out = len(requests) * max_output_tokens * extra
    plan = {
        "schema": "ex.real_study_plan/1",
        "scope": scope,
        "cases": cases,
        "requests": requests,
        "arm_diffs": diffs,
        "source": "reviewed_historical_development",
        "provider": {
            "endpoint": gateway_endpoint(endpoint) if endpoint else None,
            "model": model,
            "expected_response_model": expected_model or model,
            "reasoning_effort": reasoning_effort,
            "temperature": temperature,
            "max_tokens": max_output_tokens,
            "timeout_seconds": timeout_seconds,
            "max_retries": retries,
            "judge_requests": 0,
        },
        "budget": {
            "logical_turns": len(requests),
            "max_requests": len(requests) * extra,
            "first_attempt_input_envelope": upper_in // extra,
            "first_attempt_output_cap": upper_out // extra,
            "max_input_envelope": upper_in,
            "max_output_cap": upper_out,
            "total_token_envelope": upper_in + upper_out,
            "input_per_million": input_per_million,
            "output_per_million": output_per_million,
            "currency": currency,
            "cost_envelope": None
            if input_per_million is None
            else (upper_in * input_per_million + upper_out * output_per_million) / 1e6,
            "meter": "UTF-8 wire bytes + 256 framing + JSON-escaped history byte cap; "
            "planning envelope, NOT provider usage or a certified tokenizer limit",
        },
        "real_requests": 0,
        "real_answers": 0,
        "actual_spend": 0,
        "dynamic_history_note": "Only same-screen, same-arm validated quick text may replace slot; "
        "if over its byte cap the follow-up is refused, never fabricated.",
    }
    plan["plan_digest"] = digest(plan)
    return plan


def verify_plan(plan):
    if plan.get("schema") != "ex.real_study_plan/1" or plan.get("plan_digest") != digest(
        {k: v for k, v in plan.items() if k != "plan_digest"}
    ):
        raise ValueError("plan_digest_mismatch")


def save_plan(plan, output_dir):
    verify_plan(plan)
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise FileExistsError("output_dir_not_empty")
    for sub in ["restricted", "reports", "metrics"]:
        (root / sub).mkdir()
    (root / "restricted/wire-plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf8"
    )
    with (root / "restricted/requests-before-send.jsonl").open("x", encoding="utf8") as f:
        for r in plan["requests"]:
            f.write(canonical_json(r) + "\n")
    with (root / "reports/wire-requests.md").open("x", encoding="utf8") as f:
        f.write(
            "# EX-S 预发送请求（未发送）\n\n"
            "快评正文可直接核查；逐项追问的唯一动态槽须填同题同组真实首答。"
            "以下不含任何模型答复。\n\n"
        )
        for r in plan["requests"]:
            f.write(f"## {r['request_id']} · {r['status']}\n\n")
            f.write("    " + wire_bytes(r["body"]).decode() + "\n\n")
    for name, obj in [("budget", plan["budget"]), ("arm-differences", plan["arm_diffs"])]:
        (root / f"metrics/{name}.json").write_text(
            json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8"
        )
    return {"plan_digest": plan["plan_digest"], **plan["budget"], "real_requests": 0}


def materialize(row, prior):
    body = deepcopy(row["body"])
    if row["mode"] == "compare":
        if not prior or prior["request_id"] != row["depends_on"] or not prior.get("text"):
            raise ValueError("same_arm_quick_answer_required")
        text = prior["text"]
        if len(wire_bytes(text)) > row["history_wire_cap"]:
            raise ValueError("history_exceeds_reviewed_bound")
        if body["messages"][-2] != {"role": "assistant", "content": SLOT}:
            raise ValueError("history_template_changed")
        body["messages"][-2]["content"] = text
    from .history_groups import audit_wire

    if audit_wire(body["messages"])["status"] != "pass":
        raise ValueError("materialized_wire_privacy_failed")
    return body


def parse_answer(text, row):
    parsed = _parse(text, {"top_key": row["original_choice"]})
    seen = []
    for comp in parsed["comparisons"]:
        if not isinstance(comp, dict) or comp.get("action_key") not in row["legal_keys"]:
            raise ValueError("bad_comparison_key")
        seen.append(comp["action_key"])
    if len(set(seen)) != len(seen):
        raise ValueError("duplicate_comparison")
    if row["mode"] == "compare" and set(seen) != set(row["legal_keys"]):
        raise ValueError("incomplete_comparisons")
    return parsed


def execute(plan, approval, config, output_dir, *, transport=None):
    """Explicit real-provider gate. No credentials are read during preflight."""
    from .real_provider import execute as execute_approved

    return execute_approved(plan, approval, config, output_dir, transport=transport)
