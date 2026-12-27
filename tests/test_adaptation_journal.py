import json
from datetime import UTC, datetime, timedelta

import pytest

from spire_rsi.adaptation import AdaptationChoice, FeedbackTrigger, StagnationPolicy
from spire_rsi.adaptation_journal import AdaptationJournal


class _Clock:
    def __init__(self) -> None:
        self.value = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.value += timedelta(seconds=1)
        return self.value


def _open(tmp_path, **kwargs) -> AdaptationJournal:
    return AdaptationJournal(
        tmp_path / "run.json",
        tmp_path / "ledger.jsonl",
        clock=_Clock(),
        **kwargs,
    )


def test_rounds_are_written_to_both_views_and_resume(tmp_path) -> None:
    journal = _open(tmp_path)
    for number in (1, 2, 3):
        trigger = journal.record_round(
            round_id=f"r{number}",
            promoted=False,
            evidence_ref=f"evidence-{number}",
        )
    assert trigger is FeedbackTrigger.REVIEW
    assert journal.tracker.pending_trigger is FeedbackTrigger.REVIEW

    run = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    ledger = [
        json.loads(line)
        for line in (tmp_path / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert run["revision"] == 3
    assert run["rounds_without_progress"] == 3
    assert run["pending_trigger"] == "review"
    assert run["history"] == ledger
    assert [item["sequence"] for item in ledger] == [1, 2, 3]
    assert all(item["recorded_at"].endswith("+00:00") for item in ledger)

    reopened = _open(tmp_path)
    assert reopened.tracker.rounds_without_progress == 3
    assert reopened.tracker.pending_trigger is FeedbackTrigger.REVIEW
    with pytest.raises(RuntimeError):
        reopened.record_round(round_id="r4", promoted=False, evidence_ref="e4")
    assert len(reopened.history) == 3


def test_review_choice_and_change_record_survive_restart(tmp_path) -> None:
    journal = _open(tmp_path)
    for number in (1, 2, 3):
        journal.record_round(
            round_id=f"r{number}",
            promoted=False,
            evidence_ref=f"evidence-{number}",
        )
    journal.record_review(
        choice=AdaptationChoice.REVISE_HARNESS,
        rationale="the serializer omitted public deck composition",
        evidence_ref="review-1",
        change_record="ADAPT-001",
    )
    run = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert run["pending_trigger"] == "none"
    assert run["rounds_without_progress"] == 0
    assert run["reviews"][-1]["change_record"] == "ADAPT-001"
    assert run["history"][-1]["event"] == "review"

    reopened = _open(tmp_path)
    assert reopened.tracker.rounds_without_progress == 0
    assert reopened.record_round(round_id="r4", promoted=False, evidence_ref="e4") is (
        FeedbackTrigger.NONE
    )


def test_stop_is_persistent_and_blocks_new_rounds(tmp_path) -> None:
    journal = _open(tmp_path)
    for number in (1, 2, 3):
        journal.record_round(round_id=f"r{number}", promoted=False, evidence_ref="e")
    journal.record_review(
        choice=AdaptationChoice.STOP,
        rationale="stop after review",
        evidence_ref="review-1",
        change_record="STOP-001",
    )
    assert journal.tracker.stopped
    reopened = _open(tmp_path)
    assert reopened.tracker.stopped
    with pytest.raises(RuntimeError):
        reopened.record_round(round_id="r4", promoted=False, evidence_ref="e4")


def test_mandatory_review_rejects_continue_without_extra_history(tmp_path) -> None:
    journal = _open(tmp_path)
    for number in (1, 2, 3):
        journal.record_round(round_id=f"r{number}", promoted=False, evidence_ref="e")
    journal.record_review(
        choice=AdaptationChoice.CONTINUE,
        rationale="try one more harness edit",
        evidence_ref="review-1",
    )
    journal.record_round(round_id="r4", promoted=False, evidence_ref="e")
    journal.record_round(round_id="r5", promoted=False, evidence_ref="e")
    with pytest.raises(ValueError):
        journal.record_review(
            choice=AdaptationChoice.CONTINUE,
            rationale="no change",
            evidence_ref="review-2",
        )
    assert journal.tracker.rounds_without_progress == 5
    assert journal.tracker.pending_trigger is FeedbackTrigger.MANDATORY_REVIEW
    run = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert len(run["reviews"]) == 1
    assert run["revision"] == len(journal.history)


def test_ahead_ledger_is_recovered_when_run_json_is_a_prefix(tmp_path) -> None:
    journal = _open(tmp_path)
    journal.record_round(round_id="r1", promoted=False, evidence_ref="e1")
    stale_run = (tmp_path / "run.json").read_text(encoding="utf-8")
    journal.record_round(round_id="r2", promoted=False, evidence_ref="e2")
    (tmp_path / "run.json").write_text(stale_run, encoding="utf-8")

    recovered = _open(tmp_path)
    assert len(recovered.history) == 2
    assert recovered.tracker.rounds_without_progress == 2
    repaired = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert repaired["revision"] == 2
    assert len(repaired["rounds"]) == 2


def test_divergent_ledger_is_rejected_and_policy_mismatch_is_rejected(tmp_path) -> None:
    journal = _open(tmp_path, policy=StagnationPolicy(review_after=2, mandatory_review_after=4))
    journal.record_round(round_id="r1", promoted=False, evidence_ref="e1")
    journal.record_round(round_id="r2", promoted=False, evidence_ref="e2")
    with pytest.raises(ValueError, match="policy differs"):
        _open(tmp_path, policy=StagnationPolicy())
    with pytest.raises(ValueError, match="diverge"):
        ledger_path = tmp_path / "ledger.jsonl"
        rows = ledger_path.read_text(encoding="utf-8").splitlines()
        rows[0] = rows[0].replace('"round_id":"r1"', '"round_id":"different"')
        ledger_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        _open(tmp_path, policy=StagnationPolicy(review_after=2, mandatory_review_after=4))
