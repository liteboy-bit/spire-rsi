"""Offline unit tests for Round 4.5 fixes (no SKIP SKIP, full relics, anchored B3, fresh split)."""

from __future__ import annotations

import json

import pytest

from spire_rsi.explain import general_knowledge as gk
from spire_rsi.explain import round45_eval as r45

_MINI_CATALOG = {
    "meta": {"game": "v0.115.0"},
    "cards": {
        "SPITE": {
            "id": "SPITE",
            "name_zh": "怨恨",
            "text_zh": "造成{Damage}点伤害。如果你在本回合失去过生命值，则攻击3次。",
            "base": {"energy_cost": 0, "vars": {"Damage": {"base": 5}}},
            "upgraded": {"energy_cost": 0, "vars": {"Damage": {"base": 7}}},
        },
        "SHRUG_IT_OFF": {
            "id": "SHRUG_IT_OFF",
            "name_zh": "耸肩无视",
            "text_zh": "获得{Block}点格挡。抽1张牌。",
            "base": {"energy_cost": 1, "vars": {"Block": {"base": 8}}},
            "upgraded": {"energy_cost": 1, "vars": {"Block": {"base": 11}}},
        },
        "STRIKE_IRONCLAD": {
            "id": "STRIKE_IRONCLAD",
            "name_zh": "打击",
            "text_zh": "造成{Damage}点伤害。",
            "base": {"energy_cost": 1, "vars": {"Damage": {"base": 6}}},
        },
    },
    "relics": {
        "BURNING_BLOOD": {
            "id": "BURNING_BLOOD",
            "name_zh": "燃烧之血",
            "text_zh": "在战斗结束时，回复6点生命。",
            "base": {"vars": {}},
        },
        "PANTOGRAPH": {
            "id": "PANTOGRAPH",
            "name_zh": "缩放仪",
            "text_zh": "在首领战开始时，回复25点生命。",
            "base": {"vars": {}},
        },
        "TINY_MAILBOX": {
            "id": "TINY_MAILBOX",
            "name_zh": "小邮箱",
            "text_zh": "在休息处休息时，获得2瓶随机药水。",
            "base": {"vars": {}},
        },
    },
    "potions": {
        "STRENGTH_POTION": {
            "id": "STRENGTH_POTION",
            "name_zh": "力量药水",
            "text_zh": "获得2点力量。",
            "base": {"vars": {}},
        },
    },
}


def _sample_question(scene: str = "CARD_REWARD") -> dict:
    if scene == "REST":
        acts = [
            {"id": "q1111111111", "verb": "CHOOSE_OPTION", "source": "option:SMITH", "legal": True},
            {"id": "q2222222222", "verb": "CHOOSE_OPTION", "source": "option:HEAL", "legal": True},
        ]
    else:
        acts = [
            {
                "id": "q1111111111",
                "verb": "PICK_OFFER_CARD",
                "source": "card:SPITE",
                "upgrade": 1,
                "legal": True,
            },
            {"id": "q2222222222", "verb": "SKIP", "source": "option:SKIP", "legal": True},
        ]
    return {
        "scene": scene,
        "act": 1,
        "floor": 15,
        "role": "IRONCLAD",
        "ascension": 10,
        "player": {"hp": 79, "max_hp": 97, "gold": 100, "max_energy": 3},
        "scene_context": {
            "room": "RestSite" if scene == "REST" else "Monster",
            "boss": "VANTOM_BOSS",
        },
        "deck": [
            {
                "canonical_id": "card:SHRUG_IT_OFF",
                "upgrade": 0,
                "count": 1,
                "label": None,
                "amount": None,
            },
            {
                "canonical_id": "card:STRIKE_IRONCLAD",
                "upgrade": 0,
                "count": 5,
                "label": None,
                "amount": None,
            },
        ],
        "inventory": {
            "relics": ["relic:BURNING_BLOOD", "relic:PANTOGRAPH", "relic:TINY_MAILBOX"],
            "potions": ["potion:STRENGTH_POTION"],
        },
        "actions": acts,
    }


