"""History import tests use invented non-game records; never read the user's recordings."""
from copy import deepcopy

import pytest

from spire_rsi.explain.history_import import adapt_decision, import_history
from spire_rsi.explain.records import loads


def record(schema="state/v2"):
    card = {"row": 1, "verb": "PICK_OFFER_CARD", "policy_key": "PICK_OFFER_CARD:EXAMPLE",
            "source": {"kind": "card", "id": "EXAMPLE", "instance": 3,
                       "upgraded": 0, "cost": 1}, "target": None, "banned": False,
            "guard_reasons": [], "logit": 37, "prob": .95}
    skip = {"row": 0, "verb": "SKIP", "policy_key": "SKIP",
            "source": {"kind": "CARD_REWARD_ALT", "id": "SKIP", "instance": 0},
            "target": None, "banned": False, "guard_reasons": [], "logit": 29, "prob": .05}
    state = {"schema": schema, "kind": "CARD_REWARD", "role": "IRONCLAD", "mode": "Standard",
             "step": 3, "floor": 2, "act_index": 0, "ascension": 10,
             "run": "abcd0123", "session": "test-local-session",
             "actions": [card, skip], "player": {"hp": 50, "max_hp": 75, "deck_count": 1},
             "deck": [{"id": "EXAMPLE_BASE", "count": 1, "upgraded": 1}],
             "deck_complete": True, "map_pos": [0, 1], "relics": [], "potions": [],
             "public_hash": "untrusted-source-hash", "private_notes": "not-a-public-fact"}
    return {"schema": "decision/v2", "role": "IRONCLAD", "kind": "CARD_REWARD", "step": 3,
            "floor": 2, "run_id": "abcd0123", "mode": "readonly", "snapshot": state,
            "original_row": 1, "shadow_row": 0, "actual_row": 0, "actual_action": "NOT_PUBLIC",
            "actions": [{k: a[k] for k in ("row", "policy_key", "banned")}
                        for a in state["actions"]], "version": 31415}


@pytest.mark.parametrize("schema", ["state/v2", "state/v3"])
def test_original_row_only_and_no_build_or_score_inference(schema):
    raw = record(schema)
    saved = deepcopy(raw)
    x = adapt_decision(raw, case_id="local_case")
    c, t = x["case"], x["teacher"]
    assert raw == saved
    assert c["game_build"] is None and x["reference"]["applicability"] == "unknown"
    assert t["top_key"] == x["local"]["row_to_key"]["1"]
    assert t["ordered_keys"] == list(reversed([x["local"]["row_to_key"][str(i)] for i in (0, 1)]))
    assert t["score_type"] == "unavailable" and t["scores"] is None and not t["same_scale"]
    assert c["map"]["status"] == "unknown" and c["scene_context"]["map_position"] == [0, 1]
    assert c["actions"] == sorted(c["actions"], key=lambda a: a["action_key"])
    assert all("row" not in a and "logit" not in a for a in c["actions"])
    visible = str(c) + str(x["reference"])
    for private in ("31415", "NOT_PUBLIC", "untrusted-source-hash", "test-local-session",
                    "abcd0123", "not-a-public-fact", "original_row", "shadow_row"):
        assert private not in visible


def test_reordering_teacher_does_not_reorder_public_or_reference():
    raw = record()
    before = adapt_decision(raw, case_id="c")
    raw["actions"].reverse()
    raw["snapshot"]["actions"].reverse()
    raw["original_row"] = 0
    after = adapt_decision(raw, case_id="c")
    assert before["case"] == after["case"] and before["reference"] == after["reference"]
    assert before["teacher"]["top_key"] != after["teacher"]["top_key"]


def test_guard_reason_is_exclusion_even_with_false_inner_ban():
    raw = record()
    raw["snapshot"]["actions"][1]["guard_reasons"] = ["any_private_guard_reason"]
    raw["actions"][1]["banned"] = True
    imp = adapt_decision(raw, case_id="c")
    assert len(imp["teacher"]["allowed_keys"]) == 1 and len(imp["teacher"]["banned"]) == 1
    assert "any_private_guard_reason" not in str(imp)


@pytest.mark.parametrize(("where", "key", "value", "reason"), [
    ("record", "schema", "decision/v1", "unknown_decision_schema"),
    ("state", "schema", "state/v4", "unknown_snapshot_schema"),
    ("state", "run", "different", "envelope_state_mismatch"),
    ("state", "step", 4, "envelope_state_mismatch"),
    ("state", "floor", 3, "envelope_state_mismatch"),
    ("record", "original_row", 9, "original_row_unavailable"),
    ("record", "original_row", 0, "original_order_conflict"),
    ("state", "ascension", 0, "outside_study"),
    ("state", "peek", True, "stale_or_peek"),
    ("state", "session", "", "source_unbound"),
    ("action", "policy_key", "PICK_OFFER_CARD:OTHER", "action_id_mismatch"),
    ("action", "row", 0, "duplicate_or_invalid_row"),
    ("action", "row", 3, "noncontiguous_rows"),
    ("action", "target", {"kind": "enemy", "id": "TEST"}, "unexpected_or_unrecorded_target"),
    ("action", "route", [1, 2], "unexpected_route"),
    ("action", "banned", True, "ban_conflict"),
    ("action", "guard_reasons", None, "unknown_guard_reasons"),
    ("outer_action", "banned", None, "unknown_ban"),
])
def test_bad_inputs_rejected(where, key, value, reason):
    raw = record()
    state = raw["snapshot"]
    obj = {"record": raw, "state": state, "action": state["actions"][0],
           "outer_action": raw["actions"][0]}[where]
    obj[key] = value
    with pytest.raises(ValueError, match=reason):
        adapt_decision(raw, case_id="c")


