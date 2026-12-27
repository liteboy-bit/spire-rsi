from pathlib import Path

import pytest

from spire_rsi.harness.rules import public_features
from spire_rsi.harness.runtime import (
    HarnessRuntimeError,
    compile_harness,
    load_harness_artifact,
)
from spire_rsi.interfaces import HarnessArtifact

LETHAL_OBSERVATION = """\
DECISION COMBAT (kind_sub=0) step=4
RUN act=1 act_id=Overgrowth floor=4/8 room=Monster ascension=10
COMBAT round=2 side=Player phase=Play
PLAYER Ironclad HP 10/72 block=0 energy=3/3 stars=0 gold=132 turn=2 deck=14
HAND
  card#0 Defend Ironclad [Skill] cost 1 Gain 5 Block. playable
  card#1 Strike Ironclad [Attack] cost 1 Deal 6 damage. playable
ENEMIES
  creature#1 Vine Shambler HP 64/64 intent: Attack dmg 7 x2
ACTIONS (choose one index):
  [0] END_TURN
  [1] PLAY_CARD Defend Ironclad [Skill] cost 1 Gain 5 Block.
  [2] PLAY_CARD Strike Ironclad [Attack] cost 1 Deal 6 damage.
"""
LETHAL_LABELS = [
    "END_TURN",
    "PLAY_CARD Defend Ironclad [Skill] cost 1 Gain 5 Block.",
    "PLAY_CARD Strike Ironclad [Attack] cost 1 Deal 6 damage.",
]
SAFE_OBSERVATION = LETHAL_OBSERVATION.replace("block=0", "block=14")
RANKED_ATTACK_LABELS = [
    "END_TURN",
    "PLAY_CARD Strike Ironclad [Attack] cost 1 Deal 6 damage.",
    "PLAY_CARD Bash Ironclad [Attack] cost 2 Deal 8 damage. Apply 2 Vulnerable.",
    "PLAY_CARD Twin Strike Ironclad [Attack] cost 1 Deal 5 damage 2 times.",
]
RANKED_BLOCK_LABELS = [
    "END_TURN",
    "PLAY_CARD Defend Ironclad [Skill] cost 1 Gain 5 Block.",
    "PLAY_CARD Shrug Ironclad [Skill] cost 1 Gain 8 Block. Draw 1 card.",
]


def _artifact(rules: list[dict]) -> HarnessArtifact:
    return HarnessArtifact(
        version="h-test",
        content={
            "control_flow": {
                "mode": "single_decision",
                "rules": rules,
            }
        },
    )


def _rule(
    rule_id: str = "lethal-block",
    when: dict | None = None,
    action: dict | None = None,
) -> dict:
    return {
        "id": rule_id,
        "when": when
        if when is not None
        else {
            "all": [
                {"feature": "kind", "op": "eq", "value": "COMBAT"},
                {"feature": "lethal_incoming", "op": "eq", "value": True},
                {"feature": "block_actions", "op": "ge", "value": 1},
            ]
        },
        "action": action
        if action is not None
        else {"verb": "PLAY_CARD", "contains": ["Gain", "Block"]},
    }


def test_public_features_come_only_from_observation_and_labels() -> None:
    features = public_features(LETHAL_OBSERVATION, LETHAL_LABELS, "COMBAT")
    assert features["kind"] == "COMBAT"
    assert features["hp"] == 10
    assert features["hp_max"] == 72
    assert features["block"] == 0
    assert features["energy"] == 3
    assert features["hand_size"] == 2
    assert features["playable_cards"] == 2
    assert features["enemy_count"] == 1
    assert features["incoming_damage"] == 14
    assert features["incoming_hits"] == 2
    assert features["unblocked_damage"] == 14
    assert features["lethal_incoming"] is True
    assert features["attack_actions"] == 1
    assert features["block_actions"] == 1
    assert features["has_lethal_attack"] is False
    assert features["can_full_block"] is False
    assert features["end_turn_index"] == 0
    assert features["action_count"] == 3


