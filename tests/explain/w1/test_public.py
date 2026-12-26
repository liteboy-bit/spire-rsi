"""Public-only synthetic cases: fixtures describe observations, not recommendations."""
import copy

import pytest

from spire_rsi.explain.act_map import project_map
from spire_rsi.explain.public import minimal_t4, project
from spire_rsi.explain.records import loads, validate


def snapshot():
    return {"case_id": "c_1", "scene": "CARD_REWARD", "game_build": "test",
            "actions": [{"verb": "SKIP", "row": 3, "legal": True}]}


def route():
    # Five question nodes in total, but at most three on one connected branch.
    ns = [("s", 0, 0, "START"), ("a", 1, 0, "EVENT"), ("b", 1, 1, "EVENT"),
          ("c", 2, 0, "EVENT"), ("d", 2, 1, "ELITE"), ("e", 3, 0, "EVENT"),
          ("f", 3, 1, "EVENT"), ("g", 4, 0, "REST")]
    return {"status": "complete", "current": "s", "boss": "monster:BOSS",
            "nodes": [dict(id=k, row=r, col=c, kind=t) for k, r, c, t in ns],
            "edges": [["s", "a"], ["s", "b"], ["a", "c"], ["b", "d"],
                      ["c", "e"], ["d", "f"], ["e", "g"], ["f", "g"]],
            "quest": {"total": 4, "completed": 0, "count_source": "public_quest"}}


def test_t4_and_unknowns():
    c, m = minimal_t4()
    assert validate("case", c) is c
    assert [a["label"] for a in c["actions"]] == ["A", "B", "跳过"]
    assert list(m.values()) == [a["action_key"] for a in c["actions"]]
    assert c["map"]["status"] == "unknown" and c["deck"]["status"] == "unknown"
    assert c["selection"]["status"] == "not_applicable"
    assert not {"scores", "top_key", "row", "teacher"} & c.keys()


def test_whitelist_and_isolation():
    s = snapshot()
    s.update(raw_payload="secret", seed=999, teacher="secret", private_path="secret",
             deck={"total": 11, "private_notes": "secret"},
             inventory={"status": "partial", "potions": [{"canonical_id": "potion:X",
                                                          "hidden": "secret", "slot": 0}]})
    s["actions"][0]["text"] = "secret"
    s["facts"] = [{"metric": "gold", "value": 99, "private": "secret"},
                  {"metric": "teacher_score", "value": 999}]

    c, _ = project(s)
    assert c["deck"]["total"] == 11 and "counts" not in c["deck"]
    assert "secret" not in str(c) and "999" not in str(c)
    assert "row" not in c["actions"][0]
    assert c["facts"] == [{"metric": "gold", "value": 99, "entity": None}]


def test_duplicate_semantic_identity_rejected_even_if_rows_differ():
    s = snapshot()
    s["actions"] += [{"verb": "SKIP", "row": 8, "legal": True, "label": "Different display"}]
    with pytest.raises(ValueError, match="ambiguous_action"):
        project(s)


