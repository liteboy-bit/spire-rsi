"""Durable candidate lineage and post-update retest records (M2-04).

The archive is a single append-only JSONL ledger.  It connects an immutable
harness snapshot and its rationale to a statistical-gate report, a promotion,
and any later retests.  This module records evidence; it does not run models or
change the gate thresholds.
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..interfaces import HarnessArtifact
from .schema import validate_artifact

LINEAGE_SCHEMA_VERSION = "spire-harness-lineage-v1"
GATE_SCHEMA_VERSION = "spire-statistical-gate-v1"
Clock = Callable[[], str | datetime]


class LineageError(ValueError):
    """A lineage transition or ledger event is invalid."""


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _timestamp(clock: Clock) -> str:
    value = clock()
    if isinstance(value, str):
        if not value.strip():
            raise LineageError("clock returned an empty timestamp")
        return value
    if value.tzinfo is None:
        raise LineageError("clock returned a naive datetime")
    return value.astimezone(UTC).isoformat()


def _json_copy(value: Any, label: str) -> Any:
    try:
        text = json.dumps(value, allow_nan=False, ensure_ascii=False, sort_keys=True)
        return json.loads(text)
    except (TypeError, ValueError) as exc:
        raise LineageError(f"{label} must be JSON serializable") from exc


def _timestamp_value(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LineageError("timestamp must be a non-empty string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise LineageError("timestamp must be ISO 8601") from exc
    if parsed.tzinfo is None:
        raise LineageError("timestamp must include a timezone")
    return value


def _artifact_record(artifact: HarnessArtifact) -> dict[str, Any]:
    if not isinstance(artifact, HarnessArtifact):
        raise LineageError("artifact must be a HarnessArtifact")
    if not isinstance(artifact.version, str):
        raise LineageError("artifact version must be a string")
    if artifact.parent is not None and (
        not isinstance(artifact.parent, str) or not artifact.parent.strip()
    ):
        raise LineageError("artifact parent must be null or a non-empty string")
    if not isinstance(artifact.kind, str) or not artifact.kind.strip():
        raise LineageError("artifact kind must be a non-empty string")
    if not isinstance(artifact.note, str):
        raise LineageError("artifact note must be a string")
    violations = validate_artifact(artifact)
    if violations:
        raise LineageError("invalid artifact: " + "; ".join(violations))
    content = _json_copy(artifact.content, "artifact content")
    if not isinstance(content, dict):
        raise LineageError("artifact content must be an object")
    return {
        "version": artifact.version,
        "parent": artifact.parent,
        "kind": artifact.kind,
        "content": content,
        "note": artifact.note,
    }


def _artifact_from_record(raw: Any) -> HarnessArtifact:
    if not isinstance(raw, Mapping):
        raise LineageError("artifact record must be an object")
    artifact = HarnessArtifact(
        version=raw.get("version"),
        parent=raw.get("parent"),
        kind=raw.get("kind"),
        content=raw.get("content"),
        note=raw.get("note", ""),
    )
    _artifact_record(artifact)
    return artifact


def _require_nonempty_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LineageError(f"{label} must be a non-empty string")
    return value


def _candidate_id(state: dict[str, Any], candidate_id: Any) -> str:
    candidate_id = _require_nonempty_id(candidate_id, "candidate_id")
    if candidate_id not in state["candidates"]:
        raise LineageError(f"unknown candidate: {candidate_id}")
    return candidate_id


class LineageArchive:
    """Persist and replay a single-writer harness lineage ledger."""

    def __init__(self, ledger_path: str | Path, *, clock: Clock = utc_now) -> None:
        self.ledger_path = Path(ledger_path)
        self._clock = clock
        self._events: list[dict[str, Any]] = []
        self._state: dict[str, Any] = {
            "last_sequence": 0,
            "root_id": None,
            "incumbent_id": None,
            "candidates": {},
            "versions": {},
            "evaluations": {},
            "promotions": [],
            "retests": [],
        }
        self._load()

    def _load(self) -> None:
        if not self.ledger_path.exists():
            return
        lines = self.ledger_path.read_text(encoding="utf-8").splitlines()
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                raise LineageError(f"blank lineage event at line {line_number}")
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise LineageError(f"invalid lineage JSON at line {line_number}") from exc
            if not isinstance(event, dict):
                raise LineageError(f"lineage event at line {line_number} is not an object")
            try:
                self._apply(self._state, event)
            except LineageError as exc:
                raise LineageError(f"invalid lineage event at line {line_number}: {exc}") from exc
            self._events.append(event)

    def _new_event(self, event_type: str, **fields: Any) -> dict[str, Any]:
        sequence = len(self._events) + 1
        return {
            "schema_version": LINEAGE_SCHEMA_VERSION,
            "sequence": sequence,
            "event_id": f"evt-{sequence:06d}",
            "event": event_type,
            "recorded_at": _timestamp(self._clock),
            **fields,
        }

    def _append(self, event: dict[str, Any]) -> None:
        candidate_state = copy.deepcopy(self._state)
        self._apply(candidate_state, event)
        line = json.dumps(
            event,
            allow_nan=False,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ) + "\n"
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger_path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
        self._state = candidate_state
        self._events.append(event)

    def _apply(self, state: dict[str, Any], event: Mapping[str, Any]) -> None:
        sequence = event.get("sequence")
        if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
            raise LineageError("event sequence must be a positive integer")
        if sequence != state["last_sequence"] + 1:
            raise LineageError("event sequence must be contiguous")
        if event.get("schema_version") != LINEAGE_SCHEMA_VERSION:
            raise LineageError("unsupported lineage schema")
        if event.get("event_id") != f"evt-{sequence:06d}":
            raise LineageError("event_id does not match sequence")
        _timestamp_value(event.get("recorded_at"))
        event_type = event.get("event")
        if event_type == "root":
            self._apply_root(state, event, sequence)
        elif event_type == "candidate":
            self._apply_candidate(state, event, sequence)
        elif event_type == "evaluation":
            self._apply_evaluation(state, event, sequence)
        elif event_type == "promotion":
            self._apply_promotion(state, event, sequence)
        elif event_type == "retest":
            self._apply_retest(state, event, sequence)
        else:
            raise LineageError(f"unknown lineage event: {event_type!r}")
        state["last_sequence"] = sequence

    def _apply_root(self, state: dict[str, Any], event: Mapping[str, Any], sequence: int) -> None:
        if sequence != 1 or state["candidates"]:
            raise LineageError("root must be the first and only initial event")
        candidate_id = _require_nonempty_id(event.get("candidate_id"), "candidate_id")
        artifact = _artifact_from_record(event.get("artifact"))
        if artifact.parent is not None:
            raise LineageError("root artifact must not have a parent")
        rationale = _require_nonempty_id(event.get("rationale"), "rationale")
        state["root_id"] = candidate_id
        state["incumbent_id"] = candidate_id
        self._store_candidate(state, candidate_id, artifact, rationale, sequence)

    def _apply_candidate(
        self, state: dict[str, Any], event: Mapping[str, Any], sequence: int
    ) -> None:
        if state["root_id"] is None:
            raise LineageError("root must be registered before candidates")
        candidate_id = _require_nonempty_id(event.get("candidate_id"), "candidate_id")
        artifact = _artifact_from_record(event.get("artifact"))
        rationale = _require_nonempty_id(event.get("rationale"), "rationale")
        if artifact.parent is None or artifact.parent not in state["versions"]:
            raise LineageError("candidate parent artifact is not registered")
        self._store_candidate(state, candidate_id, artifact, rationale, sequence)

    def _store_candidate(
        self,
        state: dict[str, Any],
        candidate_id: str,
        artifact: HarnessArtifact,
        rationale: str,
        sequence: int,
    ) -> None:
        if candidate_id in state["candidates"]:
            raise LineageError(f"duplicate candidate id: {candidate_id}")
        if artifact.version in state["versions"]:
            raise LineageError(f"artifact version already registered: {artifact.version}")
        state["candidates"][candidate_id] = {
            "candidate_id": candidate_id,
            "artifact": _artifact_record(artifact),
            "rationale": rationale,
            "registered_sequence": sequence,
            "promoted_sequence": None,
        }
        state["versions"][artifact.version] = candidate_id

    def _apply_evaluation(
        self, state: dict[str, Any], event: Mapping[str, Any], sequence: int
    ) -> None:
        event_id = _require_nonempty_id(event.get("event_id"), "event_id")
        if event_id in state["evaluations"]:
            raise LineageError(f"duplicate evaluation event: {event_id}")
        report = _json_copy(event.get("report"), "gate report")
        if not isinstance(report, dict):
            raise LineageError("gate report must be an object")
        self._validate_gate_report(state, report)
        state["evaluations"][event_id] = {
            "event_id": event_id,
            "sequence": sequence,
            "recorded_at": event["recorded_at"],
            "report": report,
        }

    def _validate_gate_report(self, state: dict[str, Any], report: dict[str, Any]) -> None:
        if report.get("schema_version") != GATE_SCHEMA_VERSION:
            raise LineageError("evaluation must use spire-statistical-gate-v1")
        _candidate_id(state, report.get("baseline_id"))
        rows = report.get("candidates")
        if not isinstance(rows, list) or not rows:
            raise LineageError("gate report must contain candidate rows")
        ids: list[str] = []
        eligible: list[tuple[float, str]] = []
        complete = 0
        for row in rows:
            if not isinstance(row, dict):
                raise LineageError("gate candidate row must be an object")
            candidate_id = _candidate_id(state, row.get("candidate_id"))
            if candidate_id in ids:
                raise LineageError("duplicate candidate row in gate report")
            ids.append(candidate_id)
            decision = row.get("decision")
            row_eligible = row.get("eligible")
            if decision not in {"eligible", "not_eligible", "incomplete"}:
                raise LineageError("gate candidate row has an unknown decision")
            if not isinstance(row_eligible, bool):
                raise LineageError("gate candidate row eligible must be boolean")
            if (decision == "eligible") != row_eligible:
                raise LineageError("gate candidate decision/eligible disagree")
            if decision in {"eligible", "not_eligible"}:
                complete += 1
                primary = row.get("primary")
                if not isinstance(primary, dict):
                    raise LineageError("complete gate row is missing primary result")
                mean = primary.get("mean_difference")
                if isinstance(mean, bool) or not isinstance(mean, (int, float)):
                    raise LineageError("gate row mean_difference must be numeric")
                if row_eligible:
                    eligible.append((float(mean), candidate_id))
            elif "primary" in row:
                raise LineageError("incomplete gate row must not carry a primary result")
        if report.get("baseline_id") in ids:
            raise LineageError("baseline cannot also be a candidate in one gate report")
        if report.get("n_candidates_submitted") != len(rows):
            raise LineageError("gate accepted-candidate count disagrees with rows")
        if report.get("n_candidates_complete") != complete:
            raise LineageError("gate complete-candidate count disagrees with rows")

        expected = None
        if eligible:
            best = max(mean for mean, _ in eligible)
            expected = min(candidate_id for mean, candidate_id in eligible if mean == best)
        if report.get("selected_candidate") != expected:
            raise LineageError("gate selected_candidate disagrees with eligible rows")

    def _apply_promotion(
        self, state: dict[str, Any], event: Mapping[str, Any], sequence: int
    ) -> None:
        candidate_id = _candidate_id(state, event.get("candidate_id"))
        evaluation_id = _require_nonempty_id(event.get("evaluation_id"), "evaluation_id")
        evaluation = state["evaluations"].get(evaluation_id)
        if evaluation is None:
            raise LineageError(f"unknown evaluation: {evaluation_id}")
        candidate = state["candidates"][candidate_id]
        if candidate["promoted_sequence"] is not None:
            raise LineageError("candidate has already been promoted")
        report = evaluation["report"]
        if report["baseline_id"] != state["incumbent_id"]:
            raise LineageError("promotion baseline must be the current incumbent")
        if report["selected_candidate"] != candidate_id:
            raise LineageError("candidate was not selected by this gate report")
        current = state["candidates"][state["incumbent_id"]]
        if candidate["artifact"]["parent"] != current["artifact"]["version"]:
            raise LineageError("candidate parent must equal the current incumbent artifact version")
        candidate["promoted_sequence"] = sequence
        state["incumbent_id"] = candidate_id
        state["promotions"].append(
            {
                "sequence": sequence,
                "recorded_at": event["recorded_at"],
                "evaluation_id": evaluation_id,
                "baseline_id": report["baseline_id"],
                "candidate_id": candidate_id,
            }
        )

    def _apply_retest(
        self, state: dict[str, Any], event: Mapping[str, Any], sequence: int
    ) -> None:
        candidate_id = _candidate_id(state, event.get("candidate_id"))
        evaluation_id = _require_nonempty_id(event.get("evaluation_id"), "evaluation_id")
        evaluation = state["evaluations"].get(evaluation_id)
        if evaluation is None:
            raise LineageError(f"unknown evaluation: {evaluation_id}")
        candidate = state["candidates"][candidate_id]
        promoted_sequence = candidate["promoted_sequence"]
        if promoted_sequence is None:
            raise LineageError("only a previously promoted candidate can be retested")
        subsequent_promotions = [
            item for item in state["promotions"] if item["sequence"] > promoted_sequence
        ]
        if not subsequent_promotions:
            raise LineageError("retest requires at least one subsequent promotion")
        if evaluation["sequence"] <= subsequent_promotions[-1]["sequence"]:
            raise LineageError("retest evaluation must be recorded after the later promotion")
        if any(
            item["candidate_id"] == candidate_id and item["evaluation_id"] == evaluation_id
            for item in state["retests"]
        ):
            raise LineageError("duplicate retest for this candidate/evaluation")
        promotion = next(
            item
            for item in state["promotions"]
            if item["candidate_id"] == candidate_id
            and item["sequence"] == promoted_sequence
        )
        if evaluation["report"]["baseline_id"] != promotion["baseline_id"]:
            raise LineageError("retest baseline must equal the candidate's promotion baseline")
        rows = [
            row
            for row in evaluation["report"]["candidates"]
            if row["candidate_id"] == candidate_id
        ]
        if not rows:
            raise LineageError("retest gate report does not include the candidate")
        row = rows[0]
        retained: bool | None
        if row["decision"] == "incomplete":
            retained = None
        else:
            retained = bool(row["eligible"])
        primary = row.get("primary", {})
        state["retests"].append(
            {
                "sequence": sequence,
                "recorded_at": event["recorded_at"],
                "evaluation_id": evaluation_id,
                "candidate_id": candidate_id,
                "comparator_id": evaluation["report"]["baseline_id"],
                "retained": retained,
                "mean_difference": primary.get("mean_difference"),
                "paired_ci95": primary.get("paired_ci95"),
                "holm_adjusted_p": primary.get("holm_adjusted_p"),
            }
        )

    def register_root(
        self, candidate_id: str, artifact: HarnessArtifact, rationale: str
    ) -> dict[str, Any]:
        event = self._new_event(
            "root",
            candidate_id=candidate_id,
            artifact=_artifact_record(artifact),
            rationale=rationale,
        )
        self._append(event)
        return self.candidate(candidate_id)

    def register_candidate(
        self, candidate_id: str, artifact: HarnessArtifact, rationale: str
    ) -> dict[str, Any]:
        event = self._new_event(
            "candidate",
            candidate_id=candidate_id,
            artifact=_artifact_record(artifact),
            rationale=rationale,
        )
        self._append(event)
        return self.candidate(candidate_id)

    def record_gate(self, report: Mapping[str, Any]) -> str:
        event = self._new_event("evaluation", report=_json_copy(report, "gate report"))
        self._append(event)
        return str(event["event_id"])

    def record_promotion(self, candidate_id: str, evaluation_id: str) -> dict[str, Any]:
        event = self._new_event(
            "promotion",
            candidate_id=candidate_id,
            evaluation_id=evaluation_id,
        )
        self._append(event)
        return copy.deepcopy(self._state["promotions"][-1])

    def record_retest(self, candidate_id: str, evaluation_id: str) -> dict[str, Any]:
        event = self._new_event(
            "retest",
            candidate_id=candidate_id,
            evaluation_id=evaluation_id,
        )
        self._append(event)
        return copy.deepcopy(self._state["retests"][-1])

    @property
    def incumbent_id(self) -> str | None:
        return self._state["incumbent_id"]

    @property
    def event_count(self) -> int:
        return len(self._events)

    def candidate(self, candidate_id: str) -> dict[str, Any]:
        candidate_id = _candidate_id(self._state, candidate_id)
        return copy.deepcopy(self._state["candidates"][candidate_id])

    def ancestors(self, candidate_id: str) -> list[dict[str, Any]]:
        """Return root-to-candidate lineage snapshots."""

        chain: list[dict[str, Any]] = []
        current = self.candidate(candidate_id)
        while True:
            chain.append(current)
            parent = current["artifact"]["parent"]
            if parent is None:
                break
            parent_id = self._state["versions"].get(parent)
            if parent_id is None:
                raise LineageError("lineage references an unregistered parent version")
            current = self.candidate(parent_id)
        chain.reverse()
        return chain

    def retests(self, candidate_id: str | None = None) -> list[dict[str, Any]]:
        if candidate_id is not None:
            _candidate_id(self._state, candidate_id)
        return [
            copy.deepcopy(item)
            for item in self._state["retests"]
            if candidate_id is None or item["candidate_id"] == candidate_id
        ]

    def history(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._events)

    def snapshot(self) -> dict[str, Any]:
        return {
            "schema_version": LINEAGE_SCHEMA_VERSION,
            "event_count": len(self._events),
            **copy.deepcopy(self._state),
        }