def test_matching_rule_selects_first_matching_legal_action() -> None:
    runtime = compile_harness(
        _artifact([_rule()]), arm="E", base_system_prompt="BASE"
    )
    decision = runtime.select_rule_action(LETHAL_OBSERVATION, LETHAL_LABELS, "COMBAT")
    assert decision is not None
    assert decision.rule_id == "lethal-block"
    assert decision.index == 1
    assert LETHAL_LABELS[decision.index].startswith("PLAY_CARD Defend")
    assert runtime.metadata()["rule_ids"] == ["lethal-block"]
    assert runtime.metadata()["rule_count"] == 1


def test_rule_order_and_selector_choose_the_first_attack() -> None:
    attack = _rule(
        "free-attack",
        when={
            "all": [
                {"feature": "kind", "op": "eq", "value": "COMBAT"},
                {"feature": "unblocked_damage", "op": "eq", "value": 0},
                {"feature": "attack_actions", "op": "ge", "value": 1},
            ]
        },
        action={"verb": "PLAY_CARD", "contains": ["[Attack]"]},
    )
    runtime = compile_harness(_artifact([attack]), arm="E", base_system_prompt="BASE")
    decision = runtime.select_rule_action(SAFE_OBSERVATION, LETHAL_LABELS, "COMBAT")
    assert decision is not None
    assert decision.rule_id == "free-attack"
    assert decision.index == 2


def test_unmatched_rule_falls_through_to_caller() -> None:
    runtime = compile_harness(
        _artifact([_rule()]), arm="E", base_system_prompt="BASE"
    )
    assert runtime.select_rule_action(SAFE_OBSERVATION, LETHAL_LABELS, "COMBAT") is None
    assert runtime.select_rule_action(LETHAL_OBSERVATION, LETHAL_LABELS, "EVENT") is None


def test_rule_needs_both_condition_and_selector() -> None:
    selector_miss = _rule(action={"verb": "PLAY_CARD", "contains": ["Bash"]})
    runtime = compile_harness(
        _artifact([selector_miss]), arm="E", base_system_prompt="BASE"
    )
    assert runtime.select_rule_action(LETHAL_OBSERVATION, LETHAL_LABELS, "COMBAT") is None


def test_no_rules_keeps_existing_behavior() -> None:
    runtime = compile_harness(_artifact([]), arm="E", base_system_prompt="BASE")
    assert runtime.select_rule_action(LETHAL_OBSERVATION, LETHAL_LABELS, "COMBAT") is None
    assert runtime.metadata()["rule_count"] == 0
    assert runtime.metadata()["rule_ids"] == []


def test_rules_are_e_only() -> None:
    with pytest.raises(HarnessRuntimeError, match="does not allow"):
        compile_harness(_artifact([_rule()]), arm="D", base_system_prompt="BASE")


@pytest.mark.parametrize(
    "rule, pattern",
    [
        (
            _rule(when={"feature": "seed", "op": "eq", "value": 1}),
            "unknown public feature",
        ),
        (
            _rule(when={"feature": "lethal_incoming", "op": "eq", "value": 1}),
            "requires eq/ne with a boolean value",
        ),
        (
            _rule(when={"feature": "hp", "op": "contains", "value": "1"}),
            "requires a numeric comparison",
        ),
        (
            _rule(action={}),
            "must be a non-empty object",
        ),
        (
            _rule(action={"contains": []}),
            "must constrain at least one term",
        ),
        (
            _rule(when={"all": [{"feature": "hp", "op": "ge", "value": 1}], "any": []}),
            "exactly one of all/any/not",
        ),
    ],
)
def test_malformed_rules_are_rejected(rule: dict, pattern: str) -> None:
    with pytest.raises(HarnessRuntimeError, match=pattern):
        compile_harness(_artifact([rule]), arm="E", base_system_prompt="BASE")


