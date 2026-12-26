"""Static checks for harness artifacts.

These checks are deliberately conservative and cheap. They are not a substitute
for the experiment's held-out protocol, but they catch obvious leakage before a
candidate gets evaluated.
"""

from __future__ import annotations

from typing import Any

from ..interfaces import HarnessArtifact

FORBIDDEN_KEYS = {
    "seed",
    "test_id",
    "test_seed",
    "hidden",
    "hidden_draw",
    "hdraw",
    "rng_state",
    "future",
    "private",
}


def _walk_keys(value: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            keys.add(str(key).lower())
            keys.update(_walk_keys(child))
    elif isinstance(value, (list, tuple)):
        for child in value:
            keys.update(_walk_keys(child))
    return keys


def validate_artifact(artifact: HarnessArtifact) -> list[str]:
    """Return human-readable violations; an empty list means the artifact passes."""

    violations: list[str] = []
    if not artifact.version.strip():
        violations.append("artifact version is empty")
    if not artifact.content:
        violations.append("artifact content is empty")

    overlap = sorted(_walk_keys(artifact.content) & FORBIDDEN_KEYS)
    if overlap:
        violations.append(f"forbidden keys present: {', '.join(overlap)}")
    return violations
