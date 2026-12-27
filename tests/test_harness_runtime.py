import json
from pathlib import Path

import pytest

from spire_rsi.harness.edits import harness_version
from spire_rsi.harness.runtime import (
    HarnessRuntimeError,
    compile_harness,
    load_harness_artifact,
    resolve_observation_mode,
)
from spire_rsi.interfaces import HarnessArtifact

OBSERVATION = """\
DECISION COMBAT (kind_sub=0) step=2
RUN act=1 act_id=Overgrowth floor=2/2 room=Monster ascension=10
COMBAT round=1 side=Player phase=Play
PLAYER Ironclad HP 42/72 block=3 energy=3/3 stars=0 gold=132 turn=1 deck=14
HAND
  card#0 Defend Ironclad [Skill] cost 1 Gain 5 Block. playable
  card#1 Ascenders Bane [Curse] cost -1 not-playable
  card#2 Strike Ironclad [Attack] cost 1 Deal 6 damage. playable
ENEMIES
  creature#1 Vine Shambler HP 64/64 intent: Attack dmg 7 x2
ACTIONS (choose one index):
  [0] END_TURN
  [1] PLAY_CARD Defend Ironclad [Skill] cost 1 Gain 5 Block.
  [2] PLAY_CARD Strike Ironclad [Attack] cost 1 Deal 6 damage.
"""
LABELS = [
    "END_TURN",
    "PLAY_CARD Defend Ironclad [Skill] cost 1 Gain 5 Block.",
    "PLAY_CARD Strike Ironclad [Attack] cost 1 Deal 6 damage.",
]


def _artifact(content: dict, version: str = "h-test") -> HarnessArtifact:
    return HarnessArtifact(version=version, content=content)


def test_d_compiles_prompt_skill_and_memory_without_tools() -> None:
    artifact = _artifact(
        {
            "prompt": {"system": "Compare the immediate damage and block."},
            "skills": {
                "block": {"text": "Do not ignore incoming damage.", "when": "COMBAT"},
                "map": {"text": "Prefer a route with useful rewards.", "when": "NONCOMBAT"},
                "general": "Use only legal actions.",
            },
            "memory": {"notes": ["Attack first when lethal."]},
            "retrieval": {"mode": "kind"},
        }
    )
    runtime = compile_harness(
        artifact,
        arm="D",
        base_system_prompt="BASE",
        observation_mode="default",
    )
    assert runtime.system_prompt.startswith("BASE\n\nHARNESS PROMPT")
    assert "Compare the immediate damage" in runtime.system_prompt
    combat = runtime.user_content(OBSERVATION, LABELS, "COMBAT")
    assert "Do not ignore incoming damage." in combat
    assert "Prefer a route" not in combat
    assert "Use only legal actions." in combat
    assert "MEMORY:" in combat
    assert "DETERMINISTIC TOOL RESULTS" not in combat
    map_content = runtime.user_content(OBSERVATION, LABELS, "MAP")
    assert "Prefer a route" in map_content
    assert "Do not ignore incoming damage." not in map_content


def test_d_rejects_full_harness_sections() -> None:
    artifact = _artifact({"tool_policy": {"tools": ["combat_budget"]}})
    with pytest.raises(HarnessRuntimeError, match="does not allow"):
        compile_harness(artifact, arm="D", base_system_prompt="BASE")


def test_e_tools_use_only_public_numbers_and_action_indices() -> None:
    artifact = _artifact(
        {
            "skills": {"combat": {"text": "Track incoming damage.", "when": "COMBAT"}},
            "tool_policy": {
                "tools": ["combat_budget", "action_inventory"],
                "max_output_chars": 1200,
            },
            "control_flow": {"mode": "single_decision"},
            "serializer": {"observation_mode": "default"},
        }
    )
    runtime = compile_harness(artifact, arm="E", base_system_prompt="BASE")
    evidence = runtime.tool_output(OBSERVATION, LABELS)
    assert "hp=42/72" in evidence
    assert "block=3" in evidence
    assert "energy=3/3" in evidence
    assert "playable_hand=2" in evidence
    assert "incoming_damage=14" in evidence
    assert "incoming_hits=2" in evidence
    assert "unblocked_if_no_further_block=11" in evidence
    assert "total=3 max_index=2 end_turn_index=0" in evidence
    assert "PLAY_CARD:2" in evidence
    user = runtime.user_content(OBSERVATION, LABELS, "COMBAT")
    assert user.startswith(OBSERVATION.strip())
    assert "DETERMINISTIC TOOL RESULTS" in user
    assert "seed" not in evidence.lower()
    assert "rng" not in evidence.lower()
    map_evidence = runtime.tool_output("DECISION MAP\nPLAYER Ironclad HP 60/80", ["TRAVEL"])
    assert "not a COMBAT decision" in map_evidence


def test_kind_retrieval_filters_without_dropping_memory() -> None:
    artifact = _artifact(
        {
            "skills": {
                "combat": {"text": "Combat skill.", "when": "COMBAT"},
                "map": {"text": "Map skill.", "when": "NONCOMBAT"},
            },
            "memory": ["Persistent fact."],
            "retrieval": {"mode": "kind"},
        }
    )
    runtime = compile_harness(artifact, arm="D", base_system_prompt="BASE")
    map_content = runtime.user_content("DECISION MAP", [], "MAP")
    assert "Map skill." in map_content
    assert "Combat skill." not in map_content
    assert "Persistent fact." in map_content


