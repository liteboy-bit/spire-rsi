"""Public Ironclad conditions. No evaluation identifiers, scores or replay lookup."""

import re

from .knowledge import grade_anomaly

TAGS = {
    "vulnerable": {"BASH", "TREMBLE", "UPPERCUT", "THUNDERCLAP", "SHOCKWAVE"},
    "cheap_vulnerable": {"TREMBLE", "TAUNT", "THUNDERCLAP"},
    "payoff": {"BULLY", "COLOSSUS", "PAPER_PHROG"},
    "exhaust": {"HAVOC", "CINDER", "BRAND", "SECOND_WIND", "STOKE", "TRUE_GRIT", "BURNING_PACT"},
    "engine": {"DARK_EMBRACE", "ASHEN_STRIKE", "FEEL_NO_PAIN"},
    "growth": {"DEMON_FORM", "BARRICADE", "CORRUPTION"},
    "wall": {"STONE_ARMOR", "METALLICIZE", "IMPERVIOUS", "SHRUG_IT_OFF"},
    "sustain": {"BURNING_BLOOD", "MEAT_ON_THE_BONE", "BLACK_BLOOD"},
    "camp": {"STONE_HUMIDIFIER", "REGAL_PILLOW", "TINY_MAILBOX", "PEACE_PIPE", "SHOVEL", "GIRYA"},
    "boss_heal": {"PANTOGRAPH"},
    "self_hp": {
        "SPITE",
        "BLOODLETTING",
        "OFFERING",
        "BRAND",
        "HEMORRHAGE",
        "HEMOKINESIS",
        "RUPTURE",
        "COMBUST",
        "BRUTALITY",
    },
    "strength": {
        "INFLAME",
        "SPOT_WEAKNESS",
        "DEMON_FORM",
        "DOMINATE",
        "LIMIT_BREAK",
        "FLEX",
        "RED_SKULL",
        "VAJRA",
        "STRENGTH_POTION",
    },
    "multi_hit": {
        "SWORD_BOOMERANG",
        "PUMMEL",
        "TWIN_STRIKE",
        "WHIRLWIND",
        "SPITE",
        "POMMEL_STRIKE",
    },
    "buff": {"DEXTERITY_POTION", "STRENGTH_POTION", "HEART_OF_IRON"},
    "once": {"DROPLET_OF_PRECOGNITION", "ATTACK_POTION", "SKILL_POTION", "COLORLESS_POTION"},
}

