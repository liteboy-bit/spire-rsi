from copy import deepcopy

import pytest

from spire_rsi.explain import improve, judge, latency
from spire_rsi.explain.judge import JudgeSpec


def judge_spec():
    return JudgeSpec("fixture-judge-family", "judge-fixture-v1", "fixture-answer-family")


def gold():
    return [
        {
            "group_id": f"gold-fixture-{i}", "split": "gold",
            "a": f"正确证据与条件 {i}", "b": f"严重要素错误 {i}",
            "gold_winner": "a", "gold_severe": ["b"],
            "public_question": "公开构造题",
        } for i in range(12)
    ]


def runner(request, spec):
    assert "gold_winner" not in request and "group_id" not in request
    winner = "left" if "正确" in request["left"] else "right"
    return {
        "winner": winner, "severe": ["right" if winner == "left" else "left"],
        "model_version": spec.model_version, "usage": {"total_tokens": 80},
        "reasoning": "never_save_private",
    }


def test_judge_twice_order_and_fixture_distinct_from_real():
    report = judge.calibrate(gold(), runner, judge_spec())
    assert report["twice_correct"] == 12 and report["severe_misses"] == 0
    assert report["status"] == "pass" and report["real_calibration_status"] == "blocked"
    assert report["accounting"]["requests"] == 24
    assert report["accounting"]["known_total_tokens"] == 1920
    assert "never_save_private" not in str(report)
    assert all(row["outcomes"][0]["winner"] == row["outcomes"][1]["winner"] == "a"
               for row in report["rows"])


def test_judge_left_bias_and_severe_miss_rejected():
    def left(request, spec):
        return {"winner": "left", "severe": [], "model_version": spec.model_version}

    report = judge.calibrate(gold(), left, judge_spec())
    assert report["status"] == "fail"
    assert report["twice_correct"] == 0
    assert report["severe_misses"] == 24


def test_judge_family_and_gold_split_gates():
    spec = JudgeSpec("same", "v1", "same")
    assert judge.calibrate(gold(), runner, spec)["reason"] == "same_model_family"
    rows = gold()
    rows[0]["split"] = "test"
    assert judge.calibrate(rows, runner, judge_spec())["reason"] == "gold_split_required"


def test_judge_no_service_and_no_real_budget():
    assert judge.calibrate(gold(), None, judge_spec())["status"] == "blocked"
    spec = JudgeSpec("family2", "real", "family1", source="real_model")
    assert judge.calibrate(gold(), runner, spec)["reason"] == (
        "judge_budget_or_authorization_missing"
    )


def test_judge_new_pair_swaps_and_manual_disagreement():
    spec = judge_spec()
    cal = judge.calibrate(gold(), runner, spec)
    pair = {"a": "更好", "b": "一般", "group_id": "dev-fixture", "split": "dev"}

    def choose(request, spec):
        return {"winner": "left" if request["left"] == "更好" else "right",
                "severe": [], "model_version": spec.model_version}

    result = judge.evaluate(pair, cal, choose, spec)
    assert result["winner"] == "a" and result["human_final_review_required"]
    assert result["accounting"]["requests"] == 2

    def biased(request, spec):
        return {"winner": "left", "severe": [], "model_version": spec.model_version}

    assert judge.evaluate(pair, cal, biased, spec)["reason"] == "position_disagreement"
    assert judge.evaluate(pair, cal, choose, spec, random_audit=True)["reason"] == (
        "random_manual_review"
    )


def test_judge_tied_and_calibration_changed_go_manual():
    spec = judge_spec()
    cal = judge.calibrate(gold(), runner, spec)
    pair = {"a": "答案甲", "b": "答案乙", "group_id": "new-fixture"}

    def tie(request, spec):
        return {"winner": "tie", "severe": [], "model_version": spec.model_version}

    assert judge.evaluate(pair, cal, tie, spec)["reason"] == "tie_manual_review"
    cal["twice_correct"] = 11
    assert judge.evaluate(pair, cal, tie, spec)["reason"] == "calibration_changed"
    assert judge.evaluate(pair, cal, tie, spec)["accounting"]["requests"] == 0


def test_judge_arm_markers_not_sent():
    with pytest.raises(ValueError, match="invalid_or_identifying_body"):
        judge.anonymize({"a": "EX0: baseline", "b": "改善文本"}, False)