def test_no_first_banned_or_unrepresented_legal_actions():
    raw = record()
    raw["actions"][0]["banned"] = raw["snapshot"]["actions"][0]["banned"] = True
    with pytest.raises(ValueError, match="banned_original"):
        adapt_decision(raw, case_id="c")
    raw = record()
    raw["actions"].pop(0)
    with pytest.raises(ValueError, match="action_lists_do_not_align"):
        adapt_decision(raw, case_id="c")


def test_relic_option_preserves_outer_verb_and_native_entity():
    raw = record("state/v3")
    raw["kind"] = raw["snapshot"]["kind"] = "EVENT"
    a = raw["snapshot"]["actions"][0]
    a.update(row=0, verb="CHOOSE_OPTION", policy_key="CHOOSE_OPTION:EXAMPLE_RELIC",
             source={"kind": "EVENT_OPTION", "id": "RELIC_OPTION",
                     "instance": 0, "item": {"kind": "relic", "id": "EXAMPLE_RELIC",
                                             "instance": 1}})
    raw["snapshot"]["actions"] = [a]
    raw["actions"] = [{k: a[k] for k in ("row", "policy_key", "banned")}]
    raw["original_row"] = 0
    imp = adapt_decision(raw, case_id="c")
    assert imp["case"]["actions"][0]["verb"] == "CHOOSE_OPTION"
    assert imp["case"]["actions"][0]["source"] == "relic:EXAMPLE_RELIC"
    a["source"]["item"]["id"] = "WRONG"
    with pytest.raises(ValueError, match="action_id_mismatch"):
        adapt_decision(raw, case_id="c")


def write_records(root, records, suffix="abcd0123"):
    import json

    root.mkdir(parents=True, exist_ok=True)
    (root / f"run_{suffix}.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records), encoding="utf-8",
    )


def selection(**kwargs):
    return [{"alias": "example", "case_id": "sample-case", "prefix": "abcd", "step": 3,
             "purpose": "primary", "priority": 0, **kwargs}]


def test_batch_isolates_outputs_and_refuses_overwrite(tmp_path):
    src, out = tmp_path / "source", tmp_path / "out"
    write_records(src, [record()])
    report = import_history(src, selection(), out)
    assert report["source_records"] == report["historical_labels"] == 1
    assert not report["model_requests"] and not report["replayable_frames"]
    public = loads((out / "public/cases.json").read_bytes())
    assert "original_row" not in str(public) and "run_token" not in str(public)
    idx, = loads((out / "restricted/index.json").read_bytes())
    assert idx["purpose"] == "primary" and idx["original_row"] == 1
    with pytest.raises(ValueError, match="output_not_empty"):
        import_history(src, selection(), out)
    with pytest.raises(ValueError, match="output_inside_read_only_source"):
        import_history(src, selection(), src / "out")


def test_partial_or_ambiguous_inputs_create_no_outputs(tmp_path):
    src, out = tmp_path / "source", tmp_path / "out"
    write_records(src, [record(), record()])
    with pytest.raises(ValueError, match="nonunique_source_step"):
        import_history(src, selection(), out)
    assert not out.exists()
    write_records(src, [record()], "abcd4567")
    with pytest.raises(ValueError, match="nonunique_source_file"):
        import_history(src, selection(), out)
    assert not out.exists()


@pytest.mark.parametrize("bad", [
    {"prefix": "../abcd"}, {"priority": True}, {"step": False}, {"purpose": "test"},
    {"alias": "../outside"},
])
def test_bad_selector_refused(tmp_path, bad):
    p = tmp_path / "source"
    p.mkdir()
    with pytest.raises(ValueError):
        import_history(p, selection(**bad), tmp_path / "out")


def test_deck_count_mismatch_and_ambiguous_action_not_admitted():
    raw = record()
    raw["snapshot"]["player"]["deck_count"] = 12
    with pytest.raises(ValueError, match="observed_total_mismatch"):
        adapt_decision(raw, case_id="c")
    raw = record()
    a = deepcopy(raw["snapshot"]["actions"][0])
    a["row"] = 0
    raw["snapshot"]["actions"][1] = a
    raw["actions"][1] = {k: a[k] for k in ("row", "policy_key", "banned")}
    with pytest.raises(ValueError, match="ambiguous_action"):
        adapt_decision(raw, case_id="c")


def test_recorded_scene_requires_matching_action_family():
    raw = record()
    raw["kind"] = raw["snapshot"]["kind"] = "REST"
    with pytest.raises(ValueError, match="screen_action_mismatch"):
        adapt_decision(raw, case_id="c")