# Encounter IDs and A8+ HP from the 0.115.0 catalog. Tactical checks are hypotheses.
BOSSES = {
    "WATERFALL_GIANT_BOSS": "瀑布巨兽250血，防虚弱期间的伤害缺口和压力炮。",
    "VANTOM_BOSS": "墨影幻灵183血，评估准备期爆发与随后格挡。",
    "LAGAVULIN_MATRIARCH_BOSS": "族母沉睡时可铺能力，醒后要接连续攻击。",
    "THE_KIN_BOSS": "同族小队要比较集火减员和群伤。",
    "CEREMONIAL_BEAST_BOSS": "仪式兽前检查单体输出与防守轮换。",
    "SOUL_FYSH_BOSS": "灵魂异鱼前检查单体爆发与续航。",
    "THE_INSATIABLE_BOSS": "无厌沙虫341血，防状态污染、多段和重击。",
    "KNOWLEDGE_DEMON_BOSS": "知识恶魔399血，检查长局输出与持续防守。",
    "KAISER_CRAB_BOSS": "帝皇蟹要比较双目标集火与群伤。",
    "AEONGLASS_BOSS": "永世沙漏535血，检查成长速度与持续防线。",
    "QUEEN_BOSS": "女王战需兼顾转火与重击防线。",
    "TEST_SUBJECT_BOSS": "实验体分阶段，保留应付多次爪击的防线。",
}
ACTS = {
    1: "首幕先补前两轮爆发，群敌需减员，遇到骇鳗等精英时需多轮格挡。",
    2: "二幕精英如千足虫、蜂群术士，检查群伤、转火与多段防线。",
    3: "三幕骑士团伙考验集火，双首领要留长局成长与续航。",
}
RULES = {
    "L0.buff": "力量、敏捷等整战增益若确定本战用就尽早兑现，先权衡本战损血与留给精英或首领的价值。",
    "L0.once": "一次性功能药可缓解近期硬战，抓牌时别当成每战稳定能力。",
    "L0.heal": "过幕回复不能提前算。燃烧之血战后回6，带骨肉仅战后触发时血量≤一半才回12，须已持有。",
    "L0.route": "问号只算同一路，不叠加分支上限。边未知时分条件讨论。",
    "L0.unknown": "未见路线、升级预览或触发条件时明说缺项，勿给确定收益。",
    "L2.first": "有易伤收益时，首张低费易伤源提高及时触发率，比较它和直接补攻防。",
    "L2.repeat": "已有低费易伤源，重复拿会挤占抽牌。厚牌组或按层获益时再看覆盖率。",
    "L2.source": "低费易伤源要和后续攻击同轮兑现，已有来源时比较覆盖率与抽牌成本。",
    "L2.need": "易伤收益牌要核对来源费用和同回合覆盖，不能默认敌人一直易伤。",
    "L2.exhaust": "消耗源要配黑暗之拥等抽牌或计数收益，核对启动费、可消耗余量与当回合生存。",
    "L2.growth": "高费成长需持续防线买启动回合，先看能否承受少打一轮攻防。",
    "L2.wall": "已有防御牌仍需核对能否连续挡伤，再算慢热成长回本回合。",
    "L2.danger": "低血先防下一战暴毙。休息或绕开精英要和立即生效的升级、药水比较。",
    "L2.mid": "半血附近比较下一战最坏损血、救急药和升级能省的血，别只按比例休息。",
    "L2.healthy": "血量充裕先算休息溢出和升级收益，下一场高压时仍要留安全量。",
    "L2.camp": "有营火加成时把额外收益计入休息，即使治疗会溢出也要比较。",
    "L2.boss_heal": "有首领开场回血遗物（如缩放仪）时，幕末营火先计入开场回复再权衡休息锻造。",
    "L2.self_hp": "自伤触发收益牌须核对牌组主动失血源，易伤不触发失血，同时评估额外血线代价。",
    "L2.multi_str": "多段攻击吃力量放大；缺力量成长时先按面板总伤与随机目标稳定性评估。",
    "L2.sustain": "战后续航可降低休息需求，前提是先活过下一战。",
    "L2.poor": "金币紧，比较便宜补强与留金，别把未列出的删牌当作可选。",
    "L2.rich": "比较删牌的循环收益、买牌的即时收益和下店预算，只执行可选项。",
    "L3.bounds": "若双方接近，分别说成立条件。证据不足只标疑点，别替偏好编造动机。",
}


def code(value):
    if isinstance(value, dict):
        value = value.get("canonical_id", value.get("id"))
    return str(value or "").split(":")[-1].upper()


def tags(items):
    ids = {code(x) for x in items}
    return {tag for tag, group in TAGS.items() if ids & group}


def risk_note(margin=None, proof=None):
    """Reviewer only. Never feed a measured gap into public retrieval."""
    return {
        "status": grade_anomaly(proof or {}),
        "compare_conditions": margin is not None and margin < 0.3,
    }


def block(entries):
    return (
        "\n条件参考（仅在满足时采用）\n" + "\n".join(e["text"] for e in entries) if entries else ""
    )


def check_pool():
    for group in (RULES, TAGS, BOSSES, ACTS):
        if re.search(r"Q0[1-4]|AF1|case_id|run_id", str(group), re.I):
            raise ValueError("non_general_material")