def timing_fixture():
    return [
        {
            "group_id": f"rt-fixture-{i}", "arm": arm, "source": "fixture",
            "model_version": "fixed-fixture", "effort_verified": True,
            "status": "pass", "consumer_verified": True,
            "first_segment_kind": "verified_substantive",
            "display_first_verified_seconds": 2 if arm == "low+EX2" else 4,
            "display_complete_seconds": 5, "proxy_seconds": 1,
            "score": 8.0, "human_reviewed": True, "severe_error": False,
            "total_tokens": 500, "cost": 0.001, "cache_status": "cold",
        }
        for i in range(12) for arm in latency.ARMS
    ]


def test_latency_four_arm_schedule_balances_positions():
    schedule = latency.schedule([f"g{i}" for i in range(12)])
    for position in range(4):
        assert {arm: sum(item["order"][position] == arm for item in schedule)
                for arm in latency.ARMS} == dict.fromkeys(latency.ARMS, 3)


def test_latency_fixture_pass_not_real_and_no_publication():
    result = latency.summarize(timing_fixture())
    assert result["measurement_gate"] == "pass"
    assert result["real_status"] == "blocked"
    assert result["full_factorial_groups"] == 12
    assert result["paired_quality_difference"]["lower"] == 0
    assert result["arms"]["low+EX2"]["verified_first"]["p50"] == 2
    assert not result["publication_approved"]


def test_latency_proxy_or_placeholder_never_counts_first():
    rows = timing_fixture()
    for row in rows:
        row["consumer_verified"] = False
        row["first_segment_kind"] = "placeholder"
    result = latency.summarize(rows)
    assert result["measurement_gate"] == "blocked"
    assert result["arms"]["low+EX2"]["verified_first"]["n"] == 0
    assert result["arms"]["low+EX2"]["proxy_completion"]["p50"] == 1


def test_latency_negative_quality_and_severe_rejected():
    rows = timing_fixture()
    for row in rows:
        if row["arm"] == "low+EX2":
            row["score"] = 7
    rows[0]["severe_error"] = True
    result = latency.summarize(rows)
    assert result["measurement_gate"] == "fail"
    assert result["paired_quality_difference"]["lower"] == -1
    # Main contrast only: a low+EX0 risk remains arm-specific.
    assert result["arms"]["low+EX0"]["n"] == 12


def test_latency_missing_pairs_and_no_fake_coverage():
    rows = timing_fixture()[1:]
    rows[0]["human_reviewed"] = False
    result = latency.summarize(rows)
    assert result["measurement_gate"] == "blocked"
    assert "incomplete_factorial_controls" in result["measurement_reasons"]
    assert result["paired_quality_difference"]["n"] == 11


def proposal_input():
    parent = {"artifact_id": "parent-v0", "values": {
        "summary.references": "always compare skip", "knowledge.damage": "conditional damage",
    }}
    failed = [
        {
            "split": "dev", "group_id": f"failed-dev-{i}", "failed": True,
            "earliest_layer": "compression" if i == 0 else "generation",
            "evidence_ids": [f"dev-evidence-{i}"], "scope": "opening_only",
            "hypothesis": "correct candidate and resource conditions",
            "counterexample": "same-screen option absent", "rollback_if": "old failure returns",
            "suggested_change": {
                "kind": "summary" if i == 0 else "knowledge",
                "target": "summary.references" if i == 0 else "knowledge.damage",
                "before": "always compare skip" if i == 0 else "conditional damage",
                "after": "compare skip only if legal" if i == 0 else "3 fees require 3 energy",
            },
        } for i in range(2)
    ]
    controls = [{"split": "dev", "group_id": f"control-dev-{i}", "failed": False} for i in range(2)]
    return failed, parent, {"controls": controls, "max_samples": 4}


def test_rsi_balanced_samples_and_two_atomic_immutable_changes():
    f, p, limits = proposal_input()
    copy = deepcopy(p)
    report = improve.propose(f, p, limits)
    assert report["sample_count"] == 4
    assert report["failure_count"] == report["control_count"] == 2
    assert len(report["candidates"]) == 2
    assert p == copy
    assert report["requests"] == 0 and not report["published"]
    assert all(c["approval"] == "pending_human" for c in report["candidates"])