def test_unknown_or_expensive_content_is_rejected() -> None:
    with pytest.raises(HarnessRuntimeError, match="prompt addition"):
        compile_harness(
            _artifact({"prompt": "x" * 4001}),
            arm="D",
            base_system_prompt="BASE",
        )
    with pytest.raises(HarnessRuntimeError, match="does not allow"):
        compile_harness(
            _artifact({"control_flow": {"mode": "single_decision"}}),
            arm="D",
            base_system_prompt="BASE",
        )
    with pytest.raises(HarnessRuntimeError, match="only control_flow"):
        compile_harness(
            _artifact({"control_flow": {"mode": "plan_and_revise"}}),
            arm="E",
            base_system_prompt="BASE",
        )
    with pytest.raises(HarnessRuntimeError, match="unknown deterministic tools"):
        compile_harness(
            _artifact({"tool_policy": {"tools": ["rng_peek"]}}),
            arm="E",
            base_system_prompt="BASE",
        )


def test_forbidden_leakage_key_is_rejected() -> None:
    with pytest.raises(HarnessRuntimeError, match="forbidden keys"):
        compile_harness(
            _artifact({"hidden_draw": [1, 2, 3]}),
            arm="E",
            base_system_prompt="BASE",
        )


def test_serializer_mode_resolution_and_conflict() -> None:
    artifact = _artifact({"serializer": {"observation_mode": "full_public_cards"}})
    assert resolve_observation_mode(artifact) == "full_public_cards"
    assert resolve_observation_mode(artifact, "full_public_cards") == "full_public_cards"
    with pytest.raises(HarnessRuntimeError, match="conflicts"):
        resolve_observation_mode(artifact, "default")


def test_e_inference_budget_and_forced_action_are_public_controls() -> None:
    artifact = _artifact(
        {
            "control_flow": {
                "mode": "single_decision",
                "bypass_forced_actions": True,
            },
            "inference": {
                "default": {
                    "reasoning_effort": "low",
                    "max_tokens": 1024,
                    "timeout_seconds": 60,
                },
                "by_kind": {
                    "COMBAT": {"reasoning_effort": "medium", "max_tokens": 2048},
                },
            },
        }
    )
    runtime = compile_harness(artifact, arm="E", base_system_prompt="BASE")
    assert runtime.inference_budget("COMBAT").reasoning_effort == "medium"
    assert runtime.inference_budget("COMBAT").max_tokens == 2048
    fallback = runtime.inference_budget("EVENT")
    assert fallback.reasoning_effort == "low"
    assert fallback.max_tokens == 1024
    assert fallback.timeout_seconds == 60.0
    assert runtime.select_forced_action(["TRAVEL"]) == 0
    assert runtime.select_forced_action(["TAKE", "TAKE"]) == 0
    assert runtime.select_forced_action(["TAKE", "SKIP"]) is None
    meta = runtime.metadata()
    assert meta["bypass_forced_actions"] is True
    assert meta["inference_by_kind"]["COMBAT"]["max_tokens"] == 2048


def test_forced_action_control_is_off_by_default() -> None:
    artifact = _artifact({"control_flow": {"mode": "single_decision"}})
    runtime = compile_harness(artifact, arm="E", base_system_prompt="BASE")
    assert runtime.select_forced_action(["TRAVEL"]) is None


def test_inference_policy_is_e_only_and_bounded() -> None:
    with pytest.raises(HarnessRuntimeError, match="does not allow"):
        compile_harness(
            _artifact({"inference": {"default": {"reasoning_effort": "low"}}}),
            arm="D",
            base_system_prompt="BASE",
        )
    for bad_default, pattern in [
        ({"reasoning_effort": "turbo"}, "reasoning_effort"),
        ({"max_tokens": 16}, "max_tokens"),
        ({"timeout_seconds": 1}, "timeout_seconds"),
    ]:
        with pytest.raises(HarnessRuntimeError, match=pattern):
            compile_harness(
                _artifact({"inference": {"default": bad_default}}),
                arm="E",
                base_system_prompt="BASE",
            )
    with pytest.raises(HarnessRuntimeError, match="unknown inference decision kind"):
        compile_harness(
            _artifact({"inference": {"by_kind": {"NOT_A_KIND": {}}}}),
            arm="E",
            base_system_prompt="BASE",
        )


def test_loader_enforces_content_addressed_identity(tmp_path: Path) -> None:
    content = {
        "prompt": {"system": "A public instruction."},
        "skills": {},
        "memory": {"notes": []},
    }
    version = harness_version(content)
    path = tmp_path / "artifact.json"
    path.write_text(
        json.dumps({"version": version, "kind": "seed", "content": content}),
        encoding="utf-8",
    )
    loaded = load_harness_artifact(path)
    assert loaded.version == version
    assert loaded.content == content

    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps({"version": "h-wrong", "kind": "seed", "content": content}),
        encoding="utf-8",
    )
    with pytest.raises(HarnessRuntimeError, match="does not match content identity"):
        load_harness_artifact(bad)