def retrieve(public, budget=800, *, mode="full"):
    """Rank applicable rules. Count every UTF-8 byte including the heading as a token.

    ``mode="safe_macro"`` returns only objective L0/L1 pressure and verified resource/relic
    conditions, omitting uncalibrated hand-written card-draft L2 heuristics.
    """
    check_pool()
    if mode not in ("full", "safe_macro"):
        raise ValueError(f"unsupported_retrieval_mode:{mode}")
    scene = public["scene"]
    player = public.get("player", {})
    hp = public.get("hp_ratio")
    if hp is None and player.get("max_hp"):
        hp = player["hp"] / player["max_hp"]
    deck = tags(public.get("deck", [])) | set(public.get("deck_tags", []))
    inv = public.get("inventory", public)
    relics = tags(inv.get("relics", [])) | set(public.get("relic_tags", []))
    pots = tags(inv.get("potions", []))
    actions = public.get("actions", [])
    candidates = tags(a.get("source") for a in actions)
    candidates |= tags(public.get("candidates", [])) | set(public.get("candidate_tags", []))
    all_tags = deck | relics | candidates
    # Relic-only EVENT screens (e.g. Ancient gifts) must not trigger card-draft L2 rules.
    event_has_card_offer = scene != "EVENT" or any(
        str(a.get("source") or "").startswith("card:") for a in actions
    ) or any(str(c).startswith("card:") for c in public.get("candidates", []))
    matches = []

    def add(key, text=None):
        matches.append({"material_id": key, "text": text or RULES[key]})

    ctx = public.get("scene_context", {})
    post = scene == "CARD_REWARD" and ctx.get("room") == "Boss"
    act = public.get("act") or (
        1 if public.get("floor", 0) <= 17 else 2 if public["floor"] <= 33 else 3
    )
    if scene == "MAP":
        add("L0.route")
    if scene == "SHOP":
        gold = public.get("gold", player.get("gold"))
        if gold is not None:
            add("L2.poor" if gold < 100 else "L2.rich")
    if post:
        add("L0.heal")
    elif hp is not None and (hp < 0.45 or scene in {"REST", "MAP"}):
        add("L2.danger" if hp < 0.45 else "L2.mid" if hp < 0.7 else "L2.healthy")
    if scene == "REST":
        if "boss_heal" in relics:
            add("L2.boss_heal")
        if "camp" in relics:
            add("L2.camp")
    if mode == "full" and scene in {"CARD_REWARD", "SHOP", "EVENT"} and event_has_card_offer:
        if candidates & {"exhaust", "engine"} or {"exhaust", "engine"} <= deck:
            add("L2.exhaust")
        if candidates & {"growth", "wall"} or "growth" in deck:
            add("L2.wall" if "wall" in deck else "L2.growth")
        if "payoff" in all_tags or "vulnerable" in candidates:
            if "cheap_vulnerable" in deck:
                add("L2.repeat")
            elif "cheap_vulnerable" in candidates and "payoff" in all_tags:
                add("L2.first")
            else:
                add("L2.need" if "payoff" in all_tags else "L2.source")
        if "self_hp" in candidates:
            add("L2.self_hp")
        if "multi_hit" in candidates and (
            "strength" in all_tags or "self_hp" not in candidates
        ):
            add("L2.multi_str")
    if act + int(post) in ACTS:
        macro = ACTS[act + int(post)]
        if post:
            macro = "本幕首领已击败，考虑下幕。" + macro
        else:
            boss = code(public.get("boss_encounter", ctx.get("boss")))
            macro += BOSSES.get(boss, "") + BOSSES.get(code(ctx.get("second_boss")), "")
        add("L1.pressure", macro)
    if "buff" in pots | candidates:
        add("L0.buff")
    if "once" in pots | candidates:
        add("L0.once")
    if scene == "REST" and "sustain" in relics:
        add("L2.sustain")
    add("L3.bounds")
    if "sustain" in relics and not post:
        add("L0.heal")
    add("L0.unknown")
    kept, dropped = [], []
    for item in matches:
        if len(kept) == 4 or len(block([*kept, item]).encode()) > min(800, budget):
            dropped.append([item["material_id"], "count" if len(kept) == 4 else "bytes"])
        else:
            kept.append(item)
    return {"entries": kept, "upper_tokens": len(block(kept).encode()), "dropped": dropped}
