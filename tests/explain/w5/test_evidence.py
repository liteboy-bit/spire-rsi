from __future__ import annotations

import pytest

from spire_rsi.explain.audit import compare
from spire_rsi.explain.evidence import attribution, build, intervention


def fixture():
    case = {
        "case_id": "r", "role": "IRONCLAD", "game_build": "fixture-1",
        "scene": "reward",
        "actions": [
            {"action_key": "A", "label": "A", "verb": "PICK_OFFER_CARD", "legal": True},
            {"action_key": "B", "label": "B", "verb": "PICK_OFFER_CARD", "legal": True},
            {"action_key": "S", "label": "跳过", "verb": "SKIP", "legal": True},
        ],
    }
    teacher = {
        "case_id": "r", "layer": "advisor", "ordered_keys": ["S", "A", "B"],
        "allowed_keys": ["S", "A", "B"], "banned": {}, "forced_key": None,
        "top_key": "S", "scores": {"A": -1.2, "B": -2.7, "S": 0},
    }
    return case, teacher


def test_build_local_distinct_from_teacher_causality():
    case, teacher = fixture()
    report = compare(case, teacher)
    records = build(case, report)
    assert len(records) == 2
    assert {e["delta"] for e in records} == {-1.2, -2.7}
    assert all(e["schema"] == "ex.evidence/1" for e in records)
    assert all(e["scope"] == "same_screen" and e["independent_groups"] == 0 for e in records)
    assert all("不证明网络选择理由" in e["limitations"] for e in records)
    assert build(case, report) == records
    teacher["scores"] = None
    records = build(case, compare(case, teacher))
    assert all(e["delta"] is None for e in records)


def test_incomplete_comparisons_refused():
    case, teacher = fixture()
    report = compare(case, teacher)
    report["comparisons"].pop()
    with pytest.raises(ValueError, match="incomplete"):
        build(case, report)


def observation(pair):
    return {
        "comparison": pair, "pair_id": "fixture-pair",
        "status": "valid", "pre_registered": True, "single_factor_verified": True,
        "same_version_layer_scale": True, "baseline_reproduced": True,
        "calibrated_tolerance": 0.05, "calibration_fingerprint": "fixture",
        "before_allowed": ["A", "B", "S"], "after_allowed": ["A", "B", "S"],
        "before_scores": {"A": -1.2, "B": -2.7, "S": 0},
        "after_scores": {"A": -0.2, "B": -1.7, "S": 0},
    }


def test_t3_common_benefit_not_between_card_reason():
    case, _ = fixture()
    pair = intervention(case, observation(["A", "B"]))
    vs_skip = intervention(case, observation(["A", "S"]))
    assert pair["direction"] == "unchanged" and pair["delta"] == 0
    assert vs_skip["direction"] == "up" and vs_skip["delta"] == 1
    assert attribution(pair, vs_skip) == {
        "status": "withdraw_single_factor_claim", "reason": "common_benefit_vs_skip",
    }


@pytest.mark.parametrize(
    "change,status",
    [
        ({"after_allowed": ["A", "S"]}, "invalid"),
        ({"baseline_reproduced": False}, "unknown"),
        ({"calibration_fingerprint": None}, "unknown"),
        ({"pre_registered": False}, "unknown"),
        ({"same_version_layer_scale": False}, "unknown"),
        ({"after_scores": {"A": float("nan")}}, "unknown"),
    ],
)
def test_invalid_or_unknown_intervention_no_direction(change, status):
    case, _ = fixture()
    inp = observation(["A", "B"])
    inp.update(change)
    result = intervention(case, inp)
    assert result["status"] == status
    assert result["delta"] is None and result["direction"] is None
    assert attribution(result)["status"] == "unknown"
