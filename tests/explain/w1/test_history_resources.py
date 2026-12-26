"""Synthetic schema-shaped inputs only. No user runs, model calls or game files."""
from copy import deepcopy

import pytest

from spire_rsi.explain.history_resources import project_history, state_action, state_groups


def catalog():
    def row(ident, zh, en, rule, *, cost=None, value=None):
        def level(i):
            data = {"level": i, "vars": {}}
            if value is not None:
                data["vars"] = {"N": {"base": value + i}, "HitCount": {"base": 2}}
            if cost is not None:
                data["energy_cost"] = cost
            return data
        return {"id": ident, "name_zh": zh, "name_en": en, "text_zh": rule, "text_en": rule,
                "base": level(0), "upgraded": level(1), "levels": [level(0), level(1)]}
    return {
        "schema": "knowledge/v2", "meta": {"game": "v0.115.0", "private_path": "not projected"},
        "cards": {"EXAMPLE": row("EXAMPLE", "示例牌", "Example",
                                 "{N:diff()} {HitCount:choose(2):twice|other}", cost=1, value=3),
                  "STOKE": row("STOKE", "添柴", "Stoke", "{IfUpgraded:show:yes|no}", cost=1),
                  "NEOWS_FURY": row("NEOWS_FURY", "涅奥之怒", "Neow's Fury", "conditional"),
                  "DOWSING": row("DOWSING", "探寻", "Dowsing", "转为[gold]富足[/gold]。"),
                  "ABUNDANCE": row("ABUNDANCE", "富足", "Abundance", "conditional")},
        "relics": {"NEOWS_TORMENT": row("NEOWS_TORMENT", "涅奥的苦痛", "Neow's Torment",
                                       "加入涅奥之怒。"),
                   "DOWSING_ROD": row("DOWSING_ROD", "寻龙尺", "Dowsing Rod", "加入探寻。")},
        "potions": {},
    }


def state(version="state/v2"):
    return {
        "schema": version, "kind": "CARD_REWARD", "role": "IRONCLAD", "mode": "Standard",
        "floor": 3, "act_index": 0, "act_floor": 3, "ascension": 10,
        "deck_complete": True, "player": {"hp": 18, "max_hp": 30, "gold": 7, "deck_count": 3,
                                          "energy": None, "private_field": "discard"},
        "deck": [
            {"id": "EXAMPLE", "upgraded": 0, "count": 2, "enchantment": "WARD",
             "enchant_amount": 1},
            {"id": "EXAMPLE", "upgraded": 0, "count": 1, "enchantment": "WARD",
             "enchant_amount": 2},
        ], "potions": [], "relics": [{"id": "DOWSING_ROD", "slot": 0}],
        "room": "Elite", "boss": "KNOWN_BOSS", "map_pos": [2, 4], "version": "not-a-game-build",
        "private_field": "discard",
    }


def pick(ident, row=0, *, level=0):
    return {"row": row, "verb": "PICK_OFFER_CARD",
            "source": {"kind": "card", "id": ident, "instance": row, "upgraded": level,
                       "cost": 3, "label": "WRONG DISPLAY"}, "target": None}


def event(ref, i):
    return {"row": i, "verb": "CHOOSE_OPTION", "source": {
        "kind": "EVENT_OPTION", "id": "RELIC_OPTION", "instance": i,
        "item": {"kind": "relic", "id": ref, "instance": i + 10},
    }}


def project_inputs(s, raw, *, kb=None, loc="zh"):
    obs = {**state_groups(s), "case_id": "case-opaque",
           "actions": [state_action(a, legal=a.get("banned") is not True) for a in raw]}
    return project_history(obs, kb, loc)


@pytest.mark.parametrize("version", ["state/v2", "state/v3"])
def test_complete_counts_include_modifier_strength_and_leave_map_unknown(version):
    c, _, ref = project_inputs(state(version), [pick("EXAMPLE")], kb=catalog())
    assert c["deck"]["status"] == "complete"
    assert c["deck"]["total"] == c["deck"]["observed_total"] == 3
    assert [(x["quantity"], x["modifier_amounts"][0]["amount"]) for x in c["deck"]["counts"]] == [
        (2, 1), (1, 2)
    ]
    assert c["inventory"]["relics"][0]["canonical_id"] == "relic:DOWSING_ROD"
    assert "energy" not in c["player"] and c["map"]["status"] == "unknown"
    assert c["scene_context"] == {
        "map_edges_status": "unknown", "boss": "encounter:KNOWN_BOSS", "room": "Elite",
        "mode": "Standard", "map_position": [2, 4], "act_floor": 3,
    }
    assert c["game_build"] is None and ref["applicability"] == "conditional"
    assert "not-a-game-build" not in str((c, ref))
    assert "private_field" not in str((c, ref)) and "private_path" not in str((c, ref))


