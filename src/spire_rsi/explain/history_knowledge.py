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
        return "unknown", {}
    observed = case.get("game_build")
    if observed is not None and str(observed).lstrip("v") != build.lstrip("v"):
        return "mismatch", {}
    if not observed:
        status = "conditional"  # Never upgrade merely because an adapter supplied "matched".
    entries = ref.get("entries") or []
    # Printed-text summaries below have only been reviewed against the named
    # reference. Other catalogs can still supply structural arithmetic.
    if build.lstrip("v") != "0.115.0":
        return status, {}
    return status, {
        (e["canonical_id"], e.get("level")): e for e in entries if isinstance(e, Mapping)
        and isinstance(e.get("canonical_id"), str) and e.get("status") == "reference_text"
        and isinstance(e.get("rule"), str) and e["rule"].strip()
    }


def _rule(case, refids, previews=()):
    ids, acts = _visible_sources(case)
    scene = case.get("scene")
    deck = case.get("deck", {}).get("counts", [])
    relics = {r.get("canonical_id") for r in (case.get("inventory") or {}).get("relics", [])}

    def has(keys):
        return set(keys) <= ids

    def printed(keys):
        return all(any(a.get("source") == k and (k, a.get("upgrade")) in refids for a in acts)
                   for k in keys)

    def rule(k, level, *parts, cost=None):
        row = refids.get((k, level), {})
        return bool(row) and (cost is None or row.get("reference_cost") == cost) and all(
            part in row["rule"] for part in parts
        )

    def owns(k, level=None):
        return any(c.get("canonical_id") == k and (level is None or c.get("upgrade") == level)
                   and c.get("quantity", 0) > 0 for c in deck)

    def note(key, topics, condition, fact, exception, next_step, stop):
        item = _manual(key, list(topics), condition, fact, exception, next_step, stop)
        item["match_any"] = False
        # Both arms already see the qualified catalog reference.
        item.pop("limitations", None)
        return item

    if scene == "EVENT" and has(OPENING):
        count = _deck_count(case, "card:STRIKE_IRONCLAD")
        if count is None or count[0] < 1:
            return None, "verified_strike_copy_missing"
        combo = (printed(OPENING) and rule("card:NEOWS_FURY", 0, "10点伤害", "弃牌", cost=1)
                 and rule("card:STRIKE_IRONCLAD", 0, "6点伤害", cost=1))
        return note(
            "opening-curves", OPENING, "先比较第一次硬战前各奖励能兑现什么。",
            "3费打击→涅奥之怒回收打击→再打击，共22伤；低费防御也可回收重打。"
            if combo else "即时输出要看回合余费、弃牌中是否有值得重打的牌。",
            "探寻先占一次抽牌，须沿同一路走满4个问号才变富足；绕路会少拿战斗牌奖。"
            if rule("card:DOWSING", 0, "4个", "富足") else
            "任务看同一路上的可达房间，沿路还要承受战损。",
            "香盒能把升级提前到下次营火前；若只有低价值目标，这次增益就小。"
            if printed(OPENING) else "先看可升级目标和路线，再比立即补强与延迟收益。",
            "赶问号若会错过硬战前补强就改线；缺图不拼路径。",
        ), None

    if scene == "REST" and has(CAMP):
        player = case.get("player") or {}
        hp, maximum = player.get("hp"), player.get("max_hp")
        if type(hp) is not int or type(maximum) is not int or not 0 <= hp <= maximum:
            return None, "verified_hp_missing"
        sustain = (
            {"relic:BURNING_BLOOD", "relic:MEAT_ON_THE_BONE"} <= relics
            and rule("relic:BURNING_BLOOD", None, "6点生命")
            and rule("relic:MEAT_ON_THE_BONE", None, "50%", "12点生命")
        )
        preview = {r.get("canonical_id"): r.get("after_rule") or "" for r in previews
                   if r.get("status") == "catalog_preview_not_observed_target"}
        gains = (refids and owns("card:NEOWS_FURY", 0) and owns("card:BATTLE_TRANCE", 0)
                 and "14点伤害" in preview.get("card:NEOWS_FURY", "")
                 and "3张牌" in preview.get("card:NEOWS_FURY", "")
                 and "4张牌" in preview.get("card:BATTLE_TRANCE", ""))
        extra = (
            {"relic:KUSARIGAMA", "relic:CLOAK_CLASP"} <= relics
            and rule("relic:KUSARIGAMA", None, "3张攻击", "6点伤害")
            and rule("relic:CLOAK_CLASP", None, "每有一张手牌", "1点格挡")
        )
        return note(
            "camp-horizon", CAMP, "把下一战致死风险与之后多场战斗的提速分开算。",
            f"{hp}/{maximum}血休息可能溢出；燃烧之血战后回6，带骨肉结算时不高于半血"
            "才再回12，并非每战稳回18。" if sustain else
            "接近满血时，休息一次的价值取决于下场危险，而升级能跨多战生效。",
            "战后回复救不了战中暴毙；缺药或难挡爆发时，休息可换即时容错。",
            "核对锻造目标：怒升到14伤并回收至多3张，战斗专注多抽1；"
            "比较能否提前击杀或及时摸到格挡。" if gains else
            "核对锻造目标的省费、抽牌或输出差值，再估精英前能否兑现。",
            "若能连出三攻，锁镰再打6；用不完的回手牌还能借斗篷扣挡伤。" if extra else
            "不能把图鉴升级预览当作已选目标。",
        ), None

    if scene != "CARD_REWARD" or not any(a.get("verb") == "SKIP" for a in acts):
        return None, "no_applicable_public_condition"

    if has(RECOVERY):
        count = _deck_count(case, "card:NEOWS_FURY")
        if count is None:
            return None, "verified_deck_missing"
        bash = owns("card:BASH", 0) and rule("card:BASH", 0, "易伤", cost=2)
        direct = (rule(RECOVERY[0], 0, "8点格挡", "抽1", cost=1)
                  and rule(RECOVERY[1], 0, "4点格挡", "易伤", "50%", cost=1))
        return note(
            "block-timing", RECOVERY, "按敌方进攻回合和能量窗口比防守。",
            "耸肩1费8挡抽1；巨像4挡，易伤敌人当回合伤害减半。" if direct else
            "先分清直接格挡与必须依赖敌方状态的减伤。",
            "3费先打2费痛击只余1费：巨像须与来伤对齐；若已挂易伤且敌人将重击，减伤随来伤放大。"
            if bash and direct else "先挂状态耗费过高时，条件减伤可能错过来伤回合。",
            "燃烧契约要交燃料、不能直接挡伤；跳过保循环但不补防。"
            if rule(RECOVERY[2], 0, "消耗1张", "抽2") else "对照本轮能否支付、抽到并及时使用。",
            "涅奥之怒可回收两者，不是两者排序的区别。" if count[0] and
            rule("card:NEOWS_FURY", 0, "弃牌") else "别把以后可能抽到的配合算成本轮已生效。",
        ), None

    if has(VULNERABLE):
        count = _deck_count(case, "card:TREMBLE")
        if count is None:
            return None, "verified_deck_missing"
        engine = (
            "relic:PAPER_PHROG" in relics and owns("card:BULLY", 0)
            and rule("relic:PAPER_PHROG", None, "75%", "50%")
            and rule("card:BULLY", 0, "每有一层易伤", "2点伤害")
        )
        offers = [a for a in acts if a.get("source") == "card:TREMBLE"]
        upgraded = (len(offers) == 1 and offers[0].get("upgrade") == 1
                    and rule("card:TREMBLE", 1, "4层易伤", cost=1))
        return note(
            "vulnerable-payoffs", VULNERABLE, f"{count[1]}张牌要兼顾易伤覆盖与当回合兑现。",
            "纸蛙把易伤增伤从50%提到75%；敌人身上每层易伤还给欺凌加2伤，续层兼顾爆发。"
            if engine else
            "同名普卡和升级版分开看；易伤收益取决于输出能否接上。",
            "战栗+用1费挂4层，提高厚牌组摸到易伤源的机会；当回合还要留费进攻。"
            if upgraded else "多一张易伤源会占一次抽牌；已有覆盖不等于叠层无益。",
            "已有与我一战+；再拿2费版能加力，也给敌人力量。劫掠抽到非攻击即停。"
            if owns("card:FIGHT_ME", 1) and printed(VULNERABLE) else
            "比较高费进攻与抽牌窗口，不能假定会连续抽到攻击牌。",
            "若敌人来伤使挂易伤后打不出攻击，跳过可保防御循环。",
        ), None

    if has(AUTOPLAY):
        topics = AUTOPLAY
        count = _deck_count(case, "card:HAVOC")
        if count is None:
            return None, "verified_deck_missing"
        copies, total = count
        fact = (f"已有破灭{copies}张（含各升级状态）；再拿则{copies+1}/{total+1}，"
                f"跳过为{copies}/{total}。这是牌组占比，不是起手率。")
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
        basics = sum((_deck_count(case, k) or (0,))[0]
                     for k in ("card:STRIKE_IRONCLAD", "card:DEFEND_IRONCLAD"))
        post = (case.get("scene_context") or {}).get("reward_stage") == "post_boss_reward"
        attack_def = owns("card:INFLAME", 1) and owns("card:FOOTWORK", 1)
        bag = ("relic:BAG_OF_MARBLES" in relics
               and rule("relic:BAG_OF_MARBLES", None, "战斗开始", "易伤"))
        puzzle = ("relic:CENTENNIAL_PUZZLE" in relics
                  and rule("relic:CENTENNIAL_PUZZLE", None, "第一次损失生命"))
        kinds = (printed(EXHAUST) and rule("card:STOKE", 0, "消耗所有手牌", "随机牌", cost=1)
                 and rule("card:DOMINATE", 0, "每有一层易伤", "力量")
                 and rule("card:BRAND", 0, "失去1点生命", "消耗1张", cost=0))
        return note(
            "hand-quality", EXHAUST, "Boss已击败，过幕回复后看下幕多敌压力。" if post else
            "区分这张永久奖励与手中当回合可出的牌。",
            f"燃烧+和灵动步法+已有；基础攻防{basics}/{count[1]}。添柴1费整手消耗换随机牌，"
            "先打要保留的能力或格挡。" if kinds and attack_def else
            "比较能否先支付关键手牌；选牌要补接下来几场战斗的缺口。",
            "弹珠袋只在开场挂易伤；主宰要更多层数才换来更多力量。" if bag and kinds else
            "敌人状态不明时，不把条件收益直接算作常驻输出。",
            "烙印0费失血消耗1张、加力量；若是本战首次失血，还能触发百年积木。"
            if puzzle and kinds else "能否承受生命代价与能否支付费用是两回事。",
            "缺群防时随机换牌未必挡得住；跳过保留配合，但不改善基础牌手感。",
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
    item, reason = _rule(case, refids, (reference or {}).get("upgrade_previews", []))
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
        approach="conditional_mechanism_and_strategy_tradeoff",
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
