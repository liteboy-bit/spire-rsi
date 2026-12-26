"""Offline W2 checks. All toy fields are authored here, never copied from local runs."""
import json
from copy import deepcopy

import pytest

from spire_rsi.explain.history_groups import audit_wire, group_history, group_import, review_answers


def sample(i="screen1", *, scene="CARD_REWARD", floor=4, hp=39, card="card:DEMO"):
    return {
        "case_id": i, "role": "fixture", "scene": scene, "act": 1, "ascension": 9,
        "floor": floor, "player": {"hp": hp, "max_hp": 51, "gold": 37},
        "deck": {"status": "complete", "total": 2, "counts": [
            {"canonical_id": card, "quantity": 2, "upgrade": 0, "modifiers": []},
        ]},
        "inventory": {"relics": [], "potions": []}, "map": {"status": "unknown"},
        "actions": [
            {"verb": "PICK_OFFER_CARD", "action_key": "a", "source": card, "legal": True},
            {"verb": "SKIP", "action_key": "b", "source": None, "legal": True},
        ],
    }


def row(case, run, session, purpose="primary", priority=0):
    return {"case": case, "run_token": run, "session_token": session,
            "purpose": purpose, "priority": priority}


def test_related_sessions_and_runs_merged_before_selecting_one_primary():
    cases = [
        row(sample("x"), "run-a", "session-a"), row(sample("y", scene="EVENT"), "run-b",
                                                 "session-a", "diagnostic"),
        row(sample("z", scene="REST"), "run-c", "session-c", priority=3),
        row(sample("w", scene="MAP"), "run-c", "session-d", "alternate"),
    ]
    report = group_history(cases)
    assert report["history_screen_count"] == 4 and report["candidate_group_count"] == 2
    assert report["primary_case_ids"] == ["x", "z"] and report["real_independent_eval_groups"] == 0
    decisions = {d["case_id"]: d for d in report["decisions"]}
    assert decisions["x"]["group_id"] == decisions["y"]["group_id"]
    assert decisions["z"]["group_id"] == decisions["w"]["group_id"]
    assert {d["reason"] for d in decisions.values() if not d["counted"]} == {
        "related_diagnostic_not_independent", "alternate_not_additional",
    }
    assert report == group_history(reversed(cases))
    assert "run-a" not in json.dumps(report) and "session-d" not in json.dumps(report)


def test_near_duplicates_ignore_display_names_and_order_not_entity_or_kind():
    first = sample("one")
    dupe = deepcopy(first)
    dupe["case_id"] = "two"
    dupe["actions"].reverse()
    dupe["actions"][0].update(label="other language", action_key="new-id")
    other = sample("different", card="card:OTHER")
    report = group_history([
        row(first, "r1", "s1"), row(dupe, "r2", "s2", priority=1), row(other, "r3", "s3"),
    ])
    assert report["component_count"] == 2
    assert any("near_duplicate_public_projection" in p["link_reasons"]
               and p["near_similarity"] == 1 for p in report["pair_checks"])


def test_missing_context_does_not_establish_state_match_missing_source_blocks():
    one, two = sample("one"), sample("two")
    one["deck"]["status"] = two["deck"]["status"] = "unknown"
    r = group_history([row(one, "", "s"), row(two, "r", "t")])
    assert r["candidate_group_count"] == 1 and r["pair_checks"][0]["near_similarity"] is None
    assert any(x["reason"] == "missing_provenance" for x in r["decisions"])


def test_transitive_component_and_diagnostic_cannot_be_substituted():
    records = [row(sample("a"), "r1", "s1"),
               row(sample("b", scene="REST"), "r2", "s1", "diagnostic"),
               row(sample("c", scene="MAP"), "r2", "s2", priority=3),
               row(sample("d", scene="EVENT"), "r3", "s3", "alternate")]
    r = group_history(records)
    assert r["component_count"] == 2 and r["primary_case_ids"] == ["a"]
    assert r["candidate_group_count"] == 1


def test_import_cross_checks_exact_case_membership_and_stable_pairing():
    cases = [sample("one"), sample("two", scene="REST")]
    indices = [{**row({}, "r1", "s"), "case_id": "one"},
               {**row({}, "r2", "s", "diagnostic"), "case_id": "two"}]
    assert group_import(cases[::-1], indices)["primary_case_ids"] == ["one"]
    for bad in (indices[:1], indices + indices[:1]):
        with pytest.raises(ValueError, match="duplicate_import"):
            group_import(cases, bad)


