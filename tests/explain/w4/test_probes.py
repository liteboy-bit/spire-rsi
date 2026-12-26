"""All inputs here are artificial and intentionally not a real Calc5/6 frame."""

from copy import deepcopy

import pytest

from spire_rsi.explain import invariants, mutations, probes


def integer(**kwargs):
    return {"type": "int", **kwargs}


def string(**kwargs):
    return {"type": "str", **kwargs}


def pointer(target, identity_column, identity_field="INSTANCE", **kwargs):
    return integer(
        sentinels=[-1],
        ref={
            "kind": "row", "target": target, "identity_column": identity_column,
            "identity_field": identity_field, "identity_sentinels": [""],
            "semantic_fields": kwargs.get("semantic_fields", [identity_field]),
        },
    )


def table(name, columns, identity):
    return {
        "name": name, "columns": columns, "identity": identity,
        "stride": len(columns) * 4, "max_rows": 100,
    }


def sample():
    """A deck plus a three-option reward; the deck's middle card is editable."""
    cards = table("CARDS", {
        "INSTANCE": string(),
        "OWNER": integer(ref={"kind": "instance", "target": "SEATS", "identity_field": "SEAT"}),
        "CARD_ID": integer(ref={"kind": "vocab", "target": "card_ids"}),
        "ZONE": string(choices=["DECK", "OFFER", "HAND", "DISCARD"]),
        "UPGRADE": integer(min=0, max=1),
        "MODIFIER": string(choices=["NONE", "TEMP"]),
        "COST": integer(min=0, max=9, sentinels=[-1]),
        "KIND": string(choices=["ATTACK", "SKILL", "POWER"]),
        "RARITY": string(choices=["BASIC", "COMMON", "RARE"]),
    }, ["INSTANCE"])
    seats = table("SEATS", {
        "SEAT": integer(min=0), "HP": integer(min=0), "MAX_HP": integer(min=1),
        "DECK_COUNT": integer(min=0), "DISCARD_COUNT": integer(min=0),
    }, ["SEAT"])
    creatures = table("CREATURES", {
        "INSTANCE": string(), "MODEL": string(), "HP": integer(min=0), "MAX_HP": integer(min=1),
    }, ["INSTANCE"])
    options = table("OPTIONS", {
        "INSTANCE": string(),
        "REF_ROW": pointer("CARDS", "REF_INSTANCE", semantic_fields=["INSTANCE", "CARD_ID"]),
        "REF_INSTANCE": string(),
    }, ["INSTANCE"])
    refs = table("REFS", {
        "INSTANCE": string(),
        "CARD_ROW": pointer("CARDS", "CARD_INSTANCE"),
        "CARD_INSTANCE": string(),
    }, ["INSTANCE"])
    actions = table("ACTIONS", {
        "ACTION_KEY": string(), "VERB": string(),
        "SRC_ROW": pointer(
            "CARDS", "SRC_INSTANCE",
            semantic_fields=["INSTANCE", "CARD_ID", "UPGRADE", "MODIFIER"],
        ),
        "SRC_INSTANCE": string(), "TARGET_ROW": pointer("CREATURES", "TARGET_INSTANCE"),
        "TARGET_INSTANCE": string(), "LEGAL": {"type": "bool"},
    }, ["ACTION_KEY"])
    catalog = [
        (1, 1, "ATTACK", "BASIC"), (2, 1, "SKILL", "BASIC"),
        (3, 1, "ATTACK", "COMMON"), (4, 2, "POWER", "RARE"),
        (10, 1, "POWER", "COMMON"), (11, 2, "SKILL", "RARE"),
    ]
    profile = {
        "schema": invariants.PROFILE_SCHEMA, "source": "fixture", "profile_id": "toy-t4-v1",
        "version": {
            "game_build": "synthetic", "advisor_version": "synthetic",
            "codec": "named-row-fixture", "device": "cpu", "precision": "fixture",
        },
        "header_bytes": 16,
        "table_count": 6, "tables": [cards, seats, creatures, options, refs, actions],
        "action": {
            "table": "ACTIONS", "key": "ACTION_KEY", "legal": "LEGAL",
            "semantic_fields": list(actions["columns"]),
        },
        "vocab": {"card_ids": [entry[0] for entry in catalog]},
        "catalogs": {"cards": [
            {"key": [cid, upgrade, "NONE"], "values": {
                "COST": max(0, cost - upgrade), "KIND": kind, "RARITY": rarity,
            }}
            for cid, cost, kind, rarity in catalog for upgrade in (0, 1)
        ]},
        "rules": [
            {
                "kind": "lookup", "table": "CARDS", "column": column,
                "keys": ["CARD_ID", "UPGRADE", "MODIFIER"], "catalog": "cards",
            }
            for column in ("COST", "KIND", "RARITY")
        ] + [
            {"kind": "count", "table": "SEATS", "column": "DECK_COUNT",
             "from": "CARDS", "match": {"OWNER": "SEAT"}, "where": {"ZONE": ["DECK"]}},
            {"kind": "count", "table": "SEATS", "column": "DISCARD_COUNT",
             "from": "CARDS", "match": {"OWNER": "SEAT"}, "where": {"ZONE": ["DISCARD"]}},
            {"kind": "range", "table": "SEATS", "column": "HP", "max_column": "MAX_HP"},
            {"kind": "range", "table": "CREATURES", "column": "HP", "max_column": "MAX_HP"},
        ],
        "operators": {
            "delete": {"CARDS": {
                "recompute_complete": True, "zone_column": "ZONE", "zones": ["DECK"],
                "derived_fields": ["SEATS.DECK_COUNT"],
                "remap_fields": ["OPTIONS.REF_ROW", "REFS.CARD_ROW", "ACTIONS.SRC_ROW"],
            }},
            "replace": {"CARDS": {
                "recompute_complete": True, "zone_column": "ZONE", "zones": ["DECK"],
                "fields": ["CARD_ID", "UPGRADE"],
                "derived_fields": ["CARDS.COST", "CARDS.KIND", "CARDS.RARITY"],
                "remap_fields": [],
            }},
        },
    }

    def card(instance, cid, zone):
        _, cost, kind, rarity = next(value for value in catalog if value[0] == cid)
        return {
            "INSTANCE": instance, "OWNER": 0, "CARD_ID": cid, "ZONE": zone,
            "UPGRADE": 0, "MODIFIER": "NONE", "COST": cost, "KIND": kind, "RARITY": rarity,
        }

    def action(key, src, instance, verb):
        return {
            "ACTION_KEY": key, "VERB": verb, "SRC_ROW": src, "SRC_INSTANCE": instance,
            "TARGET_ROW": -1, "TARGET_INSTANCE": "", "LEGAL": True,
        }

    frame = {
        "schema": invariants.SCHEMA, "profile_id": profile["profile_id"],
        "source": "fixture", "version": deepcopy(profile["version"]),
        "case_id": "toy-t4", "source_digest": "artificial-not-a-real-frame",
        "tables": {
            "CARDS": [
                card("deck-first", 1, "DECK"), card("deck-middle", 2, "DECK"),
                card("deck-last", 1, "DECK"), card("offer-a", 10, "OFFER"),
                card("offer-b", 11, "OFFER"),
            ],
            "SEATS": [{"SEAT": 0, "HP": 64, "MAX_HP": 80, "DECK_COUNT": 3, "DISCARD_COUNT": 0}],
            "CREATURES": [
                {"INSTANCE": "target-1", "MODEL": "same", "HP": 10, "MAX_HP": 20},
                {"INSTANCE": "target-2", "MODEL": "same", "HP": 10, "MAX_HP": 20},
            ],
            "OPTIONS": [
                {"INSTANCE": "option-a", "REF_ROW": 3, "REF_INSTANCE": "offer-a"},
                {"INSTANCE": "option-b", "REF_ROW": 4, "REF_INSTANCE": "offer-b"},
            ],
            "REFS": [{"INSTANCE": "ref-last", "CARD_ROW": 2, "CARD_INSTANCE": "deck-last"}],
            "ACTIONS": [
                action("A", 3, "offer-a", "PICK"), action("B", 4, "offer-b", "PICK"),
                action("skip", -1, "", "SKIP"),
            ],
        },
    }
    invariants.refresh_layout(frame, profile)
    return frame, profile


