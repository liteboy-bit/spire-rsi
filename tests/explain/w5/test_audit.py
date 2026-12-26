from __future__ import annotations

from copy import deepcopy

import pytest

from spire_rsi.explain.audit import answer_context, compare


def action(key, *, verb="PICK_OFFER_CARD", label=None, target=None, legal=True):
    return {
        "action_key": key, "label": label or key, "verb": verb,
        "target": target, "legal": legal,
    }


def t4(extra=False):
    actions = [action("A"), action("B"), action("S", verb="SKIP")]
    ordered = ["S", "A", "B"]
    scores = {"S": 0, "A": -1.2, "B": -2.7}
    if extra:
        actions.append(action("C"))
        ordered = ["C", "A", "S", "B"]
        scores = {"C": 1.3, "A": 0.4, "S": 0, "B": -2.7}
    return (
        {"case_id": "t4", "actions": actions},
        {
            "case_id": "t4", "layer": "advisor", "ordered_keys": ordered,
            "allowed_keys": ordered, "banned": {}, "forced_key": None,
            "top_key": ordered[0], "scores": scores,
            "history_status": "unknown", "source_digest": "fixture",
        },
    )


def test_t4_full_chinese_and_immutable_inputs():
    case, teacher = t4()
    saved = deepcopy((case, teacher))
    report = compare(case, teacher)
    assert report["status"] == "pass"
    assert report["top_key"] == "S"
    assert report["margin"] == 1.2
    assert report["margin_bucket"] == "strong"
    assert "A 比 B 高 1.5，但两张都排在跳过后面。" in report["text"]
    assert report["comparisons"][1]["score_minus_reference"] == -1.2
    assert report["comparisons"][2]["score_minus_reference"] == -2.7
    case["actions"].reverse()
    assert compare(case, teacher) == report
    case["actions"].reverse()
    assert (case, teacher) == saved


def test_t4_a_above_skip_but_still_not_first():
    case, teacher = t4(extra=True)
    report = compare(case, teacher)
    assert report["allowed_order"] == ["C", "A", "S", "B"]
    assert "A高于跳过，但首选仍是C。" in report["text"]
    assert report["comparisons"][1]["score_minus_reference"] == 0.4
    assert report["comparisons"][1]["score_minus_top"] == -0.9
    assert report["top_key"] == teacher["top_key"]


def test_missing_scores_and_answer_projection():
    case, teacher = t4()
    teacher["scores"] = None
    report = compare(case, teacher)
    assert report["status"] == "pass"
    assert report["margin"] is None
    assert "A 排在 B 前，但两张都排在跳过后面。" in report["text"]
    assert "1.5" not in report["answer_context"]["text"]
    assert all("score" not in row for row in report["answer_context"]["comparisons"])
    teacher["scores"] = {"S": 0, "A": -1.2, "B": -2.7}
    report = compare(case, teacher)
    safe = answer_context(report, include_score_differences=True)
    assert "1.5" in safe["text"]
    assert "score" not in safe["comparisons"][0]


def test_near_tie_and_boundary_and_unflipped_delta():
    case, teacher = t4()
    teacher["scores"]["A"] = -0.2
    report = compare(case, teacher)
    assert report["top_key"] == "S"
    assert report["margin"] == 0.2
    assert report["near_tie_keys"] == ["S", "A"]
    teacher["scores"] = {"S": 0.7, "A": 0.4, "B": 0.0}
    report = compare(case, teacher)
    assert report["margin"] == 0.3
    assert report["near_tie_keys"] == ["S"]


def test_no_reference_without_allowed_skip():
    case, teacher = t4()
    teacher.update(allowed_keys=["A", "B"], top_key="A", banned={"S": "guard"})
    report = compare(case, teacher)
    assert report["status"] == "pass"
    assert report["reference_key"] is None
    assert "禁选项：跳过" in report["text"]
    assert "相对跳过分差" not in report["text"]


def test_no_legal_actions_and_forced():
    case, teacher = t4()
    teacher.update(allowed_keys=[], top_key=None, banned={"A": "x", "B": "x", "S": "x"})
    report = compare(case, teacher)
    assert report["status"] == "blocked"
    assert report["reason"] == "no_legal_action"
    assert report["comparisons"] == []
    case, teacher = t4()
    teacher.update(top_key="A", forced_key="A")
    report = compare(case, teacher)
    assert report["status"] == "pass"
    assert report["top_key"] == "A"
    assert report["ordered_keys"] == ["S", "A", "B"]
    assert report["allowed_order"] == ["S", "A", "B"]
    assert report["allowed_keys"] == ["A", "S", "B"]
    assert report["margin"] is None
    assert "护栏强制" in report["text"]