@pytest.mark.parametrize("bad", [
    {"teacher": {"actual_row": 1}}, {"extra": "private-session-token-99"},
    {"source": {"file_path": "sample"}}, {"label": "C:\\example\\sample.jsonl"},
    {"case_id": "ab" * 16}, {"action_key": "ak_" + "a1" * 16},
    {"note": "pwin=0.97"}, {"history": '{"private": {"logit": 0.4}}'},
    {"nested": {"session": "not-for-model"}}, {"actions": [{"shadow_row": 1}]},
])
def test_exact_wire_messages_reject_common_leaks_without_echo(bad):
    msgs = [{"role": "user", "content": json.dumps(bad)}]
    report = audit_wire(msgs, forbidden_values=["private-session-token-99"])
    assert report["status"] == "fail"
    assert "private-session-token-99" not in str(report)


def test_wire_only_public_body_and_short_options():
    data = {"case": {"actions": [{"action_key": "o1", "label": "跳过", "verb": "SKIP"}]},
            "original_choice": "o1"}
    assert audit_wire([{"role": "user", "content": json.dumps(data)}])["status"] == "pass"
    assert audit_wire([{"role": "user", "content": "ok", "debug": 1}])["status"] == "fail"


def answer(arm, text, **kwargs):
    return {"case_id": "screen1", "arm": arm, "mode": "compare",
            "response_source": "real_model", "status": "pass", "text": text,
            "recommendation": "a", "comparisons": [], **kwargs}


def test_no_answers_or_fixtures_cannot_become_quality_claim():
    c = sample()
    report = review_answers(c)
    assert report["status"] == "blocked" and report["semantic_status"] == "unknown"
    assert report["real_answer_count"] == 0 and not report["texts"]
    fake = answer("EX0", "No answer", response_source="fixture")
    assert review_answers(c, fake)["real_answer_count"] == 0


def test_review_separates_suffix_and_never_scores_unverified_semantics():
    c = sample()
    a = answer("EX0", "文字一。")
    b = answer("EX2-manual", "文字一。条件二。")
    report = review_answers(c, a, b, original_key="a")
    assert report["difference"] == "append_only" and report["new_clauses"] == ["条件二"]
    assert report["semantic_status"] == "unknown"
    assert report["status"] == "requires_human_review" and report["real_answer_count"] == 2
    assert report["texts"]["EX0"] == a["text"] and report["texts"]["EX2-manual"] == b["text"]


def test_skip_margin_map_and_screen_switch_review_without_false_pass():
    c = sample()
    c["actions"][1]["legal"] = False
    bad = answer("EX2-manual", "跳过。分差为0.1。第4层有精英。", recommendation="b")
    report = review_answers(c, answer("EX0", "短。"), bad, original_key="a")
    assert {"unconfirmed_or_changed_recommendation", "check_mention_of_unavailable_skip",
            "check_margin_claim_no_comparable_logits", "check_route_claim_map_incomplete"} <= set(
        report["flags"]
    )
    with pytest.raises(ValueError, match="wrong_case_mode_or_arm"):
        review_answers(c, answer("EX0", "短。", case_id="prior-screen"), bad)

def test_public_modifier_quantity_and_scene_context_affect_signature():
    from spire_rsi.explain.blind import make_question
    from spire_rsi.explain.splits import public_signature

    c = sample()
    c["scene_context"] = {"mode": "standard", "room": "EVENT", "map_position": [1, 2],
                          "map_edges_status": "unknown"}
    c["deck"]["counts"][0]["modifier_amounts"] = [{"canonical_id": "modifier:DEMO", "amount": 2}]
    sig = public_signature(c)
    q, _ = make_question(c, "fixture")
    assert q["deck"]["counts"][0]["modifier_amounts"][0]["amount"] == 2
    assert q["scene_context"]["map_position"] == [1, 2]
    c["deck"]["counts"][0]["modifier_amounts"][0]["amount"] = 1
    assert public_signature(c) != sig
    c["scene_context"]["arbitrary_note"] = "not accepted"
    with pytest.raises(ValueError, match="unregistered_public_scene_context"):
        make_question(c, "fixture")
    del c["scene_context"]["arbitrary_note"]
    c["deck"]["counts"][0]["modifier_amounts"] = {"modifier:DEMO": 1}
    with pytest.raises(ValueError, match="invalid_public_modifier"):
        make_question(c, "fixture")