def spec(op="replace", **updates):
    result = {
        "op": op, "pair_id": "toy-pair", "reference_pair": ["A", "skip"], "error_band": 0,
    }
    if op != "noop":
        result.update(table="CARDS", row=1, expected_identity={"INSTANCE": "deck-middle"})
    if op == "replace":
        result["changes"] = {"CARD_ID": 4}
    result.update(updates)
    return result


class FakeBackend:
    """Deterministic fixture scores; these are not outputs of SpireNet."""

    def __init__(self, profile, fault=None):
        self.profile = profile
        self.fault = fault
        self.forward_calls = []
        self.decode_calls = 0

    def encode(self, frame):
        return invariants.canonical(frame)

    def decode(self, payload):
        frame = invariants.strict_loads(payload)
        self.decode_calls += 1
        if self.decode_calls == 2:
            if self.fault == "reorder":
                frame["tables"]["ACTIONS"].reverse()
            if self.fault == "wrong_target":
                frame["tables"]["ACTIONS"][0]["SRC_ROW"] = 4
            if self.fault == "hidden":
                frame["tables"]["CARDS"][0]["HDRAW"] = [1, 2]
        return frame

    def infer(self, frame):
        self.forward_calls.append(invariants.digest(frame))
        changed = any(row["CARD_ID"] == 4 for row in frame["tables"]["CARDS"])
        scores = {"A": -0.2 if changed else -1.2, "B": -2.7, "skip": 0.0}
        if self.fault == "repeat_drift" and len(self.forward_calls) == 2:
            scores["A"] += 0.01
        if self.fault == "near_tie_drift":
            scores["A"] = -0.2 if len(self.forward_calls) != 2 else -0.19
        if self.fault == "inverse_drift" and len(self.forward_calls) == 3:
            scores["A"] += 0.01
        if self.fault == "missing_scores" and changed:
            del scores["B"]
        if self.fault == "nonfinite" and changed:
            scores["A"] = float("nan")
        allowed = ["A", "B", "skip"]
        banned = {}
        top_key, forced = "skip", None
        if self.fault == "guard_change" and changed:
            allowed.remove("skip")
            banned["skip"] = "fixture_guard"
            top_key = "A"
        if self.fault == "forced" and changed:
            top_key = forced = "A"
        order = sorted(scores, key=scores.get, reverse=True)
        if forced is not None:
            order.remove(forced)
            order.insert(0, forced)
        return {
            "status": "pass", "scores": scores,
            "ordered_keys": order,
            "allowed_keys": allowed, "banned": banned, "top_key": top_key,
            "forced_key": forced, "layer": "policy", "score_scale": "logit",
            "model_fingerprint": "fixture-no-model",
        }


