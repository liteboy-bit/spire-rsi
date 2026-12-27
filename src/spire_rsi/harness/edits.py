"""Versioned, single-path edits for inspectable harness snapshots (M2-02).

A candidate is produced by applying exactly one operation to one public
harness section.  The base artifact is never mutated, and candidate version
names are content addressed so the same public configuration always receives
the same identity.  Persistence and proof-of-retest lineage are added by the
later archive layer; this module owns only deterministic construction.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from typing import Any

from ..interfaces import HarnessArtifact
from .schema import validate_artifact


class HarnessEditError(ValueError):
    """A proposed single-path harness change is malformed or inadmissible."""


class EditKind(StrEnum):
    """The public harness sections that an RSI proposal may change."""

    PROMPT = "prompt"
    SKILL = "skill"
    MEMORY = "memory"
    TOOL_POLICY = "tool_policy"
    CONTROL_FLOW = "control_flow"
    SERIALIZER = "serializer"
    INFERENCE = "inference"
    RETRIEVAL = "retrieval"


class EditOperation(StrEnum):
    SET = "set"
    DELETE = "delete"


_SECTION_BY_KIND = {
    EditKind.PROMPT: "prompt",
    EditKind.SKILL: "skills",
    EditKind.MEMORY: "memory",
    EditKind.TOOL_POLICY: "tool_policy",
    EditKind.CONTROL_FLOW: "control_flow",
    EditKind.SERIALIZER: "serializer",
    EditKind.INFERENCE: "inference",
    EditKind.RETRIEVAL: "retrieval",
}


@dataclass(frozen=True)
class HarnessEdit:
    """One proposal targeting one JSON path in a harness section.

    ``path`` uses mapping keys only.  A skill is therefore stored beneath the
    ``skills`` mapping by its stable skill id; replacing that mapping with a
    list is itself one edit, but individual list insertion is intentionally
    outside this primitive.  ``value`` is ignored for deletion and is required
    to be JSON serializable for a set operation.
    """

    kind: EditKind
    path: tuple[str, ...]
    operation: EditOperation = EditOperation.SET
    value: Any = None
    rationale: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.kind, EditKind):
            try:
                object.__setattr__(self, "kind", EditKind(self.kind))
            except ValueError as exc:
                raise HarnessEditError(f"unsupported edit kind: {self.kind}") from exc
        if not isinstance(self.operation, EditOperation):
            try:
                object.__setattr__(self, "operation", EditOperation(self.operation))
            except ValueError as exc:
                raise HarnessEditError(f"unsupported edit operation: {self.operation}") from exc
        if not isinstance(self.path, tuple) or not self.path:
            raise HarnessEditError("edit path must be a non-empty tuple of keys")
        if any(not isinstance(part, str) or not part.strip() for part in self.path):
            raise HarnessEditError("edit path keys must be non-empty strings")
        if self.path[0] != _SECTION_BY_KIND[self.kind]:
            raise HarnessEditError(
                f"{self.kind.value} edits must target {_SECTION_BY_KIND[self.kind]!r}"
            )
        if not isinstance(self.rationale, str):
            raise HarnessEditError("rationale must be a string")
        if self.operation is EditOperation.DELETE:
            if len(self.path) < 2:
                raise HarnessEditError("a section root can not be deleted")
            if self.value is not None:
                raise HarnessEditError("delete edits must not carry a value")
        elif self.value is None:
            raise HarnessEditError("set edits require a value")
        else:
            try:
                json.dumps(self.value, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise HarnessEditError("edit value must be JSON serializable") from exc


def harness_version(content: dict[str, Any]) -> str:
    """Return the stable content-addressed identity of a harness snapshot."""

    try:
        canonical = json.dumps(
            content,
            allow_nan=False,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    except (TypeError, ValueError) as exc:
        raise HarnessEditError("harness content must be JSON serializable") from exc
    digest = sha256(canonical.encode("utf-8")).hexdigest()
    return f"h-{digest[:16]}"


def apply_edit(base: HarnessArtifact, edit: HarnessEdit) -> HarnessArtifact:
    """Apply one edit and return an immutable-derived candidate snapshot.

    No persistence happens here.  The caller receives the whole candidate and
    its parent identity; a later archive layer records why it was tested and
    what happened.  A no-op or invalid resulting artifact is rejected.
    """

    base_violations = validate_artifact(base)
    if base_violations:
        raise HarnessEditError("base artifact is invalid: " + "; ".join(base_violations))

    content = copy.deepcopy(base.content)
    current: Any = content
    for key in edit.path[:-1]:
        if not isinstance(current, dict) or key not in current:
            raise HarnessEditError(f"edit parent path is absent: {'/'.join(edit.path[:-1])}")
        current = current[key]
        if not isinstance(current, dict):
            raise HarnessEditError(
                f"edit parent path is not a mapping: {'/'.join(edit.path)}"
            )

    leaf = edit.path[-1]
    if edit.operation is EditOperation.DELETE:
        if leaf not in current:
            raise HarnessEditError(f"delete target is absent: {'/'.join(edit.path)}")
        del current[leaf]
    else:
        if leaf in current and current[leaf] == edit.value:
            raise HarnessEditError("edit is a no-op")
        current[leaf] = copy.deepcopy(edit.value)

    candidate = HarnessArtifact(
        version=harness_version(content),
        parent=base.version,
        kind="candidate",
        content=content,
        note=edit.rationale.strip() or f"{edit.kind.value}:{edit.operation.value}",
    )
    candidate_violations = validate_artifact(candidate)
    if candidate_violations:
        raise HarnessEditError("resulting artifact is invalid: " + "; ".join(candidate_violations))
    if candidate.version == base.version:
        raise HarnessEditError("edit did not produce a new harness version")
    return candidate
