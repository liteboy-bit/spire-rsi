"""Glue the statistical gate, harness lineage and stagnation feedback (M2).

M2-03 decides whether a candidate is admissible, M2-04 records immutable
lineage, and M2-00 records the no-progress streak and any review.  Those
components deliberately do not call each other.  This module is the single
outer-loop entry point that consumes a completed gate report, records the
evaluation and optional promotion, then records the round outcome in the
durable adaptation journal.

It does not run models, propose edits or change gate thresholds.  Candidate
construction remains a separate, inspectable step so a failed edit cannot be
silently replaced by an unregistered one.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .adaptation import AdaptationChoice, FeedbackTrigger
from .adaptation_journal import AdaptationJournal
from .harness.lineage import LineageArchive


class OuterLoopError(ValueError):
    """A gate report cannot be recorded as one outer-loop round."""


@dataclass(frozen=True)
class GateRoundResult:
    """Serializable outcome of one gate round."""

    round_id: str
    evaluation_id: str
    baseline_id: str
    selected_candidate: str | None
    promoted: bool
    trigger: FeedbackTrigger
    rounds_without_progress: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "round_id": self.round_id,
            "evaluation_id": self.evaluation_id,
            "baseline_id": self.baseline_id,
            "selected_candidate": self.selected_candidate,
            "promoted": self.promoted,
            "trigger": self.trigger.value,
            "rounds_without_progress": self.rounds_without_progress,
        }


class OuterLoop:
    """Record one gate outcome in lineage, then durably record its feedback.

    The lineage archive is the authority for promotion: a selected candidate
    is promoted only when ``LineageArchive.record_promotion`` accepts it.  A
    pending or terminal stagnation review blocks new rounds before either
    ledger is touched, so an operator must record a review first.

    Writes are intentionally ordered lineage -> stagnation journal.  A crash
    between the two writes leaves a recorded evaluation without its matching
    round; callers can inspect ``status()`` and resume by recording only the
    missing journal round.  The class does not pretend to provide a distributed
    transaction across two independently append-only files.
    """

    def __init__(
        self,
        *,
        journal: AdaptationJournal,
        lineage: LineageArchive,
        baseline_id: str,
    ) -> None:
        if not isinstance(baseline_id, str) or not baseline_id.strip():
            raise OuterLoopError("baseline_id must be non-empty")
        if lineage.incumbent_id is None:
            raise OuterLoopError("lineage has no incumbent")
        if lineage.incumbent_id != baseline_id:
            raise OuterLoopError(
                f"baseline_id {baseline_id!r} is not lineage incumbent "
                f"{lineage.incumbent_id!r}"
            )
        self.journal = journal
        self.lineage = lineage
        self.baseline_id = baseline_id

    @property
    def pending_trigger(self) -> FeedbackTrigger:
        return self.journal.tracker.pending_trigger

    @property
    def stopped(self) -> bool:
        return self.journal.tracker.stopped

    def status(self) -> dict[str, Any]:
        return {
            "incumbent_id": self.lineage.incumbent_id,
            "lineage_events": self.lineage.event_count,
            "rounds_without_progress": self.journal.tracker.rounds_without_progress,
            "pending_trigger": self.pending_trigger.value,
            "stopped": self.stopped,
        }

    def record_gate(
        self,
        *,
        round_id: str,
        report: Mapping[str, Any],
        note: str = "",
    ) -> GateRoundResult:
        """Record one completed finite gate report and its promote/reject result."""

        if not isinstance(round_id, str) or not round_id.strip():
            raise OuterLoopError("round_id must be non-empty")
        if not isinstance(report, Mapping):
            raise OuterLoopError("gate report must be a mapping")
        if self.stopped:
            raise OuterLoopError("the RSI run has been stopped by a review")
        if self.pending_trigger is not FeedbackTrigger.NONE:
            raise OuterLoopError(
                "a stagnation review is pending; record it before another round"
            )
        if report.get("baseline_id") != self.lineage.incumbent_id:
            raise OuterLoopError(
                "gate baseline_id must equal the current lineage incumbent"
            )

        selected = report.get("selected_candidate")
        if selected is not None and (
            not isinstance(selected, str) or not selected.strip()
        ):
            raise OuterLoopError("selected_candidate must be null or a non-empty string")

        # ``record_gate`` validates the candidate rows, their parent links and
        # the selected candidate before the event is appended.  The returned
        # event id is the stable evidence reference used by the journal.
        evaluation_id = self.lineage.record_gate(report)
        promoted = False
        if selected is not None:
            # Lineage itself rejects a parent mismatch or a report whose
            # selection does not match its rows.  Never mark promotion merely
            # because the gate printed a non-null selector.
            self.lineage.record_promotion(selected, evaluation_id)
            promoted = True

        trigger = self.journal.record_round(
            round_id=round_id,
            promoted=promoted,
            evidence_ref=f"lineage:{evaluation_id}",
            note=note,
        )
        return GateRoundResult(
            round_id=round_id,
            evaluation_id=evaluation_id,
            baseline_id=report.get("baseline_id"),
            selected_candidate=selected,
            promoted=promoted,
            trigger=trigger,
            rounds_without_progress=self.journal.tracker.rounds_without_progress,
        )

    def record_review(
        self,
        *,
        choice: AdaptationChoice,
        rationale: str,
        evidence_ref: str,
        change_record: str = "",
    ) -> dict[str, Any]:
        """Record the human or policy response to a pending stagnation review."""

        return self.journal.record_review(
            choice=choice,
            rationale=rationale,
            evidence_ref=evidence_ref,
            change_record=change_record,
        )