def t4_result():
    """W2/W5 integration example: score A rises by 1.0 but skip remains first."""
    frame, profile = sample()
    return probes.compare(frame, spec(), FakeBackend(profile))


def test_good_artificial_frame():
    frame, profile = sample()
    result = invariants.check(frame, profile)
    assert result["valid"] and result["reachability"] == "unknown"
    assert result["allowed_keys"] == ["A", "B", "skip"]
    assert result["action_semantics"]["A"]["SRC_ROW"]["INSTANCE"] == "offer-a"


@pytest.mark.parametrize(("fault", "path", "code"), [
    ("same_name_fk", "REFS[0].CARD_ROW", "reference_identity"),
    ("oob_fk", "OPTIONS[0].REF_ROW", "foreign_key"),
    ("count", "SEATS[0].DECK_COUNT", "stale_derived"),
    ("stale", "CARDS[0].COST", "stale_derived"),
    ("illegal_cost", "CARDS[0].COST", "column_range"),
    ("target", "ACTIONS[0].TARGET_ROW", "reference_identity"),
    ("hp", "SEATS[0].HP", "cross_range"),
    ("hidden", "HDRAW", "hidden_field"),
    ("layout_order", "layout[0].name", "directory"),
    ("overlap", "layout[1].offset", "directory"),
    ("length", "byte_length", "directory"),
    ("unknown_column", "CARDS[0]", "unknown_columns"),
    ("unknown_table", "tables", "unknown_layout"),
    ("duplicate_instance", "CARDS[1]", "duplicate_instance"),
    ("unknown_vocab", "CARDS[0].CARD_ID", "vocab_reference"),
    ("unsupported_ref", "ref", "unknown_reference_type"),
    ("missing_zone_rule", "CARDS[0].COST", "missing_recalculator"),
    ("profile_mismatch", "version", "profile_mismatch"),
    ("nonfinite", "SEATS[0].HP", "non_finite"),
])
def test_bad_frame_reports_field_path(fault, path, code):
    frame, profile = sample()
    t = frame["tables"]
    if fault == "same_name_fk":
        # Same card ID as deck-last, but a different instance.
        t["REFS"][0]["CARD_ROW"] = 0
    elif fault == "oob_fk":
        t["OPTIONS"][0]["REF_ROW"] = 50
    elif fault == "count":
        t["SEATS"][0]["DECK_COUNT"] = 4
    elif fault == "stale":
        t["CARDS"][0]["COST"] = 2
    elif fault == "illegal_cost":
        t["CARDS"][0]["COST"] = -4
    elif fault == "target":
        t["ACTIONS"][0]["TARGET_ROW"] = 1
        t["ACTIONS"][0]["TARGET_INSTANCE"] = "target-1"
    elif fault == "hp":
        t["SEATS"][0]["HP"] = 81
    elif fault == "hidden":
        t["CARDS"][0]["HDRAW"] = [0]
    elif fault == "layout_order":
        frame["layout"][0], frame["layout"][1] = frame["layout"][1], frame["layout"][0]
    elif fault == "overlap":
        frame["layout"][1]["offset"] = 16
    elif fault == "length":
        frame["byte_length"] -= 4
    elif fault == "unknown_column":
        t["CARDS"][0]["X"] = 1
    elif fault == "unknown_table":
        t["CALC_UNKNOWN"] = []
    elif fault == "duplicate_instance":
        t["CARDS"][1]["INSTANCE"] = t["CARDS"][0]["INSTANCE"]
    elif fault == "unknown_vocab":
        t["CARDS"][0]["CARD_ID"] = 99
    elif fault == "unsupported_ref":
        profile["tables"][0]["columns"]["OWNER"]["ref"]["kind"] = "untyped"
    elif fault == "missing_zone_rule":
        t["CARDS"][0]["MODIFIER"] = "TEMP"
    elif fault == "profile_mismatch":
        frame["version"]["codec"] = "unverified-other"
    else:
        t["SEATS"][0]["HP"] = float("nan")
    result = invariants.check(frame, profile)
    assert not result["valid"] and result["status"] == "fail"
    assert result["issues"][0]["code"] == code
    assert path in result["issues"][0]["path"]