def test_brief_v2_fixes_skip_skip_and_includes_all_owned_relics() -> None:
    q = _sample_question("CARD_REWARD")
    text = r45.brief_v2(q, _MINI_CATALOG, anchor=None)
    assert "SKIP SKIP" not in text
    assert "跳过（不拿任何牌）" in text
    assert "互斥单选" in text
    assert "药水栏位上限" in text
    # All owned relics must have their catalog rules present (not just 3 hardcoded relics).
    assert "缩放仪" in text and "回复25点生命" in text
    assert "小邮箱" in text and "2瓶随机药水" in text
    assert "SpireAdvisor原版首选" not in text
    parsed = json.loads(text)
    assert parsed["状态"]["牌组总张数"] == 6
    assert parsed["状态"]["当前缺血量"] == 18
    assert parsed["状态"]["是否满血"] is False


def test_brief_v2_rest_includes_upgrade_preview_and_anchor_separation() -> None:
    q = _sample_question("REST")
    anchored_text = r45.brief_v2(
        q,
        _MINI_CATALOG,
        anchor={"top": "锻造（升级1张牌）", "second": "休息（回复生命）"},
    )
    obj = json.loads(anchored_text)
    assert obj["SpireAdvisor原版首选"] == "锻造（升级1张牌）"
    assert obj["SpireAdvisor原版次选"] == "休息（回复生命）"
    assert any("耸肩无视→+1" in line for line in obj["图鉴升级参考（非实屏锁定目标）"])
    body = r45.payload_r45("R45-B", anchored_text, "条件参考")
    assert body["max_tokens"] == 4096
    assert r45.audit_r45(body, anchored=True)
    # Scores/logits must remain strictly forbidden even in anchored mode.
    bad_body = r45.payload_r45("R45-B", anchored_text + " logit=2.3", "条件参考")
    with pytest.raises(ValueError, match="anchored_wire_leak"):
        r45.audit_r45(bad_body, anchored=True)


def test_general_knowledge_covers_self_hp_multi_hit_and_boss_heal() -> None:
    q_rest = _sample_question("REST")
    got_rest = gk.retrieve(q_rest)
    ids_rest = [e["material_id"] for e in got_rest["entries"]]
    assert "L2.boss_heal" in ids_rest
    assert len(ids_rest) <= 4 and got_rest["upper_tokens"] <= 800

    q_card = _sample_question("CARD_REWARD")
    got_card = gk.retrieve(q_card)
    ids_card = [e["material_id"] for e in got_card["entries"]]
    assert "L2.self_hp" in ids_card
    assert len(ids_card) <= 4 and got_card["upper_tokens"] <= 800


def test_sample_r45_excludes_r4_exposed_screens() -> None:
    from spire_rsi.explain.records import digest

    pool = []
    for run_i, run in enumerate(r45.bench.RUNS):
        g = digest(["run", run])
        step = 1
        for scene in ("CARD_REWARD", "REST", "SHOP", "MAP", "EVENT"):
            for stratum in r45.bench.STRATA:
                for _copy in range(2):
                    pool.append(
                        {
                            "group": g,
                            "step": step,
                            "stratum": stratum,
                            "case": {
                                "case_id": f"c_{run_i}_{step}",
                                "scene": scene,
                                "floor": step,
                                "actions": [{"a": 1}, {"a": 2}],
                            },
                            "teacher": {"top_key": "k0", "ordered_keys": ["k0", "k1"]},
                        }
                    )
                    step += 1
    exposed = {(pool[0]["group"], pool[0]["step"]), (pool[1]["group"], pool[1]["step"])}
    selected = r45.sample_r45(pool, exposed)
    assert len(selected) == 18
    assert all((x["group"], x["step"]) not in exposed for x in selected)
