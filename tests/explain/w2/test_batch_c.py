"""Batch C: public signatures, calibration, and non-logit rejection."""
import copy

import pytest

from spire_rsi.explain import blind, metrics, splits
from spire_rsi.explain.public import minimal_t4


def base():
    case, rm = minimal_t4()
    q, m = blind.make_question(case, "t4-c")
    short = {key: i for i, key in m["by_id"].items()}
    p = blind.seal_prediction(q, {"ordered_prediction": [short[rm[0]]]})
    teacher = {"case_id": case["case_id"], "allowed_keys": list(rm.values()),
               "ordered_keys": [rm[2], rm[0], rm[1]], "top_key": rm[2],
               "scores": {rm[0]: -1.2, rm[1]: -2.7, rm[2]: 0}}
    return p, m, rm, teacher


@pytest.mark.parametrize(("kind", "scale"), [("prob", None), ("pwin", None), ("value", None),
                                               ("logit", {"unmatched": "scales"})])
def test_non_logit_retains_only_confirmed_top(kind, scale):
    p, m, _, t = base()
    r = metrics.score(p, {**t, "score_kind": kind, "score_scale": scale}, m)
    assert r["stratum"] == "incomparable_scale" and r["strict_hit"] == 0
    assert r["regret"] is r["margin"] is None


@pytest.mark.parametrize(("value", "stratum"), [(None, "missing_scores"), (float("nan"),
                          "invalid_scores"), (float("inf"), "invalid_scores"),
                          ({"prob": .7}, "missing_scores"), (True, "invalid_scores")])
def test_missing_invalid_or_absent_logits(value, stratum):
    p, m, keys, t = base()
    t["scores"][keys[1]] = value
    r = metrics.score(p, t, m)
    assert r["stratum"] == stratum and r["margin"] is None and r["strict_hit"] == 0


@pytest.mark.parametrize(("score_type", "extra", "expected"), [
    ("display_only", {}, "incomparable_scale"),
    ("unavailable", {}, "incomparable_scale"),
    (None, {}, "incomparable_scale"),
    ("prob", {"score_kind": "logit"}, "incomparable_scale"),
    ("logit", {"score_kind": "prob"}, "incomparable_scale"),
    ("logit", {"same_scale": False}, "incomparable_scale"),
    ("logit", {"guard_rewritten": True}, "guard_rewrite"),
    ("logit", {"score_kind": "logit", "score_origin": "native_reply"}, "strong"),
    ("logit", {"layer": "client"}, "incomparable_scale"),
])
def test_w3_normalized_scores_are_not_relabelled(score_type, extra, expected):
    from spire_rsi.explain.teacher import normalize

    p, m, _, raw = base()
    h = "1" * 64
    frame = {"case_id": raw["case_id"], "action_keys": raw["allowed_keys"], "source_digest": h}
    layer = extra.get("layer", "advisor")
    reply = {**raw, "layer": layer, "source_digest": h, "banned": {}, "score_type": score_type,
             **extra}
    t = normalize(frame, reply, history_status="fixture", layer=layer)
    if layer == "client":
        assert t["same_scale"] is False and all(v is None for v in t["scores"].values())
    result = metrics.score(p, t, m)
    assert result["strict_hit"] == 0 and result["stratum"] == expected
    if expected == "strong":
        assert result["margin"] == result["regret"] == 1.2
    else:
        assert result["margin"] is result["regret"] is None


def test_declared_logit_and_remaining_order_conflict():
    p, m, keys, t = base()
    t["scores"] = {k: {"prob": .123, "logit": v} for k, v in t["scores"].items()}
    scored = metrics.score(p, t, m)
    assert scored["regret"] == 1.2 and scored["skip_case"]
    assert metrics.aggregate([scored])["skip_recall"] == {"n": 1, "value": 0}
    t["ordered_keys"] = [keys[2], keys[1], keys[0]]
    assert metrics.score(p, t, m)["stratum"] == "order_score_conflict"


def test_scoring_cohort_matches_teacher_and_guard():
    p, m, row, t = base()
    t["allowed_keys"].remove(row[1])
    with pytest.raises(ValueError, match="legal_set_mismatch"):
        metrics.score(p, t, m)
    t["banned"] = {row[1]: "guard"}
    assert metrics.score(p, t, m)["regret"] == 1.2


def test_public_signature_is_semantic_and_excluded_from_manifest():
    c, _ = minimal_t4()
    another = copy.deepcopy(c)
    another["case_id"] = "different-session"
    another["actions"].reverse()
    another["actions"][0]["label"] = "Skip"
    m = splits.partition([{"case_id": x["case_id"], "public_case": x, "kind": "independent"}
                          for x in [c, another]])
    assert len(set(m["case_to_group"].values())) == 1
    assert "actions" not in m and "public_features" not in m
    changed = copy.deepcopy(c)
    changed["player"]["hp"] = 14
    assert splits.public_signature(c) != splits.public_signature(changed)
    with pytest.raises(ValueError, match="signature_mismatch"):
        splits.partition([{"case_id": "wrong", "public_case": c}])
    with pytest.raises(ValueError, match="main_split_registry_forbidden"):
        splits.partition([{"case_id": "x", "run_group": "x", "test_seeds": ["redacted"]}])


def test_calibration_needs_independent_repeats_and_same_fingerprint():
    rows = [{"group_id": "cal", "pair": ["a", "b"], "fingerprint": "pkg",
             "scores": [{"a": 1, "b": 2}, {"a": 1.01, "b": 2.005}]}]
    cal = metrics.calibrate_direction(rows, fingerprint="pkg", evaluation_groups=["test"])
    assert cal["error_band"] == pytest.approx(.005)
    res = metrics.direction_record({"a": 1, "b": 2}, {"a": 1.005, "b": 2},
                                   ["a", "b"], cal, "pkg")
    assert res["direction"] == "same" and res["delta_gap"] == pytest.approx(.005)
    with pytest.raises(ValueError, match="overlap"):
        metrics.calibrate_direction(rows, fingerprint="pkg", evaluation_groups=["cal"])
    with pytest.raises(ValueError, match="fingerprint"):
        metrics.calibrate_direction(rows, fingerprint="other", evaluation_groups=[])