def test_max_damage_selector_prefers_total_attack_damage() -> None:
    rule = _rule(
        "ranked-attack",
        when={"feature": "kind", "op": "eq", "value": "COMBAT"},
        action={"verb": "PLAY_CARD", "contains": ["[Attack]"], "max_damage": True},
    )
    runtime = compile_harness(_artifact([rule]), arm="E", base_system_prompt="BASE")
    decision = runtime.select_rule_action(LETHAL_OBSERVATION, RANKED_ATTACK_LABELS, "COMBAT")
    assert decision is not None
    assert decision.index == 3
    assert "Twin Strike" in RANKED_ATTACK_LABELS[decision.index]


def test_max_block_selector_prefers_highest_public_block_value() -> None:
    rule = _rule(
        "ranked-block",
        when={"feature": "kind", "op": "eq", "value": "COMBAT"},
        action={"verb": "PLAY_CARD", "contains": ["Block"], "max_block": True},
    )
    runtime = compile_harness(_artifact([rule]), arm="E", base_system_prompt="BASE")
    decision = runtime.select_rule_action(LETHAL_OBSERVATION, RANKED_BLOCK_LABELS, "COMBAT")
    assert decision is not None
    assert decision.index == 2
    assert "Shrug" in RANKED_BLOCK_LABELS[decision.index]


def test_ranked_selector_falls_through_when_no_label_has_a_positive_value() -> None:
    rule = _rule(
        "ranked-block",
        when={"feature": "kind", "op": "eq", "value": "COMBAT"},
        action={"max_block": True},
    )
    runtime = compile_harness(_artifact([rule]), arm="E", base_system_prompt="BASE")
    labels = ["END_TURN", "PLAY_CARD Strike Ironclad [Attack] cost 1 Deal 6 damage."]
    assert runtime.select_rule_action(LETHAL_OBSERVATION, labels, "COMBAT") is None


@pytest.mark.parametrize(
    "action, pattern",
    [
        (
            {"verb": "PLAY_CARD", "max_damage": "yes"},
            "max_damage/max_block must be boolean",
        ),
        (
            {"max_damage": True, "max_block": True},
            "cannot combine max_damage and max_block",
        ),
        (
            {"lethal": True, "max_block": True},
            "cannot combine lethal and max_block",
        ),
        (
            {"lethal": "yes"},
            "lethal must be boolean",
        ),
    ],
)
def test_malformed_ranking_selectors_are_rejected(action: dict, pattern: str) -> None:
    with pytest.raises(HarnessRuntimeError, match=pattern):
        compile_harness(
            _artifact([_rule(action=action)]), arm="E", base_system_prompt="BASE"
        )


def test_duplicate_rule_ids_are_rejected() -> None:
    with pytest.raises(HarnessRuntimeError, match="duplicate rule id"):
        compile_harness(
            _artifact([_rule(), _rule()]), arm="E", base_system_prompt="BASE"
        )


def test_rule_candidate_artifact_loads_with_two_rules() -> None:
    path = (
        Path(__file__).resolve().parents[1]
        / "configs"
        / "harness"
        / "e-rule-v6.json"
    )
    artifact = load_harness_artifact(path)
    runtime = compile_harness(artifact, arm="E", base_system_prompt="BASE")
    assert artifact.version == "h-accb89b91f9fb793"
    assert artifact.parent == "h-65181666de6f282b"
    assert runtime.metadata()["rule_ids"] == ["lethal-block", "free-attack"]