def test_rsi_disallows_test_and_protected_targets():
    f, p, limits = proposal_input()
    f[0]["split"] = "test"
    f[1]["suggested_change"]["target"] = "evaluation.score"
    r = improve.propose(f, p, limits)
    assert not r["candidates"] and r["status"] == "blocked"
    assert "split_or_group_not_allowed" in [x["reason"] for x in r["rejected"]]


def validation(candidate):
    return [
        {
            "group_id": f"meta-val-fixture-{i}", "split": "meta-val",
            "candidate_id": candidate["artifact_id"], "source": "fixture",
            "status": "pass", "anonymous": True, "human_reviewed": True, "severe_error": False,
            "baseline_score": 5, "candidate_score": 6 if i < 15 else 5,
            "baseline_covered": True, "candidate_covered": True, "cost": 0,
        } for i in range(24)
    ]


def test_rsi_frozen_fixture_candidate_needs_real_test_human_consumer():
    f, p, limits = proposal_input()
    proposed = improve.propose(f, p, limits)
    reports = [improve.assess(c, validation(c), offline_gate="pass")
               for c in proposed["candidates"]]
    assert all(r["status"] == "pass" and r["real_status"] == "blocked" for r in reports)
    assert all(r["wins"] == 15 for r in reports)
    frozen = improve.freeze(proposed, reports)
    assert frozen["status"] == "pass" and frozen["retest_rounds"] == [2, 5]
    assert len(frozen["discarded"]) == 1 and not frozen["publication_approved"]
    assert frozen["candidate"]["rollback"]["parent"] == "parent-v0"


def test_rsi_no_coverage_regression_and_severe_even_with_wins():
    f, p, limits = proposal_input()
    candidate = improve.propose(f, p, limits)["candidates"][0]
    vals = validation(candidate)
    vals[0]["candidate_covered"] = False
    vals[1]["severe_error"] = True
    result = improve.assess(candidate, vals, offline_gate="pass")
    assert result["status"] == "fail"
    assert {"coverage_regression", "severe_error"} <= set(result["reasons"])
    assert result["wins"] == 15


def test_rsi_insufficient_and_tampered_candidate():
    f, p, limits = proposal_input()
    candidate = improve.propose(f, p, limits)["candidates"][0]
    result = improve.assess(candidate, validation(candidate)[:12], offline_gate="pass")
    assert result["status"] == "blocked"
    candidate["single_change"]["after"] = "other"
    assert "candidate_changed" in improve.assess(
        candidate, validation(candidate), offline_gate="pass"
    )["reasons"]


def test_followups_switch_and_all_four_public_maps(tmp_path):
    from spire_rsi.explain.smoke import run_followups

    result = run_followups(tmp_path / "followups")
    assert result["requests"] == 9 and result["flow_status"] == "pass"
    assert result["real_requests"] == 0 and result["real_status"] == "blocked"
    assert result["screen_switch_cleared"] and result["streamer_evidence_absent"]
    assert result["ledger"][3]["history_messages"] == 6
    maps = result["map_variants"]
    assert "在精英前" in maps[0]["plan"][0]["text"]
    assert "第四个问号前必须经过精英" in maps[1]["plan"][0]["text"]
    assert len(maps[0]["plan"][0]["route"]) == 5
    assert len(maps[1]["plan"][0]["route"]) == 6
    assert "最多 3 个问号" in maps[2]["plan"][0]["text"]
    assert "不代表整局" in maps[2]["plan"][0]["text"]
    assert "route" not in maps[3]["plan"][0]


def test_dev72_is_fixture_three_templates_no_real_groups(tmp_path):
    from spire_rsi.explain.smoke import Budget, demo_study_cases, run

    report = run(
        demo_study_cases(), tmp_path / "dev72", study="EX-09",
        arms=("EX0", "EX1", "EX2"), budget=Budget(max_requests=72),
    )
    assert report["request_count"] == report["completed_turns"] == 72
    assert report["fixture_cases"] == 12 and report["fixture_source_templates"] == 3
    assert report["real_independent_groups"] == 0 and report["real_request_count"] == 0
    assert report["real_effect_status"] == "blocked"
    assert report["known_total_tokens"] == 72 * 130
