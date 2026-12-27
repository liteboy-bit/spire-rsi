from __future__ import annotations

from pathlib import Path

import pytest

from spire_rsi.adaptation import AdaptationChoice, FeedbackTrigger
from spire_rsi.adaptation_journal import AdaptationJournal
from spire_rsi.harness.lineage import LineageArchive
from spire_rsi.interfaces import HarnessArtifact
from spire_rsi.outer_loop import OuterLoop, OuterLoopError


def fixed_clock() -> str:
    return "2026-12-27T00:00:00+00:00"


def artifact(version: str, parent: str | None = None) -> HarnessArtifact:
    return HarnessArtifact(
        version=version,
        parent=parent,
        kind="seed" if parent is None else "candidate",
        content={"prompt": {"text": version}},
        note=f"snapshot {version}",
    )


def gate_row(candidate_id: str, *, eligible: bool) -> dict:
    if not eligible:
        return {
            "candidate_id": candidate_id,
            "decision": "not_eligible",
            "eligible": False,
            "reasons": ["primary_ci_lower_not_positive"],
            "primary": {
                "metric": "furthest_floor",
                "mean_difference": -0.1,
                "paired_ci95": [-0.5, 0.2],
                "raw_p": 0.5,
                "holm_adjusted_p": 0.5,
            },
        }
    return {
        "candidate_id": candidate_id,
        "decision": "eligible",
        "eligible": True,
        "reasons": [],
        "primary": {
            "metric": "furthest_floor",
            "mean_difference": 1.2,
            "paired_ci95": [0.4, 2.0],
            "raw_p": 0.01,
            "holm_adjusted_p": 0.01,
        },
    }


def gate_report(baseline_id: str, candidate_id: str, *, eligible: bool) -> dict:
    return {
        "schema_version": "spire-statistical-gate-v1",
        "baseline_id": baseline_id,
        "n_candidates_submitted": 1,
        "n_candidates_complete": 1,
        "candidates": [gate_row(candidate_id, eligible=eligible)],
        "selected_candidate": candidate_id if eligible else None,
    }


def build_loop(tmp_path: Path) -> OuterLoop:
    lineage = LineageArchive(tmp_path / "lineage.jsonl", clock=fixed_clock)
    lineage.register_root("root", artifact("v0"), "frozen root")
    lineage.register_candidate("c1", artifact("v1", "v0"), "change")
    journal = AdaptationJournal(
        tmp_path / "adaptation.json",
        tmp_path / "adaptation.jsonl",
        clock=fixed_clock,
    )
    return OuterLoop(journal=journal, lineage=lineage, baseline_id="root")


def test_rejected_rounds_trigger_review_and_block_new_rounds(tmp_path: Path) -> None:
    loop = build_loop(tmp_path)
    report = gate_report("root", "c1", eligible=False)

    for index in range(3):
        result = loop.record_gate(round_id=f"r{index}", report=report)
        assert result.promoted is False
        assert result.rounds_without_progress == index + 1

    assert loop.pending_trigger is FeedbackTrigger.REVIEW
    with pytest.raises(OuterLoopError, match="review is pending"):
        loop.record_gate(round_id="r3", report=report)

    # The journal is the durable authority: a new instance sees the same block.
    reopened = AdaptationJournal(
        tmp_path / "adaptation.json",
        tmp_path / "adaptation.jsonl",
        clock=fixed_clock,
    )
    loop_again = OuterLoop(journal=reopened, lineage=loop.lineage, baseline_id="root")
    assert loop_again.pending_trigger is FeedbackTrigger.REVIEW
    with pytest.raises(OuterLoopError, match="review is pending"):
        loop_again.record_gate(round_id="r3", report=report)

    review = loop_again.record_review(
        choice=AdaptationChoice.REVISE_HARNESS,
        rationale="three rejects used one edit family",
        evidence_ref="lineage:test",
        change_record="ADAPT-008",
    )
    assert review["choice"] == AdaptationChoice.REVISE_HARNESS.value
    assert loop_again.pending_trigger is FeedbackTrigger.NONE

    after_review = loop_again.record_gate(round_id="r3", report=report)
    assert after_review.rounds_without_progress == 1


def test_successful_gate_promotes_and_resets_no_progress_streak(tmp_path: Path) -> None:
    loop = build_loop(tmp_path)
    rejected = gate_report("root", "c1", eligible=False)

    loop.record_gate(round_id="r0", report=rejected)
    result = loop.record_gate(
        round_id="r1",
        report=gate_report("root", "c1", eligible=True),
    )

    assert result.promoted is True
    assert result.selected_candidate == "c1"
    assert loop.lineage.incumbent_id == "c1"
    assert loop.journal.tracker.rounds_without_progress == 0

    with pytest.raises(OuterLoopError, match="baseline_id .* incumbent"):
        loop.record_gate(
            round_id="r2",
            report=gate_report("root", "c1", eligible=True),
        )


def test_rejected_selection_is_not_written_to_journal(tmp_path: Path) -> None:
    loop = build_loop(tmp_path)
    report = gate_report("root", "c1", eligible=False)
    report["selected_candidate"] = "c1"

    with pytest.raises(Exception, match="selected_candidate"):
        loop.record_gate(round_id="r0", report=report)
    assert loop.journal.history == []
    assert loop.lineage.incumbent_id == "root"