def test_strict_json():
    with pytest.raises(invariants.ValidationError, match="duplicate_key"):
        invariants.strict_loads('{"a":1,"a":2}')
    with pytest.raises(invariants.ValidationError, match="non_finite"):
        invariants.strict_loads('{"a":NaN}')
    with pytest.raises(invariants.ValidationError, match="non_finite"):
        invariants.strict_loads('{"a":1e400}')


def test_noop_roundtrip():
    frame, profile = sample()
    report = mutations.apply(frame, spec("noop"), profile)
    assert report["valid"] and report["changes"] == []
    assert report["frame"] == frame and report["frame"] is not frame
    restored = mutations.undo(report["frame"], report["inverse"], profile)
    assert restored["valid"] and restored["frame"] == frame


def test_delete_middle_then_insert_and_restore_semantic_references():
    frame, profile = sample()
    before = deepcopy(frame)
    out = mutations.apply(frame, spec("delete"), profile)
    assert out["valid"]
    assert out["old_to_new"]["CARDS"] == [0, None, 1, 2, 3]
    new = out["frame"]
    assert new["tables"]["SEATS"][0]["DECK_COUNT"] == 2
    assert new["tables"]["OPTIONS"][0]["REF_ROW"] == 2
    assert new["tables"]["REFS"][0]["CARD_ROW"] == 1
    assert new["tables"]["ACTIONS"][0]["SRC_ROW"] == 2
    assert out["before"]["action_semantics"] == out["after"]["action_semantics"]
    assert {"requested", "reference_remap", "recomputed"} <= {
        change["reason"] for change in out["changes"]
    }
    assert out["inverse"]["insert"]["value"]["INSTANCE"] == "deck-middle"
    restored = mutations.undo(new, out["inverse"], profile)
    assert restored["valid"] and restored["frame"] == frame == before
    assert new["tables"]["SEATS"][0]["DECK_COUNT"] == 2  # inverse did not mutate input


