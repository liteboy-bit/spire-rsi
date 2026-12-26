import json

import pytest

from spire_rsi.adaptation import (
    AdaptationChoice,
    FeedbackTrigger,
    StagnationPolicy,
    StagnationTracker,
)


def _round(tracker: StagnationTracker, number: int, promoted: bool = False):
    return tracker.record_round(
        round_id=f"r{number}",
        promoted=promoted,
        evidence_ref=f"ticket-{number}#report1",
    )


def test_policy_validation() -> None:
    with pytest.raises(ValueError):
        StagnationPolicy(review_after=0)
    with pytest.raises(ValueError):
        StagnationPolicy(review_after=4, mandatory_review_after=3)
    with pytest.raises(TypeError):
        StagnationPolicy(review_after=True)


def test_three_stale_rounds_require_a_review_and_block_more_rounds() -> None:
    tracker = StagnationTracker()
    assert _round(tracker, 1) is FeedbackTrigger.NONE
    assert _round(tracker, 2) is FeedbackTrigger.NONE
    assert _round(tracker, 3) is FeedbackTrigger.REVIEW
    assert tracker.rounds_without_progress == 3
    with pytest.raises(RuntimeError):
        _round(tracker, 4)


def test_continue_keeps_the_streak_and_escalates_at_five() -> None:
    tracker = StagnationTracker()
    for number in range(1, 4):
        _round(tracker, number)
    tracker.record_review(
        choice=AdaptationChoice.CONTINUE,
        rationale="one more ablation before widening the harness",
        evidence_ref="review-1",
    )
    assert tracker.rounds_without_progress == 3
    assert _round(tracker, 4) is FeedbackTrigger.NONE
    assert _round(tracker, 5) is FeedbackTrigger.MANDATORY_REVIEW
    with pytest.raises(ValueError):
        tracker.record_review(
            choice=AdaptationChoice.CONTINUE,
            rationale="no change",
            evidence_ref="review-2",
        )


def test_harness_change_resets_the_streak_and_is_recorded() -> None:
    tracker = StagnationTracker()
    for number in range(1, 4):
        _round(tracker, number)
    review = tracker.record_review(
        choice=AdaptationChoice.REVISE_HARNESS,
        rationale="serializer omits current deck composition",
        evidence_ref="review-1",
        change_record="ADAPT-001",
    )
    assert review.change_record == "ADAPT-001"
    assert tracker.rounds_without_progress == 0
    assert _round(tracker, 4) is FeedbackTrigger.NONE


def test_promotion_resets_a_streak_and_duplicate_round_ids_are_rejected() -> None:
    tracker = StagnationTracker()
    _round(tracker, 1)
    _round(tracker, 2)
    assert _round(tracker, 3, promoted=True) is FeedbackTrigger.NONE
    assert tracker.rounds_without_progress == 0
    with pytest.raises(ValueError):
        tracker.record_round(
            round_id="r3",
            promoted=False,
            evidence_ref="again",
        )


def test_stop_closes_the_loop_and_snapshot_is_json_serializable() -> None:
    tracker = StagnationTracker()
    for number in range(1, 4):
        _round(tracker, number)
    tracker.record_review(
        choice=AdaptationChoice.CONTINUE,
        rationale="collect the fifth stale round before stopping",
        evidence_ref="review-1",
    )
    assert _round(tracker, 4) is FeedbackTrigger.NONE
    assert _round(tracker, 5) is FeedbackTrigger.MANDATORY_REVIEW
    tracker.record_review(
        choice=AdaptationChoice.STOP,
        rationale="budget exhausted after mandatory review",
        evidence_ref="review-2",
        change_record="STOP-001",
    )
    assert tracker.stopped
    with pytest.raises(RuntimeError):
        _round(tracker, 6)
    state = tracker.snapshot()
    encoded = json.dumps(state, ensure_ascii=False)
    restored = json.loads(encoded)
    assert restored["pending_trigger"] == "none"
    assert restored["stopped"] is True
    assert restored["reviews"][-1]["choice"] == "stop"
    assert restored["policy"]["review_after"] == 3
