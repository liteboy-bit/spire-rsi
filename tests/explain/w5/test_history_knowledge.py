"""Self-authored structural inputs; no historical trajectory in CI."""
import json
from copy import deepcopy

import pytest

from spire_rsi.explain.history_knowledge import (
    AUTOPLAY,
    CAMP,
    EXHAUST,
    OPENING,
    RECOVERY,
    VULNERABLE,
    audit_wire_pair,
    prepare,
)
from spire_rsi.explain.knowledge import manual_entries, retrieve


def make(keys, scene, card):
    return {
        "case_id": "example", "role": "IRONCLAD", "scene": scene,
        "game_build": None, "player": {"hp": 4, "max_hp": 12},
        "actions": [
            {"action_key": f"ac{i}", "source": k, "legal": True,
             "verb": "CHOOSE_OPTION" if scene != "CARD_REWARD" else "PICK_OFFER_CARD",
             "upgrade": 1 if k == "card:TREMBLE" else 0 if k.startswith("card:") else None}
            for i, k in enumerate(keys)
        ] + ([{"action_key": "skip-action", "source": None, "legal": True, "verb": "SKIP"}]
             if scene == "CARD_REWARD" else []),
        "deck": {"status": "complete", "total": 2, "observed_total": 2,
                 "counts": [{"quantity": 2, "canonical_id": card, "upgrade": 0}]},
    }


def reference(case):
    items = [{"canonical_id": a.get("source"), "level": a.get("upgrade"), "rule": "rule",
              "status": "reference_text"} for a in case["actions"] if a.get("source")]
    items += [{"canonical_id": k, "level": 0, "rule": "rule", "status": "reference_text"}
              for k in ("card:NEOWS_FURY", "card:STRIKE_IRONCLAD")]
    return {"applicability": "conditional", "catalog_build": "v0.115.0", "entries": items}


def messages(entries, payload=None, *, prior=None):
    data = {"case": {"actions": ["one", "two"]}} if payload is None else deepcopy(payload)
    if entries:
        data["knowledge"] = entries
    out = [{"role": "system", "content": "same instructions"},
           {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]
    if prior is not None:
        out.append({"role": "assistant", "content": prior})
    return out + [{"role": "user", "content": "same question"}]


@pytest.mark.parametrize(("keys", "scene", "deck", "expect"), [
    (OPENING, "EVENT", "card:STRIKE_IRONCLAD", "22伤、余0费"),
    (CAMP, "REST", "card:OTHER", "上限为8"),
    (EXHAUST, "CARD_REWARD", "card:OTHER", "1/3"),
    (RECOVERY, "CARD_REWARD", "card:NEOWS_FURY", "涅奥之怒2张"),
    (VULNERABLE, "CARD_REWARD", "card:TREMBLE", "本屏是升级牌"),
    (AUTOPLAY, "CARD_REWARD", "card:HAVOC", "3/3"),
])
def test_id_only_pair_is_grounded_bounded_and_unchanged_by_translation(keys, scene, deck, expect):
    c = make(keys, scene, deck)
    ref = reference(c)
    saved = deepcopy(c)
    r = prepare(c, ref, "EX2-manual")
    assert r["comparison_status"] == "ready_public_conditions"
    assert expect in r["entries"][0]["facts"]
    assert r["version_status"] == "conditional" and not r["same_version_confirmed"]
    assert not r["teacher_consulted"] and r["real_effect_status"] == "not_run"
    assert 0 < r["token_count"] <= 800 and c == saved
    assert not prepare(c, ref, "EX0")["entries"]
    for row in c["actions"]:
        row["label"] = "totally unrelated display name"
    c["actions"].reverse()
    assert r["entries"] == prepare(c, ref, "EX2-manual")["entries"]
    audit = audit_wire_pair(messages([]), messages(r["entries"]), r["entries"])
    assert audit["status"] == "pass" and audit["semantic_effect"] == "unknown"


def test_stoke_offer_not_dark_embrace_and_neow_item_type_is_semantic():
    stoke = {"role": "IRONCLAD", "actions": [{"legal": True, "source": "card:STOKE"}]}
    old = retrieve(stoke, manual_entries(), {"arm": "EX2-manual"})
    assert [e["evidence_id"] for e in old["entries"]] == ["manual-hand-exchange-offer"]
    stoke["actions"][0].update(source="card:KINDLING", label="添柴")
    assert not retrieve(stoke, manual_entries(), {"arm": "EX2-manual"})["entries"]
    opened = make(OPENING, "EVENT", "card:STRIKE_IRONCLAD")
    opened["actions"][0].update(source="card:NEOWS_TORMENT", label="涅奥的苦痛")
    assert prepare(opened, reference(opened), "EX2-manual")["comparison_status"] == "blocked"


def test_absent_reference_and_cross_version_fall_back_to_actual_state_only():
    c = make(EXHAUST, "CARD_REWARD", "card:OTHER")
    only_state = prepare(c, {}, "EX2-manual")
    assert "1/3" in only_state["text"] and "主宰依赖易伤" not in only_state["text"]
    ref = reference(c)
    c["game_build"] = "different"
    assert prepare(c, ref, "EX2-manual")["version_status"] == "mismatch"
    assert "主宰依赖易伤" not in prepare(c, ref, "EX2-manual")["text"]
    c["game_build"] = None
    ref["entries"][0]["level"] = 7
    assert "主宰依赖易伤" not in prepare(c, ref, "EX2-manual")["text"]
    assert not prepare(c, {**ref, "applicability": "matched"}, "EX2-manual")[
        "same_version_confirmed"]


def test_required_current_facts_reject_no_skip_incomplete_deck_or_hp():
    c = make(VULNERABLE, "CARD_REWARD", "card:TREMBLE")
    c["actions"][-1]["legal"] = False
    assert prepare(c, reference(c), "EX2-manual")["comparison_status"] == "blocked"
    c["actions"][-1]["legal"] = True
    c["deck"]["status"] = "partial"
    assert prepare(c, reference(c), "EX2-manual")["reasons"] == ["verified_deck_missing"]
    c = make(CAMP, "REST", "card:ANY")
    c["player"].pop("hp")
    assert prepare(c, None, "EX2-manual")["reasons"] == ["verified_hp_missing"]


def test_wire_rejects_empty_or_wrong_entries_score_or_answer_and_unmatched_state():
    c = make(CAMP, "REST", "card:ANY")
    items = prepare(c, reference(c), "EX2-manual")["entries"]
    assert audit_wire_pair(messages(items), messages(items), items)["status"] == "fail"
    assert audit_wire_pair(messages([]), messages([]), [])["status"] == "fail"
    assert audit_wire_pair(messages([]), messages(items), [])["status"] == "fail"
    assert audit_wire_pair(messages([], {"case": {}}), messages(items), items)["status"] == "fail"
    for change in ({"scores": {"a": 1}}, {"facts": "本屏首选是某牌。"}, {"facts": "x" * 900}):
        evil = [{**items[0], **change}]
        assert audit_wire_pair(messages([]), messages(evil), evil)["status"] == "fail"
    late = audit_wire_pair(messages([], prior="first arm answer"),
                           messages(items, prior="second arm answer"), items)
    assert late["status"] == "pass" and late["prior_assistant_content_differs"]