def test_replace_then_restore_changes_only_declared_and_derived_fields():
    frame, profile = sample()
    result = mutations.apply(frame, spec(), profile)
    assert result["valid"]
    assert result["frame"]["tables"]["CARDS"][1] == {
        **frame["tables"]["CARDS"][1], "CARD_ID": 4, "COST": 2,
        "KIND": "POWER", "RARITY": "RARE",
    }
    assert result["frame"]["tables"]["SEATS"][0]["DECK_COUNT"] == 3
    assert len(result["changes"]) == 4
    assert result["inverse"]["insert"] is None
    assert mutations.undo(result["frame"], result["inverse"], profile)["frame"] == frame


@pytest.mark.parametrize(("mutation_request", "code"), [
    (spec("delete", row=2, expected_identity={"INSTANCE": "deck-last"}), "edited_reference_target"),
    (spec("delete", expected_identity={"INSTANCE": "deck-last"}), "reference_identity"),
    (spec("delete", row=3, expected_identity={"INSTANCE": "offer-a"}), "wrong_zone"),
    (spec(changes={"COST": 0}), "unexpected_change"),
    (spec(changes={"CARD_ID": 2}), "no_change"),
    (spec(changes={"CARD_ID": 999}), "missing_recalculator"),
    (spec("unsafe"), "disabled_operator"),
])
def test_reject_invalid_edits(mutation_request, code):
    frame, profile = sample()
    report = mutations.apply(frame, mutation_request, profile)
    assert not report["valid"] and report["issues"][0]["code"] == code


def test_disable_unverified_recalculation():
    frame, profile = sample()
    profile["operators"]["replace"]["CARDS"]["recompute_complete"] = False
    assert mutations.apply(frame, spec(), profile)["issues"][0]["code"] == "disabled_operator"


def test_inverse_fails_on_tamper_or_wrong_variant():
    frame, profile = sample()
    report = mutations.apply(frame, spec(), profile)
    assert report["valid"]
    inverse = deepcopy(report["inverse"])
    inverse["patches"][0]["restore"] = 999
    assert not mutations.undo(report["frame"], inverse, profile)["valid"]
    assert not mutations.undo(frame, report["inverse"], profile)["valid"]


def test_t4_fixture_direction_margins_and_no_flip():
    result = t4_result()
    assert result["status"] == "pass"
    assert result["source"] == "fixture"
    assert result["before"]["scores"] == {"A": -1.2, "B": -2.7, "skip": 0.0}
    assert result["after"]["scores"] == {"A": -0.2, "B": -2.7, "skip": 0.0}
    assert result["before"]["margin"] == 1.2 and result["after"]["margin"] == 0.2
    assert result["delta_g"] == 1.0 and result["direction"] == "up" and result["flip"] is False
    assert result["verification"]["repeat_max_abs_error"] == 0
    assert result["verification"]["inverse_max_abs_error"] == 0
    assert len(result["calls"]) == 4


@pytest.mark.parametrize("fault", ["reorder", "wrong_target", "hidden"])
def test_codec_failures_never_forward_variant_or_baseline(fault):
    frame, profile = sample()
    backend = FakeBackend(profile, fault)
    report = probes.compare(frame, spec(), backend)
    assert report["status"] == "fail"
    assert backend.forward_calls == []


def test_malformed_base_never_forward():
    frame, profile = sample()
    frame["tables"]["SEATS"][0]["DECK_COUNT"] = 4
    backend = FakeBackend(profile)
    assert probes.compare(frame, spec(), backend)["status"] == "fail"
    assert backend.forward_calls == []


