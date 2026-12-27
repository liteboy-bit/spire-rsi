"""Durable audit journal for the stagnation-feedback state machine.

M2-00 requires more than an in-memory tracker: every gate outcome and review
must survive process restarts and leave both a human-readable run JSON and an
append-only ledger.  This module deliberately does not decide promotions or
propose harness edits; the outer loop supplies those decisions.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from spire_rsi.adaptation import (
    AdaptationChoice,
    FeedbackTrigger,
    StagnationPolicy,
    StagnationTracker,
)

RUN_SCHEMA_VERSION = "spire-adaptation-run-v1"
Clock = Callable[[], str | datetime]


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(UTC).isoformat()


def _timestamp(clock: Clock) -> str:
    value = clock()
    if isinstance(value, str):
        if not value.strip():
            raise ValueError("clock returned an empty timestamp")
        return value
    if value.tzinfo is None:
        raise ValueError("clock returned a naive datetime")
    return value.astimezone(UTC).isoformat()


def _load_events(path: Path, *, jsonl: bool) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    if jsonl:
        raw_items = [line for line in text.splitlines() if line.strip()]
        try:
            items = [json.loads(line) for line in raw_items]
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSONL ledger: {path}: {exc}") from exc
    else:
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid run JSON: {path}: {exc}") from exc
        items = payload.get("history")
        if not isinstance(items, list):
            raise ValueError(f"run JSON has no history list: {path}")
    if not all(isinstance(item, dict) for item in items):
        raise ValueError(f"history contains a non-object entry: {path}")
    _validate_sequence(items, path)
    return items


def _validate_sequence(items: list[dict[str, Any]], path: Path) -> None:
    for index, item in enumerate(items, start=1):
        if item.get("sequence") != index:
            raise ValueError(f"non-contiguous sequence at entry {index} in {path}")
        if item.get("event") not in {"round", "review"}:
            raise ValueError(f"unknown event at entry {index} in {path}")
        if not isinstance(item.get("recorded_at"), str) or not item["recorded_at"]:
            raise ValueError(f"missing recorded_at at entry {index} in {path}")


def _is_prefix(shorter: list[dict[str, Any]], longer: list[dict[str, Any]]) -> bool:
    return len(shorter) <= len(longer) and shorter == longer[: len(shorter)]


def _replay(events: list[dict[str, Any]], policy: StagnationPolicy) -> StagnationTracker:
    tracker = StagnationTracker(policy)
    for item in events:
        if item["event"] == "round":
            trigger = tracker.record_round(
                round_id=str(item["round_id"]),
                promoted=bool(item["promoted"]),
                evidence_ref=str(item["evidence_ref"]),
                note=str(item.get("note", "")),
            )
            if trigger.value != item.get("trigger"):
                raise ValueError(
                    f"replayed trigger mismatch for round {item['round_id']}: "
                    f"{trigger.value} != {item.get('trigger')}"
                )
        else:
            record = tracker.record_review(
                choice=AdaptationChoice(str(item["choice"])),
                rationale=str(item["rationale"]),
                evidence_ref=str(item["evidence_ref"]),
                change_record=str(item.get("change_record", "")),
            )
            if record.trigger.value != item.get("trigger"):
                raise ValueError("replayed review trigger mismatch")
    return tracker


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


class AdaptationJournal:
    """Persist every stagnation-policy transition and support exact resume."""

    def __init__(
        self,
        run_path: str | Path,
        ledger_path: str | Path | None = None,
        *,
        policy: StagnationPolicy | None = None,
        run_id: str | None = None,
        clock: Clock = utc_now,
    ) -> None:
        self.run_path = Path(run_path)
        self.ledger_path = (
            Path(ledger_path)
            if ledger_path is not None
            else self.run_path.with_name(f"{self.run_path.stem}.jsonl")
        )
        if self.run_path.resolve() == self.ledger_path.resolve():
            raise ValueError("run JSON and ledger must be different files")
        self._clock = clock
        self._history: list[dict[str, Any]] = []
        self._requested_policy = policy
        self._requested_run_id = run_id
        self._tracker = StagnationTracker(policy)
        self._run_id = run_id or self.run_path.stem
        self._open()

    @property
    def tracker(self) -> StagnationTracker:
        return self._tracker

    @property
    def history(self) -> list[dict[str, Any]]:
        """Return the chronological events (a defensive copy)."""

        return [dict(item) for item in self._history]

    @property
    def run_id(self) -> str:
        return self._run_id

    def _open(self) -> None:
        run_payload: dict[str, Any] | None = None
        if self.run_path.exists():
            run_payload = json.loads(self.run_path.read_text(encoding="utf-8"))
            if not isinstance(run_payload, dict):
                raise ValueError(f"run JSON must be an object: {self.run_path}")
            if run_payload.get("schema_version") != RUN_SCHEMA_VERSION:
                raise ValueError(f"unsupported run schema in {self.run_path}")
        run_events = _load_events(self.run_path, jsonl=False) if run_payload else []
        ledger_events = _load_events(self.ledger_path, jsonl=True)

        if run_events and ledger_events and not (
            _is_prefix(run_events, ledger_events) or _is_prefix(ledger_events, run_events)
        ):
            raise ValueError("run JSON and ledger histories diverge; refusing to choose silently")
        events = (
            run_events
            if len(run_events) >= len(ledger_events)
            else ledger_events
        )

        existing_policy = run_payload.get("policy") if run_payload else None
        if existing_policy is not None:
            stored_policy = StagnationPolicy(**existing_policy)
            if self._requested_policy is not None and self._requested_policy != stored_policy:
                raise ValueError("policy differs from the persisted run policy")
            self._tracker = StagnationTracker(stored_policy)
        if run_payload and run_payload.get("run_id"):
            stored_run_id = str(run_payload["run_id"])
            if self._requested_run_id is not None and self._requested_run_id != stored_run_id:
                raise ValueError(f"run_id differs from persisted run_id: {stored_run_id}")
            self._run_id = stored_run_id

        self._tracker = _replay(events, self._tracker.policy)
        self._history = events
        # A crash can leave one file ahead of the other.  Reconcile only after
        # proving one history is an exact prefix of the other.
        if run_events != events or ledger_events != events:
            self._rewrite_files()

    def record_round(
        self,
        *,
        round_id: str,
        promoted: bool,
        evidence_ref: str,
        note: str = "",
    ) -> FeedbackTrigger:
        """Record the statistical gate outcome and durably persist it."""

        trigger = self._tracker.record_round(
            round_id=round_id,
            promoted=promoted,
            evidence_ref=evidence_ref,
            note=note,
        )
        self._append_event(
            {
                "event": "round",
                "round_id": round_id,
                "promoted": promoted,
                "evidence_ref": evidence_ref,
                "note": note,
                "trigger": trigger.value,
            }
        )
        return trigger

    def record_review(
        self,
        *,
        choice: AdaptationChoice,
        rationale: str,
        evidence_ref: str,
        change_record: str = "",
    ) -> dict[str, Any]:
        """Record a review response and return its serialized audit record."""

        record = self._tracker.record_review(
            choice=choice,
            rationale=rationale,
            evidence_ref=evidence_ref,
            change_record=change_record,
        )
        event = {
            "event": "review",
            "trigger": record.trigger.value,
            "choice": record.choice.value,
            "rationale": record.rationale,
            "evidence_ref": record.evidence_ref,
            "change_record": record.change_record,
            "rounds_without_progress": record.rounds_without_progress,
        }
        self._append_event(event)
        return dict(event)

    def _append_event(self, fields: dict[str, Any]) -> None:
        event = {
            "sequence": len(self._history) + 1,
            "recorded_at": _timestamp(self._clock),
            **fields,
        }
        self._history.append(event)
        # The ledger receives the new row first.  If the run JSON write then
        # fails, reopen sees an exact prefix and repairs the run JSON instead
        # of losing the transition.  Callers must stop on any persistence error.
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n"
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger_path.open("a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
        self._write_run_json()

    def snapshot(self) -> dict[str, Any]:
        state = self._tracker.snapshot()
        return {
            "schema_version": RUN_SCHEMA_VERSION,
            "run_id": self._run_id,
            "revision": len(self._history),
            "updated_at": self._history[-1]["recorded_at"] if self._history else None,
            **state,
        }

    def _run_payload(self) -> dict[str, Any]:
        return {
            **self.snapshot(),
            "history": self._history,
        }

    def _write_run_json(self) -> None:
        run_text = json.dumps(self._run_payload(), ensure_ascii=False, indent=2) + "\n"
        _atomic_write(self.run_path, run_text)

    def _rewrite_files(self) -> None:
        """Write both views atomically after validating a prefix recovery."""

        self._write_run_json()
        ledger_text = "".join(
            json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n"
            for item in self._history
        )
        _atomic_write(self.ledger_path, ledger_text)