def test_81_allowed_same_name_distinct_instances_targets_and_map_columns():
    s = snapshot()
    s["actions"] = [{"verb": "PLAY_CARD", "source": "card:SAME", "instance": "i" + str(i // 2),
                     "target": {"canonical_id": "monster:TARGET", "instance": str(i % 2)},
                     "legal": True, "row": 90 - i} for i in range(79)]
    for col in (0, 1):
        s["actions"].append({"verb": "TRAVEL", "position": [1, col], "legal": True, "row": col})
    r = {"game_build": "test", "entities": {"card:SAME": {"names": {"zh": "牌", "en": "Card"}}}}
    a, m = project(s, r, "zh")
    s["actions"].reverse()
    b, n = project(s, r, "en")
    assert len(m) == len(set(m.values())) == 81 and m == n
    assert [i["action_key"] for i in a["actions"]] == [i["action_key"] for i in b["actions"]][::-1]
    assert a["actions"][0]["label"] == "牌" and b["actions"][-1]["label"] == "Card"
    # Locale fallback is canonical ID, never a private raw label.
    assert project(s, r, "xx")[0]["actions"][-1]["label"] == "card:SAME"


def test_t1_disjoint_question_branches_and_unknown_progress():
    m = route()
    a = project_map(m)
    assert a["visible_path_bounds"]["questions"] == [2, 3]
    assert a["fights_to_first_camp"] == [0, 1]
    assert a["reachable"] == "no" and a["witness"] is None
    m["status"] = "partial"
    assert project_map(m)["reachable"] == "unknown"
    m["quest"].pop("count_source")
    assert project_map(m)["quest"]["remaining"] is None


def test_route_witness_uses_connected_path_and_earliest_row():
    m = route()
    m["quest"]["completed"] = 2
    a = project_map(m)
    assert a["reachable"] == "yes" and a["witness"] == ["s", "a", "c"]
    assert a["earliest_row"] == 2
    m["edges"].append(["g", "s"])
    with pytest.raises(ValueError, match="nonforward_edge"):
        project_map(m)


def test_t5_selection_semantics_do_not_default_to_permanent_deck():
    s = snapshot()
    s["scene"] = "CARD_SELECT"
    s["selection"] = {"status": "complete", "subtype": "recovery",
                      "trigger": "card:WRATH", "pile": "discard", "permanence": "temporary",
                      "energy": 1, "hand_space": 2, "min": 0, "max": 2, "selected": 0,
                      "hand": [{"canonical_id": "card:A", "cost": 1}], "incoming": 8,
                      "upgrade_targets": [{"canonical_id": "card:A", "upgradeable": True},
                                          {"canonical_id": "card:B", "upgradeable": False}]}
    c, _ = project(s)
    assert c["selection"]["permanence"] == "temporary" and c["selection"]["incoming"] == 8
    assert [x["canonical_id"] for x in c["selection"]["upgrade_targets"]] == ["card:A"]
    s.pop("selection")
    assert project(s)[0]["selection"]["status"] == "unknown"


def test_bilingual_two_hop_links_stop_at_unobserved_third_hop_and_cycles():
    s = snapshot()
    s["inventory"] = {"status": "complete", "relics": [{"canonical_id": "relic:ROD"}],
                      "potions": []}
    r = {"game_build": "test", "relations": {
        "relic:ROD": [{"relation": "grants", "target": "quest:DOWSING"}],
        "quest:DOWSING": [{"relation": "transforms", "target": "card:ABUNDANCE"},
                          {"relation": "cycle", "target": "relic:ROD"}],
        "card:ABUNDANCE": [{"relation": "three", "target": "card:EXTRA"}]}}
    c, _ = project(s, r)
    assert [(e["target"], e["depth"]) for e in c["links"]["edges"]] == [
        ("quest:DOWSING", 1), ("card:ABUNDANCE", 2)]
    with pytest.raises(ValueError, match="version_mismatch"):
        project(s, {**r, "game_build": "another"})


def test_deck_group_counts_and_partial_reason():
    s = snapshot()
    s["deck"] = {"status": "complete", "total": 4, "cards": [
        {"canonical_id": "card:A", "quantity": 2, "upgrade": 0},
        {"canonical_id": "card:A", "instance": "other", "upgrade": 0},
        {"canonical_id": "card:A", "upgrade": 1, "modifiers": ["modifier:FOIL"]}]}
    c, _ = project(s)
    assert [i["quantity"] for i in c["deck"]["counts"]] == [3, 1]
    s["deck"]["total"] += 1
    with pytest.raises(ValueError, match="observed_total_mismatch"):
        project(s)


@pytest.mark.parametrize("patch,reason", [
    ({"source": "中文名"}, "canonical_id"), ({"slot": -1}, "nonnegative_integer"),
    ({"target": {"canonical_id": 1}}, "canonical_id"), ({"legal": 1}, "explicit_boolean"),
    ({"row": True}, "nonnegative_integer"), ({"position": [0]}, "row_column"),
])
def test_bad_action_field(patch, reason):
    s = snapshot()
    s["actions"][0].update(patch)
    with pytest.raises(ValueError, match=reason):
        project(s)


@pytest.mark.parametrize("sample", ['{"x": 1, "x": 2}', '{"x": NaN}', '{"x": 1e999}'])
def test_json_refuses_nonfinite_and_duplicates(sample):
    with pytest.raises(ValueError):
        loads(sample)


def test_missing_reason_and_read_only_input():
    s = snapshot()
    untouched = copy.deepcopy(s)
    c, _ = project(s)
    assert untouched == s
    del c["map"]["reason"]
    with pytest.raises(ValueError, match=r"case.map.reason"):
        validate("case", c)