@pytest.mark.parametrize(("fault", "expected_calls", "code"), [
    ("repeat_drift", 2, "baseline_non_deterministic"),
    ("near_tie_drift", 2, "baseline_non_deterministic"),
    ("inverse_drift", 3, "inverse_score_mismatch"),
    ("missing_scores", 4, "invalid_scores"),
    ("nonfinite", 4, "invalid_scores"),
    ("guard_change", 4, "guard_or_legality_changed"),
    ("forced", 4, "guard_or_legality_changed"),
])
def test_teacher_failures_preserve_exclusion(fault, expected_calls, code):
    frame, profile = sample()
    backend = FakeBackend(profile, fault)
    report = probes.compare(frame, spec(), backend)
    assert report["status"] == "fail" and report["validity"] == "invalid"
    assert report["issues"][0]["code"] == code
    assert len(backend.forward_calls) == expected_calls
    assert report["delta_g"] is None and report["flip"] is None


def test_probe_noop_and_delete():
    frame, profile = sample()
    for op in ("noop", "delete"):
        report = probes.compare(frame, spec(op), FakeBackend(profile))
        assert report["status"] == "pass"
        assert report["direction"] == "unchanged" and report["flip"] is False


def test_real_inference_blocked_without_admission():
    frame, profile = sample()
    frame["source"] = profile["source"] = "live_capture_v0115"
    backend = FakeBackend(profile)
    report = probes.compare(frame, spec(), backend)
    assert report["status"] == "blocked" and backend.forward_calls == []
    assert probes.compare(frame, spec(), None)["status"] == "blocked"


def test_batch_id_alignment_no_arrival_order_dependency():
    responses = [{"request_id": rid, "status": "pass"} for rid in ("3", "1", "2")]
    result = probes.align_batch(["1", "2", "3"], responses)
    assert result["status"] == "pass"
    assert [item["request_id"] for item in result["aligned"]] == ["1", "2", "3"]


def test_batch_duplicate_missing_partial_failure():
    result = probes.align_batch(
        ["a", "b", "c", "d"],
        [
            {"request_id": "a", "status": "pass"}, {"request_id": "a", "status": "pass"},
            {"request_id": "b", "status": "fail"}, {"request_id": "x", "status": "pass"},
            {"request_id": "d", "status": "pass"}, {},
        ],
    )
    assert result["status"] == "fail" and result["passed"] == 1 and result["failed"] == 3
    assert [item.get("reason") for item in result["aligned"]] == [
        "duplicate_reply", "backend_failure", "missing_reply", None,
    ]
    assert result["unexpected_ids"] == ["x"] and result["malformed"] == 1


@pytest.mark.parametrize(("op", "field_group", "field"), [
    ("delete", "remap_fields", "REFS.CARD_ROW"),
    ("delete", "derived_fields", "SEATS.DECK_COUNT"),
    ("replace", "derived_fields", "CARDS.RARITY"),
])
def test_undeclared_dependent_field_blocks_all_forward(op, field_group, field):
    frame, profile = sample()
    profile["operators"][op]["CARDS"][field_group].remove(field)
    report = mutations.apply(frame, spec(op), profile)
    assert report["issues"][0]["code"] == "unexpected_change"
    backend = FakeBackend(profile)
    assert probes.compare(frame, spec(op), backend)["status"] == "fail"
    assert backend.forward_calls == []


def test_action_target_same_model_wrong_instance_detected():
    frame, profile = sample()
    a = frame["tables"]["ACTIONS"][0]
    a.update(TARGET_ROW=0, TARGET_INSTANCE="target-1")
    assert invariants.check(frame, profile)["valid"]
    a["TARGET_ROW"] = 1
    report = invariants.check(frame, profile)
    assert report["issues"][0]["code"] == "reference_identity"
    assert report["issues"][0]["path"].endswith(".TARGET_ROW")


def test_bad_row_identity_is_not_overwritten_by_undo():
    frame, profile = sample()
    report = mutations.apply(frame, spec("delete"), profile)
    assert report["valid"]
    bad = deepcopy(report["frame"])
    bad["tables"]["SEATS"][0]["HP"] -= 1
    assert invariants.check(bad, profile)["valid"]
    restored = mutations.undo(bad, report["inverse"], profile)
    assert restored["issues"][0]["code"] == "inverse_mismatch"
