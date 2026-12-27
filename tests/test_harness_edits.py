import copy

import pytest

from spire_rsi.harness.edits import (
    EditKind,
    EditOperation,
    HarnessEdit,
    HarnessEditError,
    apply_edit,
    harness_version,
)
from spire_rsi.interfaces import HarnessArtifact


def seed_artifact() -> HarnessArtifact:
    return HarnessArtifact(
        version="seed-v0",
        kind="seed",
        content={
            "prompt": {"system": "Choose one legal action."},
            "skills": {"basic": {"when": "combat", "advice": "prefer lethal"}},
            "memory": {"notes": []},
            "tool_policy": {"allow": ["observe", "step"]},
            "control_flow": {"order": ["observe", "step"]},
            "serializer": {"mode": "default"},
            "retrieval": {"mode": "none"},
        },
    )


def test_set_prompt_creates_content_addressed_child_and_preserves_base() -> None:
    base = seed_artifact()
    before = copy.deepcopy(base.content)
    edit = HarnessEdit(
        kind=EditKind.PROMPT,
        path=("prompt", "system"),
        value="Choose one legal action. Check incoming damage first.",
        rationale="M2-01: visible lethal attack was not blocked",
    )

    candidate = apply_edit(base, edit)

    assert base.content == before
    assert candidate.content != base.content
    assert candidate.content["prompt"]["system"] == edit.value
    assert candidate.parent == "seed-v0"
    assert candidate.kind == "candidate"
    assert candidate.note == "M2-01: visible lethal attack was not blocked"
    assert candidate.version == harness_version(candidate.content)
    assert candidate.version.startswith("h-")


def test_add_then_replace_a_skill_keeps_a_single_parent_chain() -> None:
    base = seed_artifact()
    added = apply_edit(
        base,
        HarnessEdit(
            kind=EditKind.SKILL,
            path=("skills", "block_first"),
            value={"when": "incoming damage is lethal", "advice": "block or kill all attackers"},
        ),
    )
    replaced = apply_edit(
        added,
        HarnessEdit(
            kind=EditKind.SKILL,
            path=("skills", "block_first"),
            value={"when": "incoming damage exceeds current HP", "advice": "prefer block"},
        ),
    )

    assert added.parent == base.version
    assert replaced.parent == added.version
    assert set(base.content["skills"]) == {"basic"}
    assert set(added.content["skills"]) == {"basic", "block_first"}
    assert added.content["skills"]["basic"] == base.content["skills"]["basic"]
    assert replaced.content["skills"]["block_first"]["advice"] == "prefer block"
    assert replaced.content["skills"]["basic"] == added.content["skills"]["basic"]


def test_delete_removes_only_the_target_skill() -> None:
    base = seed_artifact()
    candidate = apply_edit(
        base,
        HarnessEdit(
            kind=EditKind.SKILL,
            path=("skills", "basic"),
            operation=EditOperation.DELETE,
        ),
    )

    assert candidate.content["skills"] == {}
    assert candidate.content["prompt"] == base.content["prompt"]
    assert candidate.parent == base.version


def test_version_is_deterministic_and_changes_with_content() -> None:
    base = seed_artifact()
    edit = HarnessEdit(kind=EditKind.MEMORY, path=("memory", "notes"), value=["note one"])

    first = apply_edit(base, edit)
    second = apply_edit(base, edit)

    assert first.version == second.version
    other = apply_edit(
        base,
        HarnessEdit(kind=EditKind.MEMORY, path=("memory", "notes"), value=["note two"]),
    )
    assert other.version != first.version


@pytest.mark.parametrize(
    ("kind", "path"),
    [
        (EditKind.TOOL_POLICY, ("tool_policy", "max_steps")),
        (EditKind.CONTROL_FLOW, ("control_flow", "order")),
        (EditKind.SERIALIZER, ("serializer", "mode")),
        (EditKind.RETRIEVAL, ("retrieval", "mode")),
    ],
)
def test_each_public_section_can_be_set_by_its_kind(kind: EditKind, path: tuple[str, str]) -> None:
    candidate = apply_edit(
        seed_artifact(),
        HarnessEdit(kind=kind, path=path, value="revised"),
    )

    assert candidate.content[path[0]][path[1]] == "revised"
    assert candidate.parent == "seed-v0"


def test_kind_must_match_the_target_section() -> None:
    with pytest.raises(HarnessEditError, match="must target"):
        HarnessEdit(kind=EditKind.MEMORY, path=("prompt", "system"), value="wrong section")


def test_no_op_is_rejected() -> None:
    base = seed_artifact()
    with pytest.raises(HarnessEditError, match="no-op"):
        apply_edit(
            base,
            HarnessEdit(
                kind=EditKind.RETRIEVAL,
                path=("retrieval", "mode"),
                value="none",
            ),
        )


def test_missing_parent_and_missing_delete_target_are_rejected() -> None:
    base = seed_artifact()
    with pytest.raises(HarnessEditError, match="parent path is absent"):
        apply_edit(
            base,
            HarnessEdit(
                kind=EditKind.SKILL,
                path=("skills", "new", "when"),
                value="combat",
            ),
        )
    with pytest.raises(HarnessEditError, match="delete target is absent"):
        apply_edit(
            base,
            HarnessEdit(
                kind=EditKind.SKILL,
                path=("skills", "missing"),
                operation=EditOperation.DELETE,
            ),
        )


def test_section_root_can_not_be_deleted_and_delete_carries_no_value() -> None:
    with pytest.raises(HarnessEditError, match="root can not be deleted"):
        HarnessEdit(
            kind=EditKind.MEMORY,
            path=("memory",),
            operation=EditOperation.DELETE,
        )
    with pytest.raises(HarnessEditError, match="must not carry"):
        HarnessEdit(
            kind=EditKind.MEMORY,
            path=("memory", "notes"),
            operation=EditOperation.DELETE,
            value=[],
        )


def test_empty_path_is_rejected() -> None:
    with pytest.raises(HarnessEditError, match="non-empty"):
        HarnessEdit(kind=EditKind.PROMPT, path=(), value="x")


def test_forbidden_key_in_new_content_is_rejected() -> None:
    base = seed_artifact()
    with pytest.raises(HarnessEditError, match="resulting artifact is invalid"):
        apply_edit(
            base,
            HarnessEdit(
                kind=EditKind.TOOL_POLICY,
                path=("tool_policy", "hidden"),
                value=["future draw"],
            ),
        )
    assert "hidden" not in base.content["tool_policy"]


def test_non_json_value_is_rejected_at_edit_construction() -> None:
    with pytest.raises(HarnessEditError, match="JSON serializable"):
        HarnessEdit(kind=EditKind.MEMORY, path=("memory", "notes"), value={object()})
