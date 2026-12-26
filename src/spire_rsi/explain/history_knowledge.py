"""Historical EX-S mechanism notes, sourced only from the visible case.

Build a condition, counterexample, and practical next step without reading a
teacher or a future screen. A candidate catalog is NOT a historical game build.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from .knowledge import _manual, _restricted, retrieve

OPENING = ("relic:NEOWS_TORMENT", "relic:DOWSING_ROD", "relic:POMANDER")
RECOVERY = ("card:SHRUG_IT_OFF", "card:COLOSSUS", "card:BURNING_PACT")
CAMP = ("option:SMITH", "option:HEAL")
EXHAUST = ("card:STOKE", "card:DOMINATE", "card:BRAND")
VULNERABLE = ("card:TREMBLE", "card:FIGHT_ME", "card:PILLAGE")
AUTOPLAY = ("card:HAVOC", "card:JUGGLING", "card:HOWL_FROM_BEYOND")


def _visible_sources(case):
    acts = case.get("actions") or []
    if not isinstance(acts, list):
        raise ValueError("actions must be a list")
    rows = [a for a in acts if isinstance(a, Mapping) and a.get("legal") is True]
    # Exact typed identities only; do not derive a card from label, row or score.
    return {a["source"] for a in rows if isinstance(a.get("source"), str)}, rows


def _deck_count(case, key):
    deck = case.get("deck") or {}
    counts = deck.get("counts")
    if (
        deck.get("status") != "complete" or not isinstance(counts, list)
        or not counts or any(not isinstance(c, Mapping) or type(c.get("quantity")) is not int
                             or c["quantity"] <= 0 for c in counts)
    ):
        return None
    total = sum(c["quantity"] for c in counts)
    if total != deck.get("total") or total != deck.get("observed_total"):
        return None
    return sum(c["quantity"] for c in counts if c.get("canonical_id") == key), total


def _reference(case, reference):
    ref = reference or {}
    status = ref.get("applicability", "unknown")
    build = ref.get("catalog_build")
    if status not in {"conditional", "matched"} or not isinstance(build, str) or not build:
        return "unknown", set()
    observed = case.get("game_build")
    if observed is not None and str(observed).lstrip("v") != build.lstrip("v"):
        return "mismatch", set()
    if not observed:
        status = "conditional"  # Never upgrade merely because an adapter supplied "matched".
    entries = ref.get("entries") or []
    # Printed-text summaries below have only been reviewed against the named
    # reference. Other catalogs can still supply structural arithmetic.
    if build.lstrip("v") != "0.115.0":
        return status, set()
    return status, {
        (e["canonical_id"], e.get("level")) for e in entries if isinstance(e, Mapping)
        and isinstance(e.get("canonical_id"), str) and e.get("status") == "reference_text"
        and isinstance(e.get("rule"), str) and e["rule"].strip()
    }


def _rule(case, refids):
    ids, acts = _visible_sources(case)
    scene = case.get("scene")
    has_skip = any(a.get("verb") == "SKIP" for a in acts)

    def has(keys):
        return set(keys) <= ids

    def printed(keys):
        return all(any(
            a.get("source") == key and (key, a.get("upgrade")) in refids for a in acts
        ) for key in keys)

    def note(key, topics, conditions, facts, exceptions, next_step, stop):
        item = _manual(key, list(topics), conditions, facts, exceptions, next_step, stop)
        item.update(match_any=False, limitations="只作条件推演，不代表本局实测归因。")
        return item

    if scene == "EVENT" and has(OPENING):
        count = _deck_count(case, "card:STRIKE_IRONCLAD")
        if count is None or count[0] < 1:
            return None, "verified_strike_copy_missing"
        text = f"牌组中有{count[0]}张打击，不保证起手有打击。"
        if printed(OPENING) and {
            ("card:NEOWS_FURY", 0), ("card:STRIKE_IRONCLAD", 0),
        } <= refids:
            text += "若打击1费6伤、涅奥之怒1费10伤可回收，3费打击→怒→打击为22伤、余0费。"
        return note(
            "conditional-opening-window", OPENING, "须有可用手牌、弃牌与余费。", text,
            "先打高费牌可能无法重打；不同支路的问号不能相加。",
            "升级看可选对象的差值；任务沿一条路核对兑现前硬战。",
            "缺地图或升级列表时不指定楼层、路线或升级目标。",
        ), None

    if scene == "REST" and has(CAMP):
        player = case.get("player") or {}
        hp, maximum = player.get("hp"), player.get("max_hp")
        if type(hp) is not int or type(maximum) is not int or not 0 <= hp <= maximum:
            return None, "verified_hp_missing"
        return note(
            "conditional-camp-window", CAMP, "本屏只在升级入口和休息之间取舍。",
            f"生命{hp}/{maximum}，若最大生命不变，回复生效上限为{maximum-hp}；不是实际治疗量。",
            "缺升级列表不能点名升级目标；缺图不能断定下个火堆可达。",
            "先估下一硬战战损，再核对可升级牌改善的是输出、格挡还是费用。",
            "若没有目标差值或药水不足以承受预期战损，只给条件分支。",
        ), None

    if scene != "CARD_REWARD" or not has_skip:
        return None, "no_applicable_public_condition"

    if has(RECOVERY):
        count = _deck_count(case, "card:NEOWS_FURY")
        if count is None:
            return None, "verified_deck_missing"
        text = f"牌组中涅奥之怒{count[0]}张；拥有回收手段不等于抽到后还能付费重打。"
        if printed(RECOVERY):
            text += "若牌面吻合，耸肩直接挡并抽，巨像额外减伤取决于敌人易伤。"
        return note(
            "conditional-defense-window", RECOVERY, "比较同回合的防御和余费。", text,
            "共同能被回收，不能据此排出两张防御牌先后。",
            "燃烧契约先算可消耗目标与启动费用；跳过保循环但不补当前缺口。",
            "缺敌方状态或来伤，不保证巨像条件收益。",
        ), None

    if has(VULNERABLE) or has(AUTOPLAY):
        vulnerable = has(VULNERABLE)
        topics = VULNERABLE if vulnerable else AUTOPLAY
        target = "card:TREMBLE" if vulnerable else "card:HAVOC"
        label = "战栗" if vulnerable else "破灭"
        count = _deck_count(case, target)
        if count is None:
            return None, "verified_deck_missing"
        copies, total = count
        fact = (
            f"已有{label}{copies}张（含各升级状态）；"
            f"再拿则{copies+1}/{total+1}，跳过为{copies}/{total}。"
        )
        fact += "这是牌组占比，不是起手率。"
        if vulnerable:
            offered = [a.get("upgrade") for a in acts if a.get("source") == target]
            levels = {
                c.get("upgrade") for c in case["deck"]["counts"]
                if c.get("canonical_id") == target
            }
            if offered == [1] and levels == {0}:
                fact += "本屏是升级牌，原有的是普通牌。"
            return note(
                "conditional-duplicate-vulnerable", topics,
                "同名牌按升级分列，再看新增的一张。", fact,
                "若同版效果吻合，易伤已有覆盖时再加易伤的收益会变小。"
                if printed(topics) else "同名普通牌和升级牌的效果未必一致。",
                "再比其余牌的费用与敌方增益；抽牌条件不明不预报收益。"
                if printed(topics) else "先比可支付费用与当前缺口，再决定是否稀释牌组。",
                "缺下场敌人或抽牌次序时，不把增益当作确定伤害。",
            ), None
        return note(
            "conditional-duplicate-autoplay", topics, "比较重复效果与当回合支付能力。", fact,
            "若牌面吻合，未知牌堆顶部就不能指定破灭会打哪张牌。"
            if printed(topics) else "同名不代表同升级；增加一张也需要一次抽牌。",
            "杂耍看第3张攻击能否打出；咆哮看高费启动与消耗时机。"
            if printed(topics) else "检查候选费用能否与当回合其他动作并存。",
            "若缺乏启动窗口，不把延迟触发算成本轮输出。",
        ), None

    if has(EXHAUST):
        count = _deck_count(case, "card:STOKE")
        if count is None:
            return None, "verified_deck_missing"
        copies, total = count
        fact = f"当前添柴{copies}张，拿后{copies+1}/{total+1}，跳过仍{copies}/{total}。"
        costs = {}
        for key in EXHAUST:
            values = {a.get("cost") for a in acts if a.get("source") == key}
            if len(values) == 1 and all(type(v) is int and v >= 0 for v in values):
                costs[key] = values.pop()
        if len(costs) == 3:
            fact += "添柴/主宰/烙印记录费用" + "/".join(str(costs[k]) for k in EXHAUST) + "。"
        if printed(EXHAUST):
            fact += "若牌面吻合，添柴换随机手牌、主宰依赖易伤、烙印付血消耗一张。"
        return note(
            "conditional-hand-exchange", EXHAUST, "这是永久抓牌；比较首轮支付与手牌质量。", fact,
            "随机换牌不保证得到格挡；零费不等于无生命代价。"
            if printed(EXHAUST) else "可支付费用不等于能承受其他代价。",
            "先看下一战需要保留哪张手牌、能否先打出，另核对血量余地。",
            "若本轮靠已握防御存活，不把可能换来的牌计为确定防御。",
        ), None

    return None, "no_applicable_public_condition"


def prepare(case: Mapping[str, Any], reference: Mapping[str, Any] | None, arm: str) -> dict:
    """Return a retrieval-compatible result plus auditable applicability.

    EX2 compares a visible arithmetic or opportunity-cost condition (not outcome
    evidence); a missing historical build never establishes same-version effects.
    """
    if arm not in {"EX0", "EX2-manual"}:
        raise ValueError("history study requires EX0 or EX2-manual")
    version_status, refids = _reference(case, reference)
    item, reason = _rule(case, refids)
    result = retrieve(case, [item] if item else [], {"arm": arm, "max_tokens": 800, "max_items": 4})
    if arm == "EX0":
        status = "baseline_zero_knowledge"
    else:
        status = "ready_public_conditions" if result["entries"] else "blocked"
    result.update(
        comparison_status=status,
        reasons=[reason] if reason else [] if result["entries"] or arm == "EX0"
        else [d["reason"] for d in result["decisions"]],
        version_status=version_status, same_version_confirmed=version_status == "matched",
        approach="verified_public_arithmetic_or_choice_condition",
        real_effect_status="not_run", teacher_consulted=False,
    )
    return result


def _payload(messages):
    if not isinstance(messages, list):
        raise ValueError("expected messages list")
    candidates = []
    for i, message in enumerate(messages):
        if not isinstance(message, Mapping) or message.get("role") != "user":
            continue
        content = message.get("content")
        if not isinstance(content, str):
            raise ValueError("expected text content")
        try:
            value = json.loads(content)
        except ValueError:
            continue
        if isinstance(value, dict) and isinstance(value.get("case"), dict):
            candidates.append((i, value))
    if len(candidates) != 1:
        raise ValueError("expected exactly one public case payload")
    return candidates[0]


def _bound(entries):
    wire = json.dumps({"knowledge": entries}, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)
    return len(wire.encode("utf8")) if entries else 0


_ALLOWED_NOTE = {
    "evidence_id", "evidence_ids", "scope", "conditions", "facts", "exceptions",
    "limitations", "next_step", "stop_condition",
}
_ANSWER_CUE = re.compile(
    r"(?:本题|本屏|原版|教师)(?:的)?(?:答案|首选|选择|排序|排名|推荐)(?:是|为|：|:|=)"
    r"|(?:top_key|ordered_keys|delta_logit|original_row|shadow_row)", re.I,
)


def audit_wire_pair(ex0_messages, ex2_messages, expected_entries):
    """Compare final wire content after all request-time projection and trimming.

    Previous actual replies may differ by arm. They are called out explicitly;
    unknown future replies cannot count as sent or verified in this check.
    """
    i0, p0 = _payload(ex0_messages)
    i2, p2 = _payload(ex2_messages)
    reasons = []
    k0, k2 = p0.pop("knowledge", []), p2.pop("knowledge", [])
    if k0:
        reasons.append("EX0_has_added_knowledge")
    if not isinstance(k2, list) or not k2:
        reasons.append("no_EX2_knowledge")
    elif len(k2) > 4 or _bound(k2) > 800:
        reasons.append("knowledge_budget")
    if k2 != expected_entries:
        reasons.append("wire_differs_from_retrieval")
    for entry in k2 if isinstance(k2, list) else []:
        if (not isinstance(entry, Mapping) or set(entry) - _ALLOWED_NOTE or _restricted(entry)
                or _ANSWER_CUE.search(json.dumps(entry, ensure_ascii=False))):
            reasons.append("private_or_answer_material")
            break
        if not all(
            entry.get(k)
            for k in ("facts", "conditions", "exceptions", "next_step", "stop_condition")
        ):
            reasons.append("unsafe_or_unusable_knowledge")
            break
    if p0 != p2:
        reasons.append("shared_public_input_differs")
    def rest(messages, index):
        return [m if m.get("role") != "assistant" else {"role": "assistant"}
                for i, m in enumerate(messages) if i != index]
    if i0 != i2 or rest(ex0_messages, i0) != rest(ex2_messages, i2):
        reasons.append("instructions_or_questions_differ")
    h0 = [m["content"] for m in ex0_messages if m.get("role") == "assistant"]
    h2 = [m["content"] for m in ex2_messages if m.get("role") == "assistant"]
    return {
        "status": "fail" if reasons else "pass", "reasons": reasons,
        "EX0_items": len(k0) if isinstance(k0, list) else None,
        "EX2_items": len(k2) if isinstance(k2, list) else None,
        "retrieved_ids": [e.get("evidence_id") for e in expected_entries],
        "wire_ids": [e.get("evidence_id") for e in k2 if isinstance(e, Mapping)]
        if isinstance(k2, list) else [],
        "wire_knowledge_utf8_upper_bound": _bound(k2) if isinstance(k2, list) else None,
        "prior_assistant_content_differs": h0 != h2, "semantic_effect": "unknown",
    }
