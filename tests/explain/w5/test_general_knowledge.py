import re

import pytest

from spire_rsi.explain import general_knowledge as g


def keys(**kwargs):
    return [e["material_id"] for e in g.retrieve({"scene": "CARD_REWARD", **kwargs})["entries"]]


def test_pool_is_general():
    for group in (g.ACTS, g.BOSSES, g.TAGS, g.RULES):
        assert not re.search("Q0[1-4]|AF1|case_id|run_id", str(group), re.I)


@pytest.mark.parametrize("tag,ids", g.TAGS.items())
def test_canonical_only(tag, ids):
    for name in ids:
        assert tag in g.tags([{"canonical_id": "card:" + name}])


def test_new_combo_and_dynamic_switch():
    state = dict(
        act=2,
        deck=[{"canonical_id": "card:COLOSSUS"}],
        candidates=["card:TREMBLE", "card:FUTURE"],
        boss_encounter="THE_INSATIABLE_BOSS",
    )
    assert "L2.first" in keys(**state)
    assert "L2.repeat" in keys(**state, deck_tags=["cheap_vulnerable"])
    assert "L2.danger" in keys(**state, hp_ratio=0.1)
    assert "L2.danger" not in keys(**state, hp_ratio=0.95)
    assert "L2.mid" in keys(scene="REST", hp_ratio=0.49)
    assert "L2.healthy" in keys(scene="REST", hp_ratio=0.8)
    assert "L2.poor" in keys(scene="SHOP", gold=30)
    assert "L2.rich" in keys(scene="SHOP", gold=230)
    assert "L0.route" in keys(scene="MAP")
    assert "L2.exhaust" in keys(deck=["HAVOC"], candidates=["DARK_EMBRACE"])
    assert "L2.wall" in keys(deck=["STONE_ARMOR"], candidates=["DEMON_FORM"])
    assert "L0.buff" in keys(potions=["HEART_OF_IRON"])
    assert "L0.once" in keys(potions=["DROPLET_OF_PRECOGNITION"])
    assert "L2.camp" in keys(scene="REST", relics=["STONE_HUMIDIFIER"])
    assert "L2.sustain" in keys(scene="REST", relics=["BURNING_BLOOD"])


def test_budget_whole_rules_and_post_boss():
    s = dict(
        scene="CARD_REWARD",
        act=1,
        scene_context=dict(room="Boss", boss="VANTOM_BOSS"),
        potions=["ATTACK_POTION", "STRENGTH_POTION"],
        deck_tags=["engine", "exhaust"],
    )
    full = g.retrieve(s, 5000)
    assert len(full["entries"]) == 4 and full["dropped"]
    assert "墨影" not in g.block(full["entries"]) and "二幕" in g.block(full["entries"])
    for budget in (0, 30, 160, 310, 800, 999):
        got = g.retrieve(s, budget)
        assert len(got["entries"]) <= 4
        assert len(g.block(got["entries"]).encode()) == got["upper_tokens"] <= min(800, budget)
        for item in got["entries"]:
            if item["material_id"] in g.RULES:
                assert item["text"] == g.RULES[item["material_id"]]


def test_anomaly_grade_is_review_only():
    assert g.risk_note(0.29) == dict(status="suspected_anomaly", compare_conditions=True)
    proof = dict(deterministic_rule_proof=True)
    assert g.risk_note(0.3, proof) == dict(status="verified_anomaly", compare_conditions=False)
    proof.update(
        independent_holdout_replication=True,
        versions_match=True,
        guards_match=True,
        human_review=True,
    )
    assert g.risk_note(0.6, proof)["status"] == "known_teacher_blindspot"


def test_relic_only_event_suppresses_card_l2_and_safe_macro_mode() -> None:
    relic_event = {
        "scene": "EVENT",
        "act": 2,
        "deck": [{"canonical_id": "card:HAVOC"}, {"canonical_id": "card:DARK_EMBRACE"}],
        "actions": [
            {"source": "relic:ALCHEMICAL_COFFER", "verb": "CHOOSE_OPTION"},
            {"source": "relic:ELECTRIC_SHRYMP", "verb": "CHOOSE_OPTION"},
        ],
    }
    ids = [e["material_id"] for e in g.retrieve(relic_event)["entries"]]
    assert "L2.exhaust" not in ids and "L2.repeat" not in ids
    assert "L1.pressure" in ids

    card_reward = {
        "scene": "CARD_REWARD",
        "act": 1,
        "deck": [{"canonical_id": "card:BASH"}],
        "actions": [{"source": "card:BULLY", "verb": "PICK_OFFER_CARD"}],
    }
    safe_ids = [e["material_id"] for e in g.retrieve(card_reward, mode="safe_macro")["entries"]]
    assert "L2.need" not in safe_ids
    assert "L1.pressure" in safe_ids
