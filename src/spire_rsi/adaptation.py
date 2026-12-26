"""Stagnation feedback policy for the RSI outer loop (M2-00).

The tracker does not decide whether a candidate is better.  It consumes the
promotion decision produced by the statistical gate, blocks further proposals
while a review is pending, and records the selected adaptation.  This keeps a
long run from repeating the same failed edit strategy indefinitely.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any


class FeedbackTrigger(StrEnum):
    """A required response to a sequence of rounds without promotion."""

    NONE = "none"
    REVIEW = "review"
    MANDATORY_REVIEW = "mandatory_review"


class AdaptationChoice(StrEnum):
    """The intervention selected by a stagnation review."""

    CONTINUE = "continue"
    REVISE_HARNESS = "revise_harness"
    REVISE_EVALUATION = "revise_evaluation"
    ESCALATE_MODEL_OR_TEACHER = "escalate_model_or_teacher"
    STOP = "stop"


@dataclass(frozen=True)
class StagnationPolicy:
    """Thresholds for escalating a repeated lack of progress.

    ``review_after`` asks for a review; ``mandatory_review_after`` makes the
    review binding and forbids choosing to continue unchanged.
    """

    review_after: int = 3
    mandatory_review_after: int = 5

    def __post_init__(self) -> None:
        if isinstance(self.review_after, bool) or not isinstance(self.review_after, int):
            raise TypeError("review_after must be an integer")
        if isinstance(self.mandatory_review_after, bool) or not isinstance(
            self.mandatory_review_after, int
        ):
            raise TypeError("mandatory_review_after must be an integer")
        if self.review_after < 1:
            raise ValueError("review_after must be >= 1")
        if self.mandatory_review_after < self.review_after:
            raise ValueError("mandatory_review_after must be >= review_after")


@dataclass(frozen=True)
class RoundRecord:
    """One completed RSI round as judged by the evaluation gate."""

    round_id: str
    promoted: bool
    evidence_ref: str
    note: str = ""
    trigger: FeedbackTrigger = FeedbackTrigger.NONE


@dataclass(frozen=True)
class ReviewRecord:
    """The recorded response to a pending adaptation review."""

    trigger: FeedbackTrigger
    choice: AdaptationChoice
    rationale: str
    evidence_ref: str
    change_record: str
    rounds_without_progress: int


class StagnationTracker:
    """Block further rounds until a no-progress review is recorded."""

    def __init__(self, policy: StagnationPolicy | None = None) -> None:
        self.policy = policy or StagnationPolicy()
        self._rounds: list[RoundRecord] = []
        self._reviews: list[ReviewRecord] = []
        self._round_ids: set[str] = set()
        self._consecutive_no_progress = 0
        self._pending_trigger = FeedbackTrigger.NONE
        self._stopped = False

    @property
    def rounds_without_progress(self) -> int:
        return self._consecutive_no_progress

    @property
    def pending_trigger(self) -> FeedbackTrigger:
        return self._pending_trigger

    @property
    def stopped(self) -> bool:
        return self._stopped

    def record_round(
        self,
        *,
        round_id: str,
        promoted: bool,
        evidence_ref: str,
        note: str = "",
    ) -> FeedbackTrigger:
        """Record the gate outcome and return the required next response.

        A pending review blocks new rounds.  A promotion resets the
        no-progress streak.  Choosing to continue unchanged during a review
        leaves the streak intact, so a later round can still escalate to a
        mandatory review.
        """

        if self._stopped:
            raise RuntimeError("the RSI run has been stopped by a review")
        if self._pending_trigger is not FeedbackTrigger.NONE:
            raise RuntimeError("a stagnation review is pending; record it before another round")
        if not round_id.strip():
            raise ValueError("round_id must not be empty")
        if round_id in self._round_ids:
            raise ValueError(f"duplicate round_id: {round_id}")
        if not evidence_ref.strip():
            raise ValueError("evidence_ref must not be empty")

        self._round_ids.add(round_id)
        if promoted:
            self._consecutive_no_progress = 0
        else:
            self._consecutive_no_progress += 1

        if self._consecutive_no_progress >= self.policy.mandatory_review_after:
            trigger = FeedbackTrigger.MANDATORY_REVIEW
        elif self._consecutive_no_progress == self.policy.review_after:
            trigger = FeedbackTrigger.REVIEW
        else:
            trigger = FeedbackTrigger.NONE

        self._pending_trigger = trigger
        self._rounds.append(
            RoundRecord(
                round_id=round_id,
                promoted=promoted,
                evidence_ref=evidence_ref,
                note=note,
                trigger=trigger,
            )
        )
        return trigger

    def record_review(
        self,
        *,
        choice: AdaptationChoice,
        rationale: str,
        evidence_ref: str,
        change_record: str = "",
    ) -> ReviewRecord:
        """Close a pending review and optionally reset the stagnation streak."""

        if self._pending_trigger is FeedbackTrigger.NONE:
            raise RuntimeError("no stagnation review is pending")
        if not rationale.strip():
            raise ValueError("rationale must not be empty")
        if not evidence_ref.strip():
            raise ValueError("evidence_ref must not be empty")
        if choice is AdaptationChoice.CONTINUE:
            if self._pending_trigger is FeedbackTrigger.MANDATORY_REVIEW:
                raise ValueError("mandatory review requires a change or stopping the run")
        elif not change_record.strip():
            raise ValueError("a change record is required for a non-continue review")

        trigger = self._pending_trigger
        record = ReviewRecord(
            trigger=trigger,
            choice=choice,
            rationale=rationale,
            evidence_ref=evidence_ref,
            change_record=change_record,
            rounds_without_progress=self._consecutive_no_progress,
        )
        self._reviews.append(record)
        self._pending_trigger = FeedbackTrigger.NONE
        if choice is AdaptationChoice.CONTINUE:
            # No intervention was made: keep counting toward the mandatory
            # threshold if the next round also fails to promote a candidate.
            pass
        else:
            self._consecutive_no_progress = 0
            if choice is AdaptationChoice.STOP:
                self._stopped = True
        return record

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable audit state for archival by the caller."""

        return {
            "policy": asdict(self.policy),
            "rounds_without_progress": self._consecutive_no_progress,
            "pending_trigger": self._pending_trigger.value,
            "stopped": self._stopped,
            "rounds": [
                {
                    **asdict(record),
                    "trigger": record.trigger.value,
                }
                for record in self._rounds
            ],
            "reviews": [
                {
                    **asdict(record),
                    "trigger": record.trigger.value,
                    "choice": record.choice.value,
                }
                for record in self._reviews
            ],
        }