def test_event_inner_item_identity_and_catalog_derivations_independent_of_names():
    s = dict(state(), kind="EVENT")
    actions = [event("NEOWS_TORMENT", 2), event("DOWSING_ROD", 0)]
    c, mapping, refs = project_inputs(s, actions, kb=catalog())
    en, enmap, _ = project_inputs(s, actions[::-1], kb=catalog(), loc="en")
    stripped = catalog()
    for bucket in ("cards", "relics"):
        for rec in stripped[bucket].values():
            rec.pop("name_zh", None)
    sans, sansmap, _ = project_inputs(s, actions, kb=stripped)
    assert mapping == enmap == sansmap
    assert [a["verb"] for a in c["actions"]] == ["CHOOSE_OPTION"] * 2
    assert c["actions"][0]["source"] == "relic:NEOWS_TORMENT"
    assert c["actions"][0]["label"] == "涅奥的苦痛"
    assert sans["actions"][0]["label"] == "relic:NEOWS_TORMENT"
    assert en["actions"][1]["label"] == "Neow's Torment"
    assert {(v["source"], v["target"]) for v in refs["links"]} == {
        ("relic:NEOWS_TORMENT", "card:NEOWS_FURY"), ("relic:DOWSING_ROD", "card:DOWSING"),
        ("card:DOWSING", "card:ABUNDANCE"),
    }


def test_observed_fee_not_overwritten_by_conditional_catalog_or_language():
    s, actions = state(), [pick("STOKE"), pick("EXAMPLE", 1, level=1)]
    c, keys, r = project_inputs(s, actions, kb=catalog())
    ce, ke, _ = project_inputs(s, actions, kb=catalog(), loc="en")
    assert keys == ke and ce["actions"][0]["label"] == "Stoke"
    assert c["actions"][0]["source"] == "card:STOKE" and c["actions"][0]["cost"] == 3
    stoke = next(e for e in r["entries"] if e["canonical_id"] == "card:STOKE")
    assert stoke["reference_cost"] == 1 and stoke["rule"] == "no"
    levels = {e["level"]: e["rule"] for e in r["entries"] if e["canonical_id"] == "card:EXAMPLE"}
    assert levels == {0: "3 twice", 1: "4 twice"}


def test_rest_preview_not_current_target_and_missing_reference_qualified():
    rest = {"row": 1, "verb": "CHOOSE_OPTION",
            "source": {"kind": "REST_OPTION", "id": "SMITH", "instance": 1}}
    c, _, ref = project_inputs(dict(state(), kind="REST"), [rest], kb=catalog())
    assert c["actions"][0]["source"] == "option:SMITH"
    assert c["actions"][0]["target"] is None
    assert ref["upgrade_previews"]
    assert all(e["status"] == "catalog_preview_not_observed_target"
               for e in ref["upgrade_previews"])
    _, _, unknown = project_inputs(state(), [pick("NO_ENTRY")])
    assert unknown["applicability"] == "unknown"
    assert next(e for e in unknown["entries"] if e["canonical_id"] == "card:NO_ENTRY")[
        "status"] == "catalog_entry_missing"


def test_explicit_externally_verified_build_matched_or_mismatched_not_inferred():
    obs = {**state_groups(state()), "case_id": "case-x",
           "actions": [state_action(pick("STOKE"), legal=True)]}
    c, _, r = project_history(dict(obs, game_build="v0.114.0"), catalog())
    assert c["game_build"] == "v0.114.0"
    assert r["applicability"] == "conditional" and r["reason"] == "catalog_game_build_mismatch"
    c, _, r = project_history(dict(obs, game_build="v0.115.0"), catalog())
    assert c["game_build"] == "v0.115.0" and r["applicability"] == "matched"


@pytest.mark.parametrize("field,bad", [
    ("schema", "state/v99"), ("deck_complete", 1), ("deck", None),
    ("player", {"deck_count": 2}), ("map_pos", [1, -1]), ("deck", [{"id": "X", "count": 0}]),
])
def test_bad_historical_header_or_counts_rejected(field, bad):
    s = deepcopy(state())
    s[field] = bad
    with pytest.raises(ValueError):
        state_groups(s)


def test_reject_malformed_nested_item_and_locked_recommendation():
    raw = event("NEOWS_TORMENT", 0)
    raw["source"]["item"]["id"] = "../../bad"
    with pytest.raises(ValueError):
        state_action(raw, legal=True)
    raw = pick("STOKE")
    raw["source"]["locked"] = True
    with pytest.raises(ValueError, match="locked_legal_conflict"):
        state_action(raw, legal=True)