@pytest.mark.parametrize(
    "name, version, rule_ids",
    [
        (
            "e-rule-v9.json",
            "h-5e34a718f1a5b34d",
            ["lethal-block", "free-attack", "end-turn-no-playables"],
        ),
        (
            "e-rule-v10.json",
            "h-3059eb30c6239d53",
            [
                "lethal-attack-single",
                "lethal-block",
                "free-attack",
                "end-turn-no-playables",
            ],
        ),
    ],
)
def test_ranked_rule_candidates_load(
    name: str, version: str, rule_ids: list[str]
) -> None:
    path = (
        Path(__file__).resolve().parents[1]
        / "configs"
        / "harness"
        / name
    )
    artifact = load_harness_artifact(path)
    runtime = compile_harness(artifact, arm="E", base_system_prompt="BASE")
    assert artifact.version == version
    assert artifact.parent == "h-65181666de6f282b"
    assert runtime.metadata()["rule_ids"] == rule_ids


def test_dynamic_hit_count_contributes_to_total_attack_damage() -> None:
    labels = [
        "END_TURN",
        "PLAY_CARD Bash Ironclad [Attack] cost 2 Deal 8 damage. Apply 2 Vulnerable. "
        "-> creature#1 Vine Shambler HP 40/40",
        "PLAY_CARD Twin Strike Ironclad [Attack] cost 1 Deal 5 damage "
        "{HitCount:choose(2):twice|2 times}. -> creature#1 Vine Shambler HP 40/40",
        "PLAY_CARD Strike Ironclad [Attack] cost 1 Deal 6 damage. "
        "-> creature#1 Vine Shambler HP 40/40",
    ]
    rule = _rule(
        "ranked-attack",
        when={"feature": "kind", "op": "eq", "value": "COMBAT"},
        action={"verb": "PLAY_CARD", "contains": ["[Attack]"], "max_damage": True},
    )
    runtime = compile_harness(_artifact([rule]), arm="E", base_system_prompt="BASE")
    decision = runtime.select_rule_action(LETHAL_OBSERVATION, labels, "COMBAT")
    assert decision is not None
    assert decision.index == 2


def test_lethal_selector_requires_public_damage_to_cover_hp_and_block() -> None:
    rule = _rule(
        "lethal-attack",
        when={
            "all": [
                {"feature": "kind", "op": "eq", "value": "COMBAT"},
                {"feature": "has_lethal_attack", "op": "eq", "value": True},
            ]
        },
        action={"verb": "PLAY_CARD", "lethal": True, "max_damage": True},
    )
    runtime = compile_harness(_artifact([rule]), arm="E", base_system_prompt="BASE")
    lethal_labels = [
        "END_TURN",
        "PLAY_CARD Defend Ironclad [Skill] cost 1 Gain 5 Block.",
        "PLAY_CARD Strike Ironclad [Attack] cost 1 Deal 6 damage. "
        "-> creature#1 Vine Shambler HP 6/64 block 0",
    ]
    decision = runtime.select_rule_action(LETHAL_OBSERVATION, lethal_labels, "COMBAT")
    assert decision is not None
    assert decision.index == 2
    assert public_features(LETHAL_OBSERVATION, lethal_labels, "COMBAT")[
        "has_lethal_attack"
    ]

    blocked_labels = [
        "END_TURN",
        "PLAY_CARD Defend Ironclad [Skill] cost 1 Gain 5 Block.",
        "PLAY_CARD Strike Ironclad [Attack] cost 1 Deal 6 damage. "
        "-> creature#1 Vine Shambler HP 5/64 block 2",
    ]
    assert runtime.select_rule_action(LETHAL_OBSERVATION, blocked_labels, "COMBAT") is None
    assert public_features(LETHAL_OBSERVATION, blocked_labels, "COMBAT")[
        "has_lethal_attack"
    ] is False


def test_can_full_block_uses_one_public_block_action() -> None:
    observation = LETHAL_OBSERVATION.replace("dmg 7 x2", "dmg 4")
    features = public_features(observation, LETHAL_LABELS, "COMBAT")
    assert features["incoming_damage"] == 4
    assert features["unblocked_damage"] == 4
    assert features["can_full_block"] is True
    assert public_features(LETHAL_OBSERVATION, LETHAL_LABELS, "COMBAT")[
        "can_full_block"
    ] is False