def test_score_order_conflict_does_not_reorder():
    case, teacher = t4()
    teacher["scores"]["A"] = 2.0
    result = compare(case, teacher)
    assert result["status"] == "pass"
    assert result["top_key"] == "S"
    assert result["score_order_conflict"]
    assert result["margin"] is None
    assert "保留原版首选" in result["text"]


@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        ("ordered_keys", ["S", "A"]),
        ("ordered_keys", ["S", "A", "B", "A"]),
        ("allowed_keys", ["S", "A"]),
        ("allowed_keys", ["S", "A", "B", "X"]),
        ("banned", {"S": "guard"}),
        ("top_key", "B"),
        ("forced_key", "B"),
        ("scores", {"S": float("nan")}),
        ("scores", {"S": float("inf")}),
    ],
)
def test_reject_inconsistent_teachers(field, replacement):
    case, teacher = t4()
    teacher[field] = replacement
    result = compare(case, teacher)
    assert result["status"] == "fail"
    assert result["comparisons"] == []
    assert result["margin"] is None


def test_duplicates_and_unknown_legality_rejected():
    case, teacher = t4()
    case["actions"].append(deepcopy(case["actions"][0]))
    assert compare(case, teacher)["status"] == "fail"
    case, teacher = t4()
    case["actions"][0]["legal"] = None
    assert compare(case, teacher)["status"] == "fail"


def test_eighty_one_actions_and_same_name_targets_remain_distinct():
    case, teacher = t4()
    actions = [
        action(f"a{i}", label="打击", target=f"怪物#{i}")
        for i in range(81)
    ]
    keys = [a["action_key"] for a in actions]
    case["actions"] = actions
    teacher.update(ordered_keys=keys, allowed_keys=keys, scores=None, top_key=keys[0])
    report = compare(case, teacher)
    assert report["status"] == "pass"
    assert len(report["comparisons"]) == 81
    assert len({r["label"] for r in report["comparisons"]}) == 81
    assert "怪物#80" in report["text"]


@pytest.mark.parametrize(
    ("metadata", "reason"),
    [
        ({"score_type": "display_only", "same_scale": True}, "non_logit_or_conflicting_score_type"),
        ({"score_type": "unavailable", "same_scale": True}, "non_logit_or_conflicting_score_type"),
        ({"score_type": None, "same_scale": True}, "non_logit_or_conflicting_score_type"),
        (
            {"score_kind": "logit", "score_type": "display_only", "same_scale": True},
            "non_logit_or_conflicting_score_type",
        ),
        ({"score_type": "logit", "same_scale": False}, "unconfirmed_same_scale"),
        ({"score_type": "logit", "same_scale": None}, "unconfirmed_same_scale"),
        ({"score_type": "logit", "same_scale": 1}, "unconfirmed_same_scale"),
        ({"score_type": "logit"}, "unconfirmed_same_scale"),
        ({"same_scale": False}, "unconfirmed_same_scale"),
        ({"score_type": "logit", "same_scale": True, "score_scale": {}}, "invalid_score_scale"),
        (
            {"score_type": "logit", "same_scale": True, "guard_changed": True},
            "guard_rewrite_or_unknown",
        ),
        ({"guard_rewritten": True}, "guard_rewrite_or_unknown"),
        ({"guard_changed": None}, "guard_rewrite_or_unknown"),
    ],
)
def test_explicit_noncomparable_score_metadata_preserves_order(metadata, reason):
    case, teacher = t4()
    teacher.update(metadata)
    report = compare(case, teacher)
    assert report["status"] == "pass"
    assert report["top_key"] == "S"
    assert report["ordered_keys"] == ["S", "A", "B"]
    assert report["score_reason"] == reason
    assert report["margin"] is None and not report["near_tie_keys"]
    assert not report["score_order_consistent"]
    assert "A 排在 B 前，但两张都排在跳过后面。" in report["text"]
    assert "1.5" not in report["text"]
    assert all(
        row["score_minus_top"] is None and row["score_minus_reference"] is None
        for row in report["comparisons"]
    )
    context = answer_context(report, include_score_differences=True)
    assert "1.5" not in context["text"]


@pytest.mark.parametrize(
    "metadata",
    [
        {},
        {"score_type": "logit", "same_scale": True},
        {"score_kind": "logit", "same_scale": True},
        {
            "score_type": "logit", "score_kind": "logit", "same_scale": True,
            "guard_rewritten": False, "guard_changed": False,
        },
    ],
)
def test_declared_same_scale_logits_and_legacy_fixture(metadata):
    case, teacher = t4()
    teacher.update(metadata)
    report = compare(case, teacher)
    assert report["score_reason"] is None
    assert report["margin"] == 1.2
    assert report["score_order_consistent"] is True
    assert "A 比 B 高 1.5" in report["text"]