def test_unknown_card_upgrade_or_catalog_template_not_guessed():
    action = pick("EXAMPLE")
    del action["source"]["upgraded"]
    _, _, ref = project_inputs(state(), [action], kb=catalog())
    assert any(e["status"] == "observed_upgrade_unknown" and e["rule"] is None
               for e in ref["entries"])
    kb = catalog()
    kb["cards"]["STOKE"]["text_zh"] = "无法确定{Unproven:calc()}。"
    _, _, ref = project_inputs(state(), [pick("STOKE")], kb=kb)
    assert next(e for e in ref["entries"] if e["canonical_id"] == "card:STOKE")[
        "status"] == "unresolved_template"


def test_resolve_plain_vars_from_each_typed_catalog_row_and_never_guess_missing():
    kb = catalog()
    for kind, ident, rule, values in (
        ("relics", "DEMO_RELIC", "{HpThreshold}%：{Heal}", {"HpThreshold": 45, "Heal": 7}),
        ("potions", "DEMO_POTION", "{Block} / {Unknown}", {"Block": 13}),
    ):
        kb[kind][ident] = {
            "id": ident, "name_zh": ident, "text_zh": rule,
            "base": {"vars": {k: {"base": v} for k, v in values.items()}},
        }
    s = dict(state(), relics=[{"id": "DEMO_RELIC"}], potions=[{"id": "DEMO_POTION"}])
    _, _, ref = project_inputs(s, [pick("EXAMPLE")], kb=kb)
    rows = {e["canonical_id"]: e for e in ref["entries"]}
    assert rows["relic:DEMO_RELIC"]["rule"] == "45%：7"
    assert rows["relic:DEMO_RELIC"]["status"] == "reference_text"
    assert rows["potion:DEMO_POTION"]["rule"] == "13 / {Unknown}"
    assert rows["potion:DEMO_POTION"]["status"] == "unresolved_template"
    assert ref["applicability"] == "conditional"


@pytest.mark.parametrize(("locale", "expected"), [
    ("zh", "2点能量；耗能0点能量；非战斗。"),
    ("en", "2 energy; costs 0 energy; two cards."),
])
def test_energy_icon_and_noncombat_branch_with_nested_dynamic_value(locale, expected):
    kb = catalog()
    card = kb["cards"]["EXAMPLE"]
    card["text_zh"] = (
        "{Energy:energyIcons()}；耗能0{energyPrefix:energyIcons(1)}；"
        "{InCombat:未知动态{NotInCatalog:diff()}|非战斗}。"
    )
    card["text_en"] = (
        "{Energy:energyIcons()}; costs 0 {energyPrefix:energyIcons(1)}; "
        "{InCombat:actual {NotInCatalog:diff()}|two {N:plural:card|cards}}."
    )
    card["levels"][1]["vars"]["Energy"] = {"base": 2}
    s = dict(state(), deck=[], player={"deck_count": 0})
    _, _, refs = project_inputs(s, [pick("EXAMPLE", level=1)], kb=kb, loc=locale)
    entry = next(e for e in refs["entries"] if e["canonical_id"] == "card:EXAMPLE")
    assert entry["rule"] == expected and entry["status"] == "reference_text"


def test_noncombat_branch_not_guessed_for_unknown_selection_or_combat():
    kb = catalog()
    kb["cards"]["EXAMPLE"]["text_zh"] = "{InCombat:战斗时{N}|}"
    for kind in ("COMBAT", "CARD_SELECT"):
        _, _, refs = project_inputs(dict(state(), kind=kind), [pick("EXAMPLE")], kb=kb)
        entry = next(e for e in refs["entries"] if e["canonical_id"] == "card:EXAMPLE")
        assert entry["status"] == "unresolved_template"


@pytest.mark.parametrize(("scene", "room", "stage"), [
    ("CARD_REWARD", "Boss", "post_boss_reward"),
    ("COMBAT", "Boss", None),
    ("CARD_REWARD", "Elite", None),
    ("CARD_REWARD", None, None),
])
def test_reward_stage_derived_from_current_room_and_screen_only(scene, room, stage):
    c, _, _ = project_inputs(dict(state(), kind=scene, room=room), [pick("EXAMPLE")])
    ctx = c["scene_context"]
    assert ctx.get("reward_stage") == stage
    if stage:
        assert ctx["reward_transition"] == "本幕 Boss 已击败，选牌后进入过幕回复并前往下一幕。"
        assert c["player"]["hp"] == 18  # never simulate a heal from this marker
    else:
        assert "reward_transition" not in ctx
    last, _, _ = project_inputs(dict(state(), kind=scene, room=room, act_index=2),
                                [pick("EXAMPLE")])
    assert "reward_transition" not in last["scene_context"]
