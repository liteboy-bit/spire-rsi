"""Deterministic low-level policy grid for the hierarchical H arm.

This is intentionally a small, inspectable grid of local rules rather than a
second long-horizon agent.  It consumes only public frame tables, public action
rows and the strategic ``RunPlan``.  Heuristic scoring remains the default;
an optional static MLP/linear prior distilled from SpireNet teacher decisions
can be loaded only for COMBAT or CARD_REWARD.  The grid never calls SpireNet at
runtime and never reads its live action probabilities or value estimates.

Teacher-assisted provenance: the default heuristic also reads SpireNet's
static ``removal-ratings.json`` card table, so it is teacher-assisted unless
``SPIRE_GRID_STATIC_RATINGS=0`` is set.  Clean H/A0 runs must disable both that
table and any distilled model; teacher-assisted results are reported separately.
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .entity_features import ENTITY_FEATURE_COUNT, ENTITY_FEATURE_VERSION, entity_features
from .run_plan import RunPlan

GRID_VERSION = "policy-grid-v0.3"


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# Tunable weights for validation sweeps. Defaults are the recorded v0.2
# baseline; every tested point is logged, and the selected values become the
# shipped defaults rather than a hidden runtime dependency.
ATTACK_FLAT = _env_float("SPIRE_GRID_ATTACK_FLAT", 8.0)
TARGET_PRIORITY_WEIGHT = _env_float("SPIRE_GRID_TARGET_WEIGHT", 0.6)
ATTACK_COST_PENALTY = _env_float("SPIRE_GRID_ATTACK_COST", 1.4)
SKILL_COST_PENALTY = _env_float("SPIRE_GRID_SKILL_COST", 0.15)
DEFENSE_URGENCY_THRESHOLD = _env_float("SPIRE_GRID_DEFENSE_THRESHOLD", 0.5)
DEFENSE_URGENCY_BONUS = _env_float("SPIRE_GRID_DEFENSE_BONUS", 6.0)
SURVIVAL_BLOCK_BONUS = _env_float("SPIRE_GRID_SURVIVE_BONUS", 60.0)
LETHAL_PLAN_BONUS = _env_float("SPIRE_GRID_LETHAL_BONUS", 0.0)
# Block value must not make the grid prefer a slow fight over killing the
# enemy a turn earlier.  These are validation-swept, not runtime model inputs.
BLOCK_NEEDED_WEIGHT = _env_float("SPIRE_GRID_BLOCK_WEIGHT", 1.4)
DEFENSIVE_MULTIPLIER = _env_float("SPIRE_GRID_DEFENSIVE_MULT", 1.2)
TEMPO_FINISH_BONUS = _env_float("SPIRE_GRID_TEMPO_BONUS", 6.0)
# SpireNet's removal-ratings table is a static teacher prior.  It stays on for
# the teacher-assisted arm, but clean H/A0 runs must set this to 0.
USE_STATIC_RATINGS = os.environ.get(
    "SPIRE_GRID_STATIC_RATINGS", "1"
).strip().lower() not in {"0", "false", "off", "no"}

# Action verbs from the public protocol.
END_TURN = 1
PLAY_CARD = 3
USE_POTION = 4
DISCARD_POTION = 5
TRAVEL = 6
SELECT_CARD = 7
CONFIRM_SELECTION = 8
CANCEL = 9
SKIP = 10
CHOOSE_OPTION = 11
PICK_OFFER_CARD = 12
PROCEED = 13
OPEN_CHEST = 14
CRYSTAL_CLICK = 15

COMBAT_CARD_BUCKETS = 128
REWARD_CARD_BUCKETS = 128
_COMBAT_VERBS = (
    END_TURN,
    PLAY_CARD,
    USE_POTION,
    DISCARD_POTION,
    SKIP,
    PROCEED,
    CONFIRM_SELECTION,
    TRAVEL,
    CHOOSE_OPTION,
    PICK_OFFER_CARD,
    SELECT_CARD,
    CANCEL,
)
_COMBAT_NUMERIC_FEATURES = (
    "is_attack",
    "is_skill",
    "is_power",
    "cost",
    "cost_x_energy",
    "x_cost",
    "damage",
    "hits",
    "block",
    "damage_x_missing_hp",
    "lethal_hit",
    "target_hp_fraction",
    "target_priority",
    "incoming_fraction",
    "needed_block",
    "block_x_incoming",
    "lethal_incoming",
    "survives_with_block",
    "draw",
    "energy_gain",
    "strength_gain",
    "vulnerable",
    "weak",
    "exhaust",
    "rating",
    "hp_fraction",
    "energy_fraction",
    "hand_size",
    "enemy_count",
    "turn",
    "act_index",
    "deck_count",
    "lethal_plan",
    "is_end_turn",
    "unspent_energy",
    "potion_use",
    "bias",
)


_COMBAT_NUMERIC_V2_FEATURES = (
    "card_upgrade",
    "target_intent_attack",
    "target_intent_damage",
    "target_intent_share",
    "target_intent_block",
    "target_intent_buff",
    "target_intent_debuff",
    "target_strength",
    "target_vulnerable",
    "target_weak",
    "target_thorns",
    "target_poison",
)


def combat_feature_names() -> list[str]:
    names = [f"verb_{verb}" for verb in _COMBAT_VERBS]
    names.extend(_COMBAT_NUMERIC_FEATURES)
    names.extend(f"card_bucket_{i}" for i in range(COMBAT_CARD_BUCKETS))
    return names


def combat_feature_names_v2() -> list[str]:
    names = [f"verb_{verb}" for verb in _COMBAT_VERBS]
    names.extend(_COMBAT_NUMERIC_FEATURES)
    names.extend(_COMBAT_NUMERIC_V2_FEATURES)
    names.extend(f"card_bucket_{i}" for i in range(COMBAT_CARD_BUCKETS))
    return names


# Group-relative features let one action see what the other legal actions in
# the same decision offer.  The base 177-wide vector is action-local: without
# these features an MLP cannot tell whether this attack is the only lethal
# option, whether another card blocks more, or whether a defensive option
# exists.  The values are derived from public features only.
_COMBAT_CONTEXT_RELATIVE = (
    "cost",
    "damage",
    "hits",
    "block",
    "damage_x_missing_hp",
    "lethal_hit",
    "target_hp_fraction",
    "target_priority",
    "needed_block",
    "block_x_incoming",
    "survives_with_block",
    "draw",
    "energy_gain",
    "strength_gain",
    "vulnerable",
    "weak",
    "exhaust",
    "rating",
    "lethal_plan",
    "unspent_energy",
    "is_end_turn",
    "potion_use",
)
_COMBAT_CONTEXT_STATS = (
    "count",
    "max_damage",
    "max_block",
    "max_cost",
    "mean_cost",
    "sum_damage",
    "max_lethal_hit",
    "max_lethal_plan",
    "max_survives_with_block",
    "max_draw",
    "max_energy_gain",
    "max_needed_block",
    "max_potion_use",
)
_COMBAT_CONTEXT_COUNT = 2 * len(_COMBAT_CONTEXT_RELATIVE) + len(
    _COMBAT_CONTEXT_STATS
)
_COMBAT_DENSE_COUNT = len(_COMBAT_VERBS) + len(_COMBAT_NUMERIC_FEATURES)


_COMBAT_STATE_FEATURES = (
    "hp_fraction",
    "player_block",
    "energy_fraction",
    "incoming_fraction",
    "lethal_incoming",
    "player_strength",
    "player_dexterity",
    "player_vulnerable",
    "player_weak",
    "player_frail",
    "player_plated_armor",
    "player_metallicize",
    "player_demon_form",
    "player_barricade",
    "enemy_strength",
    "enemy_vulnerable",
    "enemy_weak",
    "enemy_plated_armor",
    "enemy_thorns",
    "enemy_ritual",
    "enemy_enrage",
    "enemy_count",
    "attacking_enemies",
    "max_enemy_hit",
    "total_enemy_hp_fraction",
    "min_enemy_hp_fraction",
    "hand_attack_count",
    "hand_skill_count",
    "hand_power_count",
    "hand_total_cost",
    "hand_zero_cost",
    "hand_x_cost",
    "draw_count",
    "discard_count",
    "exhaust_count",
    "deck_count",
    "max_available_block",
    "enemy_scaling_total",
    "enrage_threat",
    "bias",
)
_COMBAT_STATE_COUNT = len(_COMBAT_STATE_FEATURES)


def combat_state_feature_names() -> list[str]:
    return list(_COMBAT_STATE_FEATURES)


def combat_state_features(state: dict[str, Any]) -> list[float]:
    """State-level features shared by every action in one combat decision."""
    hp = max(1, int(state.get("hp", 0)))
    incoming = int(state.get("incoming", 0))
    values: dict[str, float] = {name: 0.0 for name in _COMBAT_STATE_FEATURES}
    values["hp_fraction"] = float(state.get("hp_fraction", 0.0))
    values["player_block"] = min(30.0, int(state.get("player_block", 0))) / 20.0
    values["energy_fraction"] = min(3.0, int(state.get("energy", 0)) / 3.0)
    values["incoming_fraction"] = min(3.0, incoming / hp)
    values["lethal_incoming"] = (
        1.0
        if incoming >= int(state.get("hp", 0)) + int(state.get("player_block", 0))
        else 0.0
    )
    player_power = state.get("player_power", {})
    enemy_power = state.get("enemy_power", {})
    for name in (
        "strength",
        "dexterity",
        "vulnerable",
        "weak",
        "frail",
        "plated armor",
        "metallicize",
        "demon form",
        "barricade",
    ):
        key = name.replace(" ", "_")
        values[f"player_{key}"] = min(20.0, float(player_power.get(name, 0.0))) / 10.0
    for name in (
        "strength",
        "vulnerable",
        "weak",
        "plated armor",
        "thorns",
        "ritual",
        "enrage",
    ):
        key = name.replace(" ", "_")
        values[f"enemy_{key}"] = min(30.0, float(enemy_power.get(name, 0.0))) / 10.0
    enemy_hp = state.get("enemy_hp_fraction", [])
    values["enemy_count"] = min(4, len(enemy_hp)) / 4.0
    values["attacking_enemies"] = min(4, int(state.get("attacking_enemies", 0))) / 4.0
    values["max_enemy_hit"] = min(40.0, int(state.get("max_enemy_hit", 0))) / 20.0
    values["total_enemy_hp_fraction"] = min(4.0, sum(enemy_hp)) / 4.0
    values["min_enemy_hp_fraction"] = min(enemy_hp, default=0.0)
    values["hand_attack_count"] = min(10, int(state.get("hand_attack_count", 0))) / 10.0
    values["hand_skill_count"] = min(10, int(state.get("hand_skill_count", 0))) / 10.0
    values["hand_power_count"] = min(10, int(state.get("hand_power_count", 0))) / 10.0
    values["hand_total_cost"] = min(20.0, int(state.get("hand_total_cost", 0))) / 10.0
    values["hand_zero_cost"] = min(10, int(state.get("hand_zero_cost", 0))) / 10.0
    values["hand_x_cost"] = min(10, int(state.get("hand_x_cost", 0))) / 10.0
    for key in ("draw_count", "discard_count", "exhaust_count"):
        values[key] = min(20.0, int(state.get(key, 0))) / 10.0
    values["deck_count"] = min(40.0, int(state.get("deck_count", 0))) / 30.0
    values["max_available_block"] = min(
        40.0, int(state.get("max_available_block", 0))
    ) / 20.0
    values["enemy_scaling_total"] = min(
        40.0, sum(float(v) for v in state.get("enemy_scaling", {}).values())
    ) / 20.0
    values["enrage_threat"] = min(
        20.0, float(state.get("enrage_threat", 0.0))
    ) / 10.0
    values["bias"] = 1.0
    return [values[name] for name in _COMBAT_STATE_FEATURES]


def combat_context_feature_names() -> list[str]:
    names: list[str] = []
    for name in _COMBAT_CONTEXT_RELATIVE:
        names.append(f"context_minus_max_{name}")
        names.append(f"context_minus_mean_{name}")
    names.extend(f"context_{name}" for name in _COMBAT_CONTEXT_STATS)
    return names


def combat_context_features(dense: Any) -> Any:
    """Return group-relative features for dense rows of one decision group.

    ``dense`` has shape (actions, 49): 12 verb one-hots followed by 37 numeric
    features.  The result has shape (actions, 56).  A row's features depend on
    the other legal rows in the same group; padded rows are never passed in.
    """
    import numpy as np

    matrix = np.asarray(dense, dtype=np.float64)
    if matrix.ndim != 2 or matrix.shape[1] < _COMBAT_DENSE_COUNT:
        raise ValueError("combat context expects dense features of width 49")
    if matrix.shape[0] == 0:
        return np.zeros((0, _COMBAT_CONTEXT_COUNT), dtype=np.float64)
    numeric_offset = len(_COMBAT_VERBS)
    index = {
        name: numeric_offset + i
        for i, name in enumerate(_COMBAT_NUMERIC_FEATURES)
    }
    selected = np.asarray(
        [matrix[:, index[name]] for name in _COMBAT_CONTEXT_RELATIVE],
        dtype=np.float64,
    )
    max_values = selected.max(axis=1)
    mean_values = selected.mean(axis=1)
    relative = np.empty((matrix.shape[0], 2 * len(_COMBAT_CONTEXT_RELATIVE)))
    relative[:, 0::2] = (selected - max_values[:, None]).T
    relative[:, 1::2] = (selected - mean_values[:, None]).T
    stats = np.empty((matrix.shape[0], len(_COMBAT_CONTEXT_STATS)))
    stats[:, 0] = min(10.0, matrix.shape[0]) / 10.0
    stat_specs = (
        ("max_damage", "damage", "max"),
        ("max_block", "block", "max"),
        ("max_cost", "cost", "max"),
        ("mean_cost", "cost", "mean"),
        ("sum_damage", "damage", "sum"),
        ("max_lethal_hit", "lethal_hit", "max"),
        ("max_lethal_plan", "lethal_plan", "max"),
        ("max_survives_with_block", "survives_with_block", "max"),
        ("max_draw", "draw", "max"),
        ("max_energy_gain", "energy_gain", "max"),
        ("max_needed_block", "needed_block", "max"),
        ("max_potion_use", "potion_use", "max"),
    )
    for column, (_, name, op) in enumerate(stat_specs, start=1):
        values = matrix[:, index[name]]
        if op == "max":
            summary = float(values.max())
        elif op == "mean":
            summary = float(values.mean())
        else:
            summary = float(values.sum())
        stats[:, column] = summary
    return np.concatenate([relative, stats], axis=1)


_REWARD_VERBS = (
    SKIP,
    CHOOSE_OPTION,
    PICK_OFFER_CARD,
    PROCEED,
    CONFIRM_SELECTION,
)
_REWARD_NUMERIC_FEATURES = (
    "is_attack",
    "is_skill",
    "is_power",
    "rarity_common",
    "rarity_uncommon",
    "rarity_rare",
    "cost",
    "damage",
    "block",
    "rating",
    "primary_match",
    "role_count",
    "heuristic",
    "deck_count",
    "hp_fraction",
    "gold",
    "act_index",
    "total_floor",
    "is_skip",
    "is_pick",
    "bias",
)


def card_reward_feature_names() -> list[str]:
    names = [f"verb_{verb}" for verb in _REWARD_VERBS]
    names.extend(_REWARD_NUMERIC_FEATURES)
    names.extend(f"card_bucket_{i}" for i in range(REWARD_CARD_BUCKETS))
    return names


def _load_combat_weights() -> list[float] | dict[str, Any] | None:
    raw = os.environ.get("SPIRE_GRID_COMBAT_MODEL", "").strip()
    if not raw:
        return None
    path = Path(raw)
    payload = json.loads(path.read_text(encoding="utf-8"))
    weights = payload.get("weights")
    if not isinstance(weights, list) or not weights:
        raise ValueError(f"combat model {path} has no weights list")
    context_features = payload.get("context_features")
    state_features = payload.get("state_features")
    expected = len(combat_feature_names())
    if context_features == "group-v1":
        expected += _COMBAT_CONTEXT_COUNT
    elif context_features not in (None, "none"):
        raise ValueError(
            f"combat model {path} has unknown context_features {context_features!r}"
        )
    if state_features == "v1":
        expected += _COMBAT_STATE_COUNT
    elif state_features not in (None, "none"):
        raise ValueError(
            f"combat model {path} has unknown state_features {state_features!r}"
        )
    entity_feature_version = payload.get("entity_features")
    if entity_feature_version == ENTITY_FEATURE_VERSION:
        expected += ENTITY_FEATURE_COUNT
    elif entity_feature_version not in (None, "none"):
        raise ValueError(
            f"combat model {path} has unknown entity_features {entity_feature_version!r}"
        )
    if isinstance(weights[0], list):
        import numpy as np

        layer_weights = [np.asarray(layer, dtype=np.float64) for layer in weights]
        layer_biases = [
            np.asarray(bias, dtype=np.float64) for bias in payload.get("biases", [])
        ]
        if len(layer_weights) != len(layer_biases):
            raise ValueError(f"combat model {path} layers and biases differ")
        if layer_weights[0].shape[1] != expected:
            raise ValueError(
                f"combat model {path} input width "
                f"{layer_weights[0].shape[1]}, expected {expected}"
            )
        for index in range(len(layer_weights) - 1):
            if layer_weights[index].shape[0] != layer_weights[index + 1].shape[1]:
                raise ValueError(f"combat model {path} layer {index} shape mismatch")
        return {
            "layers": list(zip(layer_weights, layer_biases)),
            "normalization": payload.get("normalization"),
            "context_features": context_features,
            "state_features": state_features,
            "entity_features": entity_feature_version,
        }
    if len(weights) != expected:
        raise ValueError(
            f"combat model {path} has {len(weights)} weights, expected {expected}"
        )
    if entity_feature_version:
        raise ValueError(
            f"combat model {path} uses entity_features; layer weights are required"
        )
    return [float(value) for value in weights]


def _load_reward_weights() -> list[float] | None:
    raw = os.environ.get("SPIRE_GRID_REWARD_MODEL", "").strip()
    if not raw:
        return None
    path = Path(raw)
    payload = json.loads(path.read_text(encoding="utf-8"))
    weights = payload.get("weights")
    if not isinstance(weights, list):
        raise ValueError(f"reward model {path} has no weights list")
    expected = len(card_reward_feature_names())
    if len(weights) != expected:
        raise ValueError(
            f"reward model {path} has {len(weights)} weights, expected {expected}"
        )
    return [float(value) for value in weights]


STRATEGIC_KINDS = frozenset(
    {"MAP", "CARD_REWARD", "EVENT", "SHOP", "REST", "BUNDLE", "TREASURE"}
)
_RARITY_SCORE = {"common": 1.0, "uncommon": 2.6, "rare": 4.8, "boss": 5.2}
_PROGRESS_VERBS = frozenset(
    {PROCEED, CONFIRM_SELECTION, OPEN_CHEST, TRAVEL, SKIP, END_TURN}
)


@dataclass(frozen=True)
class GridDecision:
    action: int
    score: float
    margin: float
    confidence: float
    cell: str
    reason: str
    high_impact: bool = False
    high_impact_reason: str = ""
    infeasible: bool = False
    alternatives: tuple[tuple[int, float, str], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "score": round(self.score, 4),
            "margin": round(self.margin, 4),
            "confidence": round(self.confidence, 4),
            "cell": self.cell,
            "reason": self.reason,
            "high_impact": self.high_impact,
            "high_impact_reason": self.high_impact_reason,
            "infeasible": self.infeasible,
        }


@dataclass(frozen=True)
class _ActionContext:
    index: int
    verb: int
    source_row: int
    target_row: int
    label: str


def _is_skip_action(context: _ActionContext) -> bool:
    return context.verb == SKIP or (
        context.verb == CHOOSE_OPTION and "skip" in context.label.lower()
    )


class PolicyGrid:
    """Score legal actions inside a single public decision cell."""

    def __init__(self, renderer: Any) -> None:
        self.renderer = renderer
        self.combat_weights = _load_combat_weights()
        raw_blend = os.environ.get("SPIRE_GRID_COMBAT_BLEND", "").strip()
        self.combat_blend: float | None = (
            float(raw_blend) if raw_blend else None
        )
        self.reward_weights = _load_reward_weights()
        raw_reward_blend = os.environ.get("SPIRE_GRID_REWARD_BLEND", "").strip()
        self.reward_blend: float | None = (
            float(raw_reward_blend) if raw_reward_blend else None
        )

    # ------------------------------------------------------------------ public
    def _combat_model_score(self, vector: list[float]) -> float:
        model = self.combat_weights
        if isinstance(model, dict):
            import numpy as np

            value = np.asarray(vector, dtype=np.float64)
            normalization = model.get("normalization")
            if isinstance(normalization, dict):
                count = int(normalization["count"])
                mean = np.asarray(normalization["mean"], dtype=np.float64)
                std = np.asarray(normalization["std"], dtype=np.float64)
                if len(mean) != count or len(std) != count:
                    raise ValueError("combat model normalization shape mismatch")
                value = value.copy()
                value[:count] = (value[:count] - mean) / np.where(
                    std < 1.0e-6, 1.0, std
                )
            layers = model["layers"]
            for index, (weights, bias) in enumerate(layers):
                value = weights @ value + bias
                if index + 1 < len(layers):
                    value = np.maximum(value, 0.0)
            return float(value[0])
        return float(
            sum(weight * item for weight, item in zip(model or [], vector))
        )

    def _combat_model_vectors(
        self,
        base_vectors: list[list[float]],
        state: dict[str, Any] | None = None,
        entity: list[float] | None = None,
    ) -> list[list[float]]:
        """Insert state/context/entity features before the sparse card buckets."""
        import numpy as np

        model = self.combat_weights
        if not isinstance(model, dict):
            return base_vectors
        use_context = model.get("context_features") == "group-v1"
        use_state = model.get("state_features") == "v1"
        use_entity = model.get("entity_features") == ENTITY_FEATURE_VERSION
        if not use_context and not use_state and not use_entity:
            return base_vectors
        matrix = np.asarray(base_vectors, dtype=np.float64)
        if matrix.ndim != 2 or matrix.shape[1] != len(combat_feature_names()):
            raise ValueError("combat model base feature shape mismatch")
        dense = matrix[:, :_COMBAT_DENSE_COUNT]
        buckets = matrix[:, _COMBAT_DENSE_COUNT:]
        parts = [dense]
        if use_state:
            if state is None:
                raise ValueError("state-feature model requires combat state")
            state_vector = np.asarray(
                combat_state_features(state), dtype=np.float64
            )[None, :]
            parts.append(np.repeat(state_vector, len(matrix), axis=0))
        if use_context:
            parts.append(combat_context_features(dense))
        if use_entity:
            if entity is None:
                raise ValueError("entity-feature model requires entity features")
            entity_vector = np.asarray(entity, dtype=np.float64)[None, :]
            parts.append(np.repeat(entity_vector, len(matrix), axis=0))
        parts.append(buckets)
        return np.concatenate(parts, axis=1).tolist()

    def action_contexts(self, frame: Any, action_labels: list[str]) -> list[_ActionContext]:
        S = self.renderer.S
        actions = frame.tables[int(S.Table.ACTIONS)].tolist()
        if not actions or len(actions) != len(action_labels):
            raise RuntimeError("policy grid received inconsistent legal actions")
        return [
            _ActionContext(
                index=index,
                verb=int(row[int(S.ActionCol.VERB)]),
                source_row=int(row[int(S.ActionCol.SRC_ROW)]),
                target_row=int(row[int(S.ActionCol.TGT_ROW)]),
                label=action_labels[index],
            )
            for index, row in enumerate(actions)
        ]

    def select(
        self,
        frame: Any,
        kind_name: str,
        plan: RunPlan,
        action_labels: list[str],
        context: Any = None,
        allowed_indices: set[int] | None = None,
    ) -> GridDecision:
        """Select one legal action.

        ``context`` is accepted for the pluggable ``LowLevelPolicy`` contract;
        the heuristic grid currently derives everything it needs from the
        public frame and plan.
        """
        contexts = self.action_contexts(frame, action_labels)
        state = self._state(frame, plan)
        scored: list[tuple[int, float, str]] = []
        high_impact = False
        high_impact_reason = ""
        combat_model_scores: list[float] | None = None
        if kind_name == "COMBAT" and self.combat_weights is not None:
            entity_vector = None
            if (
                isinstance(self.combat_weights, dict)
                and self.combat_weights.get("entity_features")
                == ENTITY_FEATURE_VERSION
            ):
                entity_vector = entity_features(frame, self.renderer)
            base_vectors = [
                self.combat_features(frame, state, context)
                for context in contexts
            ]
            combat_model_scores = [
                self._combat_model_score(vector)
                for vector in self._combat_model_vectors(
                    base_vectors, state, entity_vector
                )
            ]
        for context in contexts:
            if allowed_indices is not None and context.index not in allowed_indices:
                continue
            score, reason, impact_reason = self._score(
                context, kind_name, state, plan, frame
            )
            if (
                kind_name == "COMBAT"
                and self.combat_weights is not None
                and combat_model_scores is not None
            ):
                linear = combat_model_scores[context.index]
                if self.combat_blend is None:
                    score = linear
                    reason = "linear combat distillation"
                else:
                    score = float(score) + self.combat_blend * linear
                    reason = f"{reason} + {self.combat_blend:g}*linear"
            if (
                kind_name == "CARD_REWARD"
                and self.reward_weights is not None
            ):
                vector = self.card_reward_features(frame, state, plan, context)
                linear = sum(
                    weight * value
                    for weight, value in zip(self.reward_weights, vector)
                )
                if self.reward_blend is None:
                    score = linear
                    reason = "linear reward distillation"
                else:
                    score = float(score) + self.reward_blend * linear
                    reason = f"{reason} + {self.reward_blend:g}*linear"
            if impact_reason:
                high_impact = True
                high_impact_reason = impact_reason
            scored.append((context.index, float(score), reason))

        if not scored:
            raise RuntimeError("policy grid has no allowed actions")

        trace = os.environ.get("SPIRE_GRID_TRACE", "")
        if trace and any(trace in label for label in action_labels):
            rows = [
                {
                    "score": round(item[1], 3),
                    "reason": item[2],
                    "label": action_labels[item[0]],
                }
                for item in sorted(scored, key=lambda row: row[1], reverse=True)
            ]
            trace_file = os.environ.get("SPIRE_GRID_TRACE_FILE", "")
            if trace_file:
                with open(trace_file, "a", encoding="utf-8") as handle:
                    handle.write(
                        json.dumps(
                            {
                                "kind": kind_name,
                                "rows": rows,
                                "state": {
                                    key: value
                                    for key, value in state.items()
                                    if key
                                    in {
                                        "enemy_priority",
                                        "enemy_damage",
                                        "hp",
                                        "incoming",
                                        "player_block",
                                        "energy",
                                        "combat_round",
                                    }
                                },
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
            print("GRID_TRACE", kind_name, state)
            for item in rows:
                print("  ", item["score"], item["reason"], item["label"])
        scored.sort(key=lambda item: (item[1], -item[0]), reverse=True)
        top_index, top_score, top_reason = scored[0]
        second_score = scored[1][1] if len(scored) > 1 else top_score - 4.0
        margin = max(0.0, top_score - second_score)
        confidence = 1.0 if len(scored) == 1 else min(1.0, margin / 4.0)
        feasible = any(score > -50.0 for _, score, _ in scored)
        cell = self._cell(kind_name, state, plan)
        return GridDecision(
            action=top_index,
            score=top_score,
            margin=margin,
            confidence=confidence,
            cell=cell,
            reason=top_reason,
            high_impact=high_impact,
            high_impact_reason=high_impact_reason,
            infeasible=not feasible,
            alternatives=tuple(
                (int(index), float(score), str(reason))
                for index, score, reason in scored
            ),
        )

    def metadata(self) -> dict[str, Any]:
        return {"name": "policy-grid", "version": GRID_VERSION}

    # ------------------------------------------------------------------- state
    def _state(self, frame: Any, plan: RunPlan) -> dict[str, Any]:
        S = self.renderer.S
        tables = frame.tables
        seats = tables[int(S.Table.SEATS)].tolist()
        seat = seats[0] if seats else []
        creatures = tables[int(S.Table.CREATURES)].tolist()
        intents = tables[int(S.Table.INTENTS)].tolist()
        hp = int(seat[int(S.SeatCol.HP)]) if seat else 0
        max_hp = int(seat[int(S.SeatCol.MAX_HP)]) if seat else 0
        player_block = int(seat[int(S.SeatCol.BLOCK)]) if seat else 0
        energy = int(seat[int(S.SeatCol.ENERGY)]) if seat else 0
        gold = int(seat[int(S.SeatCol.GOLD)]) if seat else 0
        hp_fraction = hp / max(1, max_hp)
        enemy_rows = [
            index
            for index, row in enumerate(creatures)
            if int(row[int(S.CreatureCol.KIND)]) == int(S.CreatureKind.ENEMY)
            and int(row[int(S.CreatureCol.ALIVE)])
        ]
        incoming = 0
        enemy_damage: dict[int, int] = {}
        enemy_scaling: dict[int, float] = {row: 0.0 for row in enemy_rows}
        enemy_enrage: dict[int, float] = {row: 0.0 for row in enemy_rows}
        enemy_intent_type: dict[int, str] = {row: "" for row in enemy_rows}
        enemy_power_by_row: dict[int, dict[str, float]] = {
            row: {} for row in enemy_rows
        }
        for row in intents:
            owner = int(row[int(S.IntentCol.OWNER_ROW)])
            if owner not in enemy_rows:
                continue
            hits = max(1, int(row[int(S.IntentCol.HITS)]))
            damage = int(row[int(S.IntentCol.DMG_SEAT0)]) * hits
            if damage > 0:
                enemy_damage[owner] = enemy_damage.get(owner, 0) + damage
                incoming += damage
            try:
                intent_type = self.renderer.name(
                    "enum:IntentType", int(row[int(S.IntentCol.INTENT_TYPE)])
                ).lower()
            except Exception:  # noqa: BLE001 - unknown intents are not special
                intent_type = ""
            if intent_type:
                previous = enemy_intent_type.get(owner, "")
                enemy_intent_type[owner] = f"{previous} {intent_type}".strip()
            if any(word in intent_type for word in ("buff", "charge", "summon")):
                enemy_scaling[owner] += 5.0
        powers = tables[int(S.Table.POWERS)].tolist()
        player_row = next(
            (
                index
                for index, row in enumerate(creatures)
                if int(row[int(S.CreatureCol.KIND)])
                == int(S.CreatureKind.PLAYER)
            ),
            -1,
        )
        player_power: dict[str, float] = {}
        enemy_power: dict[str, float] = {}
        for row in powers:
            owner = int(row[int(S.PowerCol.OWNER_ROW)])
            try:
                power_name = self.renderer.name(
                    "power", int(row[int(S.PowerCol.POWER_ID)])
                ).lower()
            except Exception:  # noqa: BLE001
                power_name = ""
            amount = max(0, int(row[int(S.PowerCol.AMOUNT)]))
            if owner == player_row:
                player_power[power_name] = player_power.get(power_name, 0.0) + float(amount)
            if owner not in enemy_scaling:
                continue
            enemy_power[power_name] = enemy_power.get(power_name, 0.0) + float(amount)
            row_powers = enemy_power_by_row.setdefault(owner, {})
            row_powers[power_name] = row_powers.get(power_name, 0.0) + float(amount)
            if "enrage" in power_name:
                # Enrage strength only arrives when the player plays a Skill.
                # Treating it like passive Ritual made the grid obsess over
                # the enraged enemy while feeding it more Strength.
                enemy_enrage[owner] += float(amount)
            elif any(
                word in power_name for word in ("strength", "ritual")
            ):
                enemy_scaling[owner] += float(amount) * 1.5
        enemy_hp_fraction = [
            max(0.0, float(creatures[row][int(S.CreatureCol.HP)]))
            / max(1, int(creatures[row][int(S.CreatureCol.MAX_HP)]))
            for row in enemy_rows
        ]
        hand_attack_count = 0
        hand_skill_count = 0
        hand_power_count = 0
        hand_total_cost = 0
        hand_zero_cost = 0
        hand_x_cost = 0
        draw_count = 0
        discard_count = 0
        exhaust_count = 0
        for card in tables[int(S.Table.CARDS)]:
            zone = int(card[int(S.CardCol.ZONE)])
            if zone == int(S.Zone.HAND):
                meta = self._card_meta(card) or {}
                card_type = str(meta.get("type") or "").lower()
                if card_type == "attack":
                    hand_attack_count += 1
                elif card_type == "skill":
                    hand_skill_count += 1
                elif card_type == "power":
                    hand_power_count += 1
                cost = int(card[int(S.CardCol.ENERGY_COST)])
                if cost < 0:
                    hand_x_cost += 1
                else:
                    hand_total_cost += cost
                    if cost == 0:
                        hand_zero_cost += 1
            elif zone == int(S.Zone.DRAW):
                draw_count += 1
            elif zone == int(S.Zone.DISCARD):
                discard_count += 1
            elif zone == int(S.Zone.EXHAUST):
                exhaust_count += 1
        enemy_priority = {}
        for owner in enemy_rows:
            creature = creatures[owner]
            owner_hp = max(1, int(creature[int(S.CreatureCol.HP)]))
            owner_max_hp = max(
                1, int(creature[int(S.CreatureCol.MAX_HP)])
            )
            damage = enemy_damage.get(owner, 0)
            priority = (
                damage * 0.9
                + enemy_scaling.get(owner, 0.0) * 4.0
                + enemy_enrage.get(owner, 0.0) * 0.5
                + 4.0 * max(0.0, 1.0 - owner_hp / owner_max_hp)
            )
            # Prefer removing the damage source that is closest to dying.
            # Without this term a high-damage 58-HP enemy outranked a
            # 12-HP attacker all the way to the end of the fight.
            priority += 12.0 * damage / owner_hp
            enemy_priority[owner] = priority
        enemy_priority_floor = min(enemy_priority.values(), default=0.0)
        enrage_threat = sum(enemy_enrage.values())
        deck_count = 0
        if seat:
            try:
                deck_count = int(seat[int(S.SeatCol.DECK_COUNT)])
            except (IndexError, ValueError):
                deck_count = 0
        hand_count = sum(
            1
            for card in tables[int(S.Table.CARDS)]
            if int(card[int(S.CardCol.ZONE)]) == int(S.Zone.HAND)
        )
        state = {
            "seat": seat,
            "creatures": creatures,
            "enemies": enemy_rows,
            "enemy_damage": enemy_damage,
            "enemy_scaling": enemy_scaling,
            "enemy_enrage": enemy_enrage,
            "enemy_intent_type": enemy_intent_type,
            "enemy_power_by_row": enemy_power_by_row,
            "enrage_threat": enrage_threat,
            "enemy_priority": enemy_priority,
            "enemy_priority_floor": enemy_priority_floor,
            "player_power": player_power,
            "enemy_power": enemy_power,
            "enemy_hp_fraction": enemy_hp_fraction,
            "attacking_enemies": sum(1 for value in enemy_damage.values() if value > 0),
            "max_enemy_hit": max(enemy_damage.values(), default=0),
            "hand_attack_count": hand_attack_count,
            "hand_skill_count": hand_skill_count,
            "hand_power_count": hand_power_count,
            "hand_total_cost": hand_total_cost,
            "hand_zero_cost": hand_zero_cost,
            "hand_x_cost": hand_x_cost,
            "draw_count": draw_count,
            "discard_count": discard_count,
            "exhaust_count": exhaust_count,
            "incoming": incoming,
            "player_block": player_block,
            "energy": energy,
            "gold": gold,
            "hp": hp,
            "max_hp": max_hp,
            "hp_fraction": hp_fraction,
            "deck_count": deck_count,
            "hand_count": hand_count,
            "act_index": int(frame.gvals[int(S.G.ACT_INDEX)]),
            "act_floor": int(frame.gvals[int(S.G.ACT_FLOOR)]),
            "total_floor": int(frame.gvals[int(S.G.TOTAL_FLOOR)]),
            "combat_round": int(frame.gvals[int(S.G.COMBAT_ROUND)]),
            "room_type": int(frame.gvals[int(S.G.ROOM_TYPE)]),
            "combat_stance": self._stance(plan, frame, S),
        }
        state["lethal_action_keys"] = self._lethal_action_keys(frame, state)
        state["max_available_block"] = self._max_available_block(frame, state)
        return state

    def combat_features(
        self, frame: Any, state: dict[str, Any], context: _ActionContext
    ) -> list[float]:
        """Public, engine-independent feature vector for one combat action.

        This is the input of the optional SpireNet-distilled linear layer.  The
        feature construction itself uses only public tables and action labels.
        """
        return self._combat_features(frame, state, context, extended=False)

    def combat_features_v2(
        self, frame: Any, state: dict[str, Any], context: _ActionContext
    ) -> list[float]:
        return self._combat_features(frame, state, context, extended=True)

    def _combat_features(
        self,
        frame: Any,
        state: dict[str, Any],
        context: _ActionContext,
        *,
        extended: bool,
    ) -> list[float]:
        S = self.renderer.S
        feature_names = (
            _COMBAT_NUMERIC_FEATURES + _COMBAT_NUMERIC_V2_FEATURES
            if extended
            else _COMBAT_NUMERIC_FEATURES
        )
        numeric = {name: 0.0 for name in feature_names}
        card_bucket = -1
        if context.verb == PLAY_CARD:
            cards = frame.tables[int(S.Table.CARDS)].tolist()
            if 0 <= context.source_row < len(cards):
                card = cards[context.source_row]
                card_id = int(card[int(S.CardCol.CARD_ID)])
                card_bucket = card_id % COMBAT_CARD_BUCKETS
                meta = self._card_meta(card) or {}
                text = str(meta.get("text") or "").lower()
                keywords = " ".join(meta.get("keywords") or []).lower()
                card_type = str(meta.get("type") or "").lower()
                numeric["is_attack"] = 1.0 if card_type == "attack" else 0.0
                numeric["is_skill"] = 1.0 if card_type == "skill" else 0.0
                numeric["is_power"] = 1.0 if card_type == "power" else 0.0
                raw_cost = int(card[int(S.CardCol.ENERGY_COST)])
                cost = float(max(0, raw_cost))
                numeric["cost"] = min(cost, 5.0) / 3.0
                numeric["cost_x_energy"] = cost * float(state["energy"]) / 9.0
                numeric["x_cost"] = 1.0 if raw_cost < 0 or "cost x" in context.label.lower() else 0.0
                vars_ = meta.get("vars") or {}
                base_damage = _var(vars_, "Damage")
                damage, hits = self._attack_preview(frame, context, base_damage)
                total_damage = damage * hits
                if card_type != "attack" and base_damage <= 0:
                    total_damage = 0
                numeric["damage"] = min(total_damage, 60.0) / 20.0
                numeric["hits"] = min(hits, 10) / 3.0
                block_value = self._block_preview(
                    frame, context, _var(vars_, "Block") if meta.get("gains_block") else 0
                )
                if card_type != "skill" and not meta.get("gains_block"):
                    block_value = 0
                numeric["block"] = min(block_value, 60.0) / 20.0
                creatures = state["creatures"]
                target_row = context.target_row
                target = None
                if 0 <= target_row < len(creatures):
                    target = creatures[target_row]
                elif state["enemies"]:
                    target_row = max(
                        state["enemies"], key=lambda row: state["enemy_priority"].get(row, 0.0)
                    )
                    target = creatures[target_row]
                target_hp = int(target[int(S.CreatureCol.HP)]) if target is not None else 0
                target_block = int(target[int(S.CreatureCol.BLOCK)]) if target is not None else 0
                target_max = int(target[int(S.CreatureCol.MAX_HP)]) if target is not None else 0
                target_fraction = target_hp / max(1, target_max)
                numeric["target_hp_fraction"] = target_fraction
                numeric["target_priority"] = min(
                    30.0, state["enemy_priority"].get(target_row, 0.0) / 40.0
                )
                if extended:
                    numeric["card_upgrade"] = (
                        1.0
                        if int(card[int(S.CardCol.UPGRADE_LEVEL)]) > 0
                        else 0.0
                    )
                    target_damage = int(state["enemy_damage"].get(target_row, 0))
                    target_intent = state["enemy_intent_type"].get(target_row, "").lower()
                    target_powers = state["enemy_power_by_row"].get(target_row, {})
                    numeric["target_intent_attack"] = (
                        1.0
                        if target_damage > 0 or "attack" in target_intent
                        else 0.0
                    )
                    numeric["target_intent_damage"] = min(30.0, target_damage) / 20.0
                    numeric["target_intent_share"] = target_damage / max(
                        1, int(state["incoming"])
                    )
                    numeric["target_intent_block"] = (
                        1.0
                        if any(
                            word in target_intent
                            for word in ("block", "defend", "shield")
                        )
                        else 0.0
                    )
                    numeric["target_intent_buff"] = (
                        1.0
                        if any(
                            word in target_intent
                            for word in ("buff", "charge", "summon")
                        )
                        else 0.0
                    )
                    numeric["target_intent_debuff"] = (
                        1.0
                        if any(
                            word in target_intent
                            for word in ("debuff", "status", "weaken")
                        )
                        else 0.0
                    )
                    for name, key in (
                        ("strength", "target_strength"),
                        ("vulnerable", "target_vulnerable"),
                        ("weak", "target_weak"),
                        ("thorns", "target_thorns"),
                        ("poison", "target_poison"),
                    ):
                        numeric[key] = (
                            min(20.0, float(target_powers.get(name, 0.0))) / 10.0
                        )
                numeric["damage_x_missing_hp"] = numeric["damage"] * (1.0 - target_fraction)
                if total_damage > 0 and target is not None:
                    numeric["lethal_hit"] = (
                        1.0 if total_damage >= target_hp + target_block else 0.0
                    )
                numeric["draw"] = min(
                    5, _label_int(text, r"draw (\d+)") or 0
                ) / 3.0
                numeric["energy_gain"] = min(
                    5, _label_int(text, r"gain (\d+) energy") or 0
                ) / 3.0
                numeric["strength_gain"] = min(
                    8, _label_int(text, r"gain (\d+) strength") or 0
                ) / 3.0
                numeric["vulnerable"] = min(
                    5, _label_int(text, r"apply (\d+) vulnerable") or 0
                ) / 3.0
                numeric["weak"] = min(
                    5, _label_int(text, r"apply (\d+) weak") or 0
                ) / 3.0
                numeric["exhaust"] = 1.0 if ("exhaust" in text or "exhaust" in keywords) else 0.0
                rating = self._removal_rating(card)
                numeric["rating"] = float(rating) / 6.0 if rating is not None else 0.0
                numeric["lethal_plan"] = (
                    1.0
                    if (context.source_row, target_row) in state["lethal_action_keys"]
                    else 0.0
                )
        hp = max(1, int(state["hp"]))
        incoming = int(state["incoming"])
        numeric["incoming_fraction"] = min(3.0, incoming / hp)
        numeric["needed_block"] = min(
            30.0, max(0, incoming - int(state["player_block"])) / 20.0
        )
        numeric["lethal_incoming"] = (
            1.0 if incoming >= int(state["hp"]) + int(state["player_block"]) else 0.0
        )
        numeric["block_x_incoming"] = numeric["block"] * numeric["incoming_fraction"]
        numeric["survives_with_block"] = (
            1.0
            if int(state["player_block"]) + int(state["max_available_block"]) >= incoming
            else 0.0
        )
        numeric["hp_fraction"] = float(state["hp_fraction"])
        numeric["energy_fraction"] = min(3.0, float(state["energy"]) / 3.0)
        numeric["hand_size"] = min(10, int(state["hand_count"])) / 10.0
        numeric["enemy_count"] = min(4, len(state["enemies"])) / 4.0
        numeric["turn"] = min(20, int(state["combat_round"])) / 10.0
        numeric["act_index"] = min(3, int(state["act_index"])) / 3.0
        numeric["deck_count"] = min(40, int(state["deck_count"])) / 30.0
        numeric["is_end_turn"] = 1.0 if context.verb == END_TURN else 0.0
        numeric["unspent_energy"] = min(3.0, float(state["energy"]) / 3.0)
        numeric["potion_use"] = 1.0 if context.verb == USE_POTION else 0.0
        numeric["bias"] = 1.0
        vector = [1.0 if context.verb == verb else 0.0 for verb in _COMBAT_VERBS]
        vector.extend(numeric[name] for name in _COMBAT_NUMERIC_FEATURES)
        if extended:
            vector.extend(numeric[name] for name in _COMBAT_NUMERIC_V2_FEATURES)
        vector.extend(1.0 if i == card_bucket else 0.0 for i in range(COMBAT_CARD_BUCKETS))
        return vector

    def card_reward_features(
        self,
        frame: Any,
        state: dict[str, Any],
        plan: RunPlan,
        context: _ActionContext,
    ) -> list[float]:
        """Public feature vector for one card-reward choice."""
        S = self.renderer.S
        numeric = {name: 0.0 for name in _REWARD_NUMERIC_FEATURES}
        bucket = -1
        if context.verb == PICK_OFFER_CARD:
            cards = frame.tables[int(S.Table.CARDS)].tolist()
            if 0 <= context.source_row < len(cards):
                card = cards[context.source_row]
                card_id = int(card[int(S.CardCol.CARD_ID)])
                bucket = card_id % REWARD_CARD_BUCKETS
                meta = self._card_meta(card) or {}
                card_type = str(meta.get("type") or "").lower()
                rarity = str(meta.get("rarity") or "").lower()
                text = str(meta.get("text") or "").lower()
                vars_ = meta.get("vars") or {}
                numeric["is_attack"] = 1.0 if card_type == "attack" else 0.0
                numeric["is_skill"] = 1.0 if card_type == "skill" else 0.0
                numeric["is_power"] = 1.0 if card_type == "power" else 0.0
                numeric["rarity_common"] = 1.0 if rarity == "common" else 0.0
                numeric["rarity_uncommon"] = 1.0 if rarity == "uncommon" else 0.0
                numeric["rarity_rare"] = 1.0 if rarity == "rare" else 0.0
                numeric["cost"] = min(5.0, max(0.0, float(card[int(S.CardCol.ENERGY_COST)]))) / 3.0
                numeric["damage"] = min(60.0, float(_var(vars_, "Damage"))) / 20.0
                numeric["block"] = min(60.0, float(_var(vars_, "Block"))) / 20.0
                rating = self._removal_rating(card)
                numeric["rating"] = float(rating) / 6.0 if rating is not None else 0.0
                primary = plan.archetype.primary
                if primary and any(
                    token in f"{text} {' '.join(meta.get('keywords') or [])}".lower()
                    for token in primary.split("_")
                    if len(token) >= 3
                ):
                    numeric["primary_match"] = 1.0
                _, roles = self._role_matches(meta, plan)
                numeric["role_count"] = min(4, len(roles)) / 4.0
        score, _, _ = self._score_card_reward(context, state, plan, frame)
        numeric["heuristic"] = max(-2.0, min(2.0, float(score) / 20.0))
        numeric["deck_count"] = min(40, int(state["deck_count"])) / 30.0
        numeric["hp_fraction"] = float(state["hp_fraction"])
        numeric["gold"] = min(1000, int(state["gold"])) / 300.0
        numeric["act_index"] = min(3, int(state["act_index"])) / 3.0
        numeric["total_floor"] = min(60, int(state["total_floor"])) / 20.0
        numeric["is_skip"] = 1.0 if _is_skip_action(context) else 0.0
        numeric["is_pick"] = 1.0 if context.verb == PICK_OFFER_CARD else 0.0
        numeric["bias"] = 1.0
        vector = [1.0 if context.verb == verb else 0.0 for verb in _REWARD_VERBS]
        vector.extend(numeric[name] for name in _REWARD_NUMERIC_FEATURES)
        vector.extend(1.0 if i == bucket else 0.0 for i in range(REWARD_CARD_BUCKETS))
        return vector

    def _stance(self, plan: RunPlan, frame: Any, S: Any) -> str:
        try:
            room_type = int(frame.gvals[int(S.G.ROOM_TYPE)])
            room_name = self.renderer.name("enum:RoomType", room_type).lower()
        except Exception:  # noqa: BLE001 - unknown room type stays conservative
            room_name = ""
        if "boss" in room_name:
            return plan.combat_stance.boss
        if "elite" in room_name:
            return plan.combat_stance.elite
        return plan.combat_stance.normal

    def _cell(self, kind_name: str, state: dict[str, Any], plan: RunPlan) -> str:
        if kind_name == "COMBAT":
            threat = (
                "lethal"
                if state["incoming"] >= state["hp"] + state["player_block"]
                else "threat"
                if state["incoming"] > state["player_block"]
                else "safe"
            )
            resource = (
                "low" if state["hp_fraction"] <= plan.resources.hp_floor else "ok"
            )
            return f"combat:{state['combat_stance']}:{threat}:{resource}"
        return f"{kind_name.lower()}:{plan.archetype.primary}"

    # ------------------------------------------------------------------ scoring
    def _score(
        self,
        context: _ActionContext,
        kind_name: str,
        state: dict[str, Any],
        plan: RunPlan,
        frame: Any,
    ) -> tuple[float, str, str]:
        S = self.renderer.S
        if kind_name == "COMBAT":
            return self._score_combat(context, state, plan, frame)
        if kind_name == "MAP":
            return self._score_map(context, state, plan)
        if kind_name in {"CARD_REWARD", "BUNDLE"}:
            return self._score_card_reward(context, state, plan, frame)
        if kind_name == "SHOP":
            return self._score_shop(context, state, plan, frame)
        if kind_name == "EVENT":
            return self._score_option(context, kind_name, state, plan)
        if kind_name == "REST":
            return self._score_rest(context, state, plan)
        if kind_name == "TREASURE":
            if context.verb == OPEN_CHEST:
                return 5.0, "open treasure", ""
            if context.verb == PROCEED:
                return 1.0, "leave treasure", ""
        if kind_name == "REWARD":
            if context.verb == PROCEED:
                return 1.0, "leave remaining rewards", ""
            if context.verb in {CHOOSE_OPTION, PICK_OFFER_CARD}:
                label = context.label.lower()
                if context.verb == PICK_OFFER_CARD or re.search(r"\bcard\b", label):
                    return 8.0, "take card reward before potion", ""
                if re.search(r"\bpotion\b", label):
                    return 5.0, "collect potion after cards", ""
                return 6.0, "collect reward", ""
        if kind_name == "CONFIRM":
            if context.verb in {PROCEED, CONFIRM_SELECTION}:
                return 4.0, "confirm", ""
            if context.verb == CANCEL:
                return 0.0, "cancel", ""
        if kind_name in {"CARD_SELECT", "SELECT_CARD"}:
            sel_min = int(frame.gvals[int(S.G.SEL_MIN)])
            sel_count = int(frame.gvals[int(S.G.SEL_COUNT)])
            if context.verb == SELECT_CARD:
                if sel_min > 0 and sel_count >= sel_min:
                    return -2.0, "selection is already full", ""
                sub = int(frame.gvals[int(S.G.KIND_SUB)])
                if int(sub) == int(S.CardSelectSub.DECK_REMOVAL):
                    return self._removal_card_score(context, frame)
                if int(sub) == int(S.CardSelectSub.DECK_UPGRADE):
                    return self._upgrade_card_score(context, frame)
                score, reason, _ = self._card_score(
                    context, state, plan, frame, for_reward=False
                )
                return score, reason, ""
            if context.verb == CONFIRM_SELECTION:
                if sel_count >= sel_min:
                    return 12.0, "confirm card selection", ""
                return 0.5, "select a card first", ""
            if context.verb in {PROCEED, SKIP}:
                return 2.0, "proceed", ""
            if context.verb == CANCEL:
                return 0.0, "cancel selection", ""
        if context.verb == CHOOSE_OPTION:
            return self._score_option(context, kind_name, state, plan)
        if context.verb == PICK_OFFER_CARD:
            return self._score_card_reward(context, state, plan, frame)
        if context.verb == CRYSTAL_CLICK:
            return 1.0, "crystal choice", ""
        if context.verb in {PROCEED, CONFIRM_SELECTION, SKIP}:
            return 2.0, "continue", ""
        if context.verb == OPEN_CHEST:
            return 3.0, "open", ""
        if context.verb == END_TURN:
            return 1.0, "end turn", ""
        return 0.0, "unclassified legal action", ""

    def _score_combat(
        self,
        context: _ActionContext,
        state: dict[str, Any],
        plan: RunPlan,
        frame: Any,
    ) -> tuple[float, str, str]:
        S = self.renderer.S
        if context.verb == END_TURN:
            return 0.6, "end turn", ""
        if context.verb in {USE_POTION, DISCARD_POTION}:
            incoming = state["incoming"]
            hp_fraction = state["hp_fraction"]
            lethal = incoming >= state["hp"] + state["player_block"]
            if context.verb == DISCARD_POTION:
                return -2.0, "do not discard potion", ""
            if lethal:
                return 14.0, "potion to survive a lethal turn", ""
            if incoming >= max(14, int(0.35 * state["max_hp"])) or (
                hp_fraction <= plan.resources.hp_floor and incoming > 0
            ):
                return 8.0, "potion for a dangerous turn", ""
            return -1.0, "save potion", ""
        if context.verb in {CONFIRM_SELECTION, PROCEED}:
            return 3.0, "confirm combat choice", ""
        if context.verb == CANCEL:
            return 0.0, "cancel combat choice", ""
        if context.verb != PLAY_CARD:
            return 0.0, "unclassified combat action", ""

        cards = frame.tables[int(S.Table.CARDS)].tolist()
        if not 0 <= context.source_row < len(cards):
            return 0.0, "card row unavailable", ""
        card = cards[context.source_row]
        meta = self._card_meta(card)
        if meta is None:
            return 1.0, "card metadata unavailable", ""
        card_type = str(meta.get("type") or "").lower()
        if card_type in {"curse", "status"}:
            return -8.0, f"avoid {card_type}", ""
        vars_ = meta.get("vars") or {}
        base_damage = _var(vars_, "Damage")
        base_block = _var(vars_, "Block")
        if meta.get("gains_block") and base_block <= 0:
            base_block = 5
        if card_type == "attack" and base_damage <= 0:
            base_damage = 5
        cost = int(card[int(S.CardCol.ENERGY_COST)])
        energy = state["energy"]
        if cost > energy and not (int(card[int(S.CardCol.COST_FLAGS)]) & 1):
            return -6.0, "card exceeds remaining energy", ""

        target_row = context.target_row
        target = None
        if 0 <= target_row < len(state["creatures"]):
            target = state["creatures"][target_row]
        hp_fraction = state["hp_fraction"]
        incoming = state["incoming"]
        needed = max(0, incoming - state["player_block"])
        lethal_turn = incoming >= state["hp"] + state["player_block"]
        need_to_survive = max(0, incoming - state["hp"] - state["player_block"] + 1)
        can_survive = (
            lethal_turn
            and self._max_available_block(frame, state) >= need_to_survive
        )
        stance = state["combat_stance"]
        defensive = stance in {"defensive", "balanced"} and needed > 0
        if hp_fraction <= plan.resources.hp_floor:
            defensive = True
        role_score = self._role_match(meta, plan)
        text = str(meta.get("text") or "").lower()

        damage, hits = self._attack_preview(frame, context, base_damage)
        total_damage = damage * hits
        block_value = self._block_preview(frame, context, base_block)

        if card_type == "power":
            score = 4.5 + role_score
            if "strength" in text or "energy" in text or "draw" in text:
                score += 2.0
            if state["combat_round"] <= 1:
                score += 2.0
            if incoming >= 20:
                score -= 2.0
            if lethal_turn:
                score -= 30.0
                if can_survive:
                    score -= 25.0
            return score - cost * 0.15, f"power {meta.get('rarity', '')}", ""

        if card_type == "skill" or block_value > 0:
            score = 3.0 + block_value * 0.9 + role_score
            if block_value > 0 and needed > 0:
                score += min(block_value, needed) * BLOCK_NEEDED_WEIGHT
                if block_value >= needed:
                    score += 4.0
                    if needed >= 0.45 * state["hp"]:
                        score += 4.0
                if incoming >= DEFENSE_URGENCY_THRESHOLD * state["hp"]:
                    score += DEFENSE_URGENCY_BONUS
            if lethal_turn and block_value > 0:
                if can_survive:
                    score += SURVIVAL_BLOCK_BONUS
                else:
                    score += 4.0
            if lethal_turn and block_value >= needed:
                score += 40.0
            if "draw" in text:
                score += 2.0
            if "energy" in text and "gain" in text:
                score += 2.5
            if "vulnerable" in text or "weak" in text or "frail" in text:
                score += 2.0
                if target_row in state["enemy_priority"]:
                    score += min(6.0, state["enemy_priority"][target_row] * 0.15)
            if "exhaust" in text:
                score += 0.5
            if defensive:
                score *= DEFENSIVE_MULTIPLIER
            if lethal_turn and block_value < needed and target is None:
                score -= 20.0
            if state.get("enrage_threat", 0.0) > 0:
                # Every Skill feeds Enrage. Do not block "for free".
                score -= 2.5 * state["enrage_threat"]
            return score - cost * SKILL_COST_PENALTY, "skill", ""

        if card_type == "attack":
            score = 4.0 + total_damage * 0.8 + role_score + ATTACK_FLAT
            if block_value > 0 and needed > 0:
                score += block_value * 0.9 + min(block_value, needed) * BLOCK_NEEDED_WEIGHT
                if lethal_turn:
                    score += 40.0 if can_survive else 4.0
            if target is not None:
                target_hp = int(target[int(S.CreatureCol.HP)])
                target_block = int(target[int(S.CreatureCol.BLOCK)])
                priority = state["enemy_priority"].get(target_row, 0.0)
                relative_priority = max(
                    0.0, priority - state["enemy_priority_floor"]
                )
                score += min(12.0, relative_priority * TARGET_PRIORITY_WEIGHT)
                if (context.source_row, target_row) in state["lethal_action_keys"]:
                    score += LETHAL_PLAN_BONUS
                effective_damage = max(0, total_damage - target_block)
                if total_damage >= target_hp + target_block:
                    score += 22.0
                    reason = "lethal attack"
                else:
                    # Attacks into a large block accomplish nothing and delay
                    # killing a target that is already close to death.
                    if target_block > 0:
                        if effective_damage <= 0:
                            score -= min(10.0, 0.5 * total_damage)
                        else:
                            score -= min(8.0, 0.4 * min(total_damage, target_block))
                    target_max_hp = max(
                        1, int(target[int(S.CreatureCol.MAX_HP)])
                    )
                    score += 2.0 * max(0.0, 1.0 - target_hp / target_max_hp)
                    if effective_damage >= target_hp:
                        score += 12.0
                        reason = "finish attack"
                    else:
                        remaining = max(
                            1, target_hp + target_block - effective_damage
                        )
                        score += 4.0 * min(1.0, effective_damage / max(1, target_hp))
                        if TEMPO_FINISH_BONUS > 0 and remaining <= 12:
                            # One more ordinary attack (or a slightly better
                            # hand) finishes next turn; blocking now would give
                            # the enemy an extra attack and let scaling powers
                            # snowball.
                            score += TEMPO_FINISH_BONUS * (1.0 - remaining / 12.0)
                        reason = "attack highest-priority target"
            else:
                reason = "attack"
                if "all enemies" in text or "all enemy" in text:
                    score += sum(state["enemy_priority"].values()) * 0.6
            if "vulnerable" in text or "strength" in text:
                score += 1.0
            if "enemy gains" in text and "strength" in text:
                # Fight Me-style cards hand the enemy permanent Strength.
                # The grid kept playing them at low HP and died to the
                # resulting boss attack.
                score -= 8.0
            if stance == "aggressive":
                score *= 1.15
            elif stance == "defensive":
                score *= 0.9
            if needs_defense(incoming, state["player_block"], state["hp"]) and not defensive:
                score -= 2.0
            if lethal_turn and target is not None:
                target_hp = int(target[int(S.CreatureCol.HP)])
                target_block = int(target[int(S.CreatureCol.BLOCK)])
                kills_target = total_damage >= target_hp + target_block
                if kills_target and state["enemy_damage"].get(target_row, 0) > 0:
                    score += 80.0
                elif can_survive:
                    score -= 30.0
                elif not kills_target:
                    score -= 12.0
            return score - cost * ATTACK_COST_PENALTY, reason, ""

        return 1.0 + role_score, f"{card_type or 'card'} action", ""

    def _score_map(
        self, context: _ActionContext, state: dict[str, Any], plan: RunPlan
    ) -> tuple[float, str, str]:
        if context.verb != TRAVEL:
            if context.verb == PROCEED:
                return 1.0, "continue map", ""
            return 0.0, "map action", ""
        label = context.label.lower()
        score = 2.0
        reason = "route"
        for node in plan.route.preferred_nodes:
            if _node_match(node, label):
                score += 3.0
                reason = f"preferred node {node}"
                break
        for node in plan.route.avoid_nodes:
            if _node_match(node, label):
                score -= 5.0
                reason = f"avoid node {node}"
                break
        if "elite" in label:
            if plan.route.risk_level == "high" and state["hp_fraction"] >= 0.75:
                score += 1.5
            elif plan.route.risk_level == "low":
                score -= 3.0
            if state["hp_fraction"] < 0.7:
                score -= 6.0
            elif state["hp_fraction"] < 0.85 and state["act_index"] == 0:
                score -= 2.0
        if "rest" in label and state["hp_fraction"] < 0.7:
            score += 3.0
        if "shop" in label and state["gold"] >= plan.resources.gold_reserve + 30:
            score += 1.5
        return score, reason, ""

    def _score_card_reward(
        self,
        context: _ActionContext,
        state: dict[str, Any],
        plan: RunPlan,
        frame: Any,
    ) -> tuple[float, str, str]:
        if _is_skip_action(context):
            score = 0.6
            if not plan.deck.role_targets:
                score += 0.5
            # Deck pressure is a soft preference, not a hard "never pick"
            # rule: SpireNet keeps taking premium cards even from a 30-card
            # deck, while skipping weak offers after the starter cards.
            score += 0.9 * max(0, state["deck_count"] - 15)
            return score, "skip reward", ""
        if context.verb in {PROCEED, CONFIRM_SELECTION}:
            return 3.0, "collect card reward", ""
        if context.verb != PICK_OFFER_CARD:
            return 0.0, "card reward action", ""
        score, reason, rarity = self._card_score(
            context, state, plan, frame, for_reward=True
        )
        impact = ""
        if rarity == "rare":
            impact = f"rare card offer: {reason}"
        if rarity == "rare" and plan.deck.rare_card_policy == "always_take":
            score += 2.0
        elif rarity == "rare" and plan.deck.rare_card_policy == "skip":
            score -= 4.0
        elif rarity == "rare" and plan.deck.rare_card_policy == "pivot":
            score += 1.5
        return score, reason, impact

    def _score_shop(
        self,
        context: _ActionContext,
        state: dict[str, Any],
        plan: RunPlan,
        frame: Any,
    ) -> tuple[float, str, str]:
        if context.verb == PROCEED:
            return 2.0, "leave shop", ""
        if context.verb == SKIP:
            return 1.0, "skip shop offer", ""
        if context.verb != PICK_OFFER_CARD:
            return 0.0, "shop action", ""
        score, reason, _ = self._card_score(
            context, state, plan, frame, for_reward=True
        )
        price = _price_from_label(context.label)
        gold = state["gold"]
        reserve = plan.resources.gold_reserve
        if price is not None:
            score -= price * 0.12
            if price > max(0, gold - reserve):
                score -= 100.0
                reason = f"{reason}; violates gold reserve"
        if gold <= reserve:
            score -= 2.0
        return score, f"shop {reason}", ""

    def _score_option(
        self,
        context: _ActionContext,
        kind_name: str,
        state: dict[str, Any],
        plan: RunPlan,
    ) -> tuple[float, str, str]:
        if context.verb in {PROCEED, SKIP, CONFIRM_SELECTION}:
            base = 2.0
            reason = "continue option"
        elif context.verb == CHOOSE_OPTION:
            base = 1.0
            reason = "event option"
        else:
            return 0.0, "option action", ""
        label = context.label.lower()
        score = base
        negatives = (
            "curse",
            "guilty",
            "sacrifice",
            "lose ",
            "hp loss",
            "damage",
            "injury",
            "wound",
            "decay",
            "void",
            "shame",
            "regret",
            "doubt",
        )
        positives = (
            "relic",
            "gold",
            "potion",
            "upgrade",
            "remove",
            "transform",
            "heal",
            "max hp",
            "obtain",
            "gain",
            "duplicate",
        )
        for word in negatives:
            if re.search(rf"\b{re.escape(word.strip())}\b", label):
                score -= 5.0
                reason = f"avoid {word.strip()}"
        for word in positives:
            if re.search(rf"\b{re.escape(word.strip())}\b", label):
                score += 2.0
        if kind_name == "EVENT":
            score += 0.4
        return score, reason, ""

    def _score_rest(
        self,
        context: _ActionContext,
        state: dict[str, Any],
        plan: RunPlan,
    ) -> tuple[float, str, str]:
        label = context.label.lower()
        if context.verb in {PROCEED, SKIP}:
            return 1.5, "leave rest site", ""
        if context.verb != CHOOSE_OPTION:
            return 0.0, "rest action", ""
        score = 1.0
        if "rest" in label or "heal" in label:
            score += 6.0 if state["hp_fraction"] < 0.75 else 1.5
            reason = "rest for hp"
        elif "smith" in label or "upgrade" in label:
            score += 5.0 if state["hp_fraction"] >= 0.75 else 0.5
            reason = "upgrade a card"
        elif "remove" in label:
            score += 2.0
            reason = "remove a card"
        else:
            reason = "rest option"
        return score, reason, ""

    # ------------------------------------------------------------------- cards
    def _card_score(
        self,
        context: _ActionContext,
        state: dict[str, Any],
        plan: RunPlan,
        frame: Any,
        *,
        for_reward: bool,
    ) -> tuple[float, str, str]:
        S = self.renderer.S
        cards = frame.tables[int(S.Table.CARDS)].tolist()
        if not 0 <= context.source_row < len(cards):
            return 0.0, "card row unavailable", ""
        card = cards[context.source_row]
        meta = self._card_meta(card)
        if meta is None:
            return 0.5, "card metadata unavailable", ""
        card_type = str(meta.get("type") or "").lower()
        rarity = str(meta.get("rarity") or "").lower()
        cost = int(card[int(S.CardCol.ENERGY_COST)])
        text = str(meta.get("text") or "").lower()
        vars_ = meta.get("vars") or {}
        damage = _var(vars_, "Damage")
        block_value = _var(vars_, "Block") if meta.get("gains_block") else 0
        role_score, roles = self._role_matches(meta, plan)
        if card_type in {"curse", "status"}:
            return -8.0, f"avoid {card_type}", rarity
        base = _RARITY_SCORE.get(rarity, 1.0)
        type_bonus = {"attack": 2.0, "skill": 1.5, "power": 2.6}.get(card_type, 0.8)
        score = base + type_bonus + role_score - cost * 0.15
        score += damage * 0.12 + block_value * 0.18
        rating = self._removal_rating(card)
        if rating is not None:
            score += rating * 1.4
            if for_reward and state["deck_count"] >= 20 and rating <= 3:
                score -= 5.0
        if "enemy gains" in text and "strength" in text:
            score -= 6.0
        primary = plan.archetype.primary
        if primary and any(token in f"{text} {' '.join(meta.get('keywords') or [])}".lower()
                           for token in primary.split("_") if len(token) >= 3):
            score += 1.6
        if plan.resources.gold_reserve and for_reward:
            score += 0.2
        if not plan.deck.role_targets and for_reward:
            score -= 1.0
        reason = f"{rarity or card_type} {card_type}: {', '.join(sorted(roles)) or 'general'}"
        return score, reason, rarity

    def _role_match(self, meta: dict[str, Any], plan: RunPlan) -> float:
        score, _ = self._role_matches(meta, plan)
        return score

    def _role_matches(
        self, meta: dict[str, Any], plan: RunPlan
    ) -> tuple[float, set[str]]:
        roles = _card_roles(meta)
        targets = set(plan.deck.role_targets)
        keep = set(plan.deck.keep_roles)
        remove = set(plan.deck.remove_roles)
        score = 2.0 * len(roles & targets) + 0.5 * len(roles & keep)
        score -= 1.5 * len(roles & remove)
        return score, roles

    def _lethal_action_keys(
        self, frame: Any, state: dict[str, Any]
    ) -> frozenset[tuple[int, int]]:
        """Attacks that belong to a minimum-energy immediate lethal plan."""
        S = self.renderer.S
        cards = frame.tables[int(S.Table.CARDS)].tolist()
        energy = max(0, int(state["energy"]))
        attacks: list[tuple[int, int, int]] = []
        for row_index, card in enumerate(cards):
            if int(card[int(S.CardCol.ZONE)]) != int(S.Zone.HAND):
                continue
            meta = self._card_meta(card)
            if meta is None or str(meta.get("type") or "").lower() != "attack":
                continue
            cost = int(card[int(S.CardCol.ENERGY_COST)])
            if cost < 0 or cost > energy:
                continue
            attacks.append((row_index, cost, 0))
        keys: set[tuple[int, int]] = set()
        if not attacks:
            return frozenset()
        for target_row in state["enemies"]:
            target = state["creatures"][target_row]
            hp = int(target[int(S.CreatureCol.HP)])
            block = int(target[int(S.CreatureCol.BLOCK)])
            need = max(0, hp + block)
            if need <= 0:
                continue
            options: list[tuple[int, int, int]] = []
            for row_index, cost, _ in attacks:
                context = _ActionContext(0, PLAY_CARD, row_index, target_row, "")
                damage, hits = self._attack_preview(frame, context, 0)
                if damage <= 0:
                    continue
                options.append((row_index, cost, min(need, damage * hits)))
            if not options:
                continue

            def min_costs(excluded: int | None) -> list[float]:
                best = [float("inf")] * (need + 1)
                best[0] = 0.0
                for row_index, cost, damage in options:
                    if row_index == excluded:
                        continue
                    for dealt in range(need, -1, -1):
                        if best[dealt] == float("inf"):
                            continue
                        nxt = min(need, dealt + damage)
                        candidate = best[dealt] + cost
                        if candidate < best[nxt] and candidate <= energy:
                            best[nxt] = candidate
                return best

            overall = min_costs(None)
            if overall[need] == float("inf"):
                continue
            for row_index, cost, damage in options:
                without = min_costs(row_index)
                remaining = max(0, need - damage)
                if without[remaining] == float("inf"):
                    continue
                if cost + without[remaining] == overall[need]:
                    keys.add((row_index, target_row))
        return frozenset(keys)

    def _max_available_block(self, frame: Any, state: dict[str, Any]) -> int:
        """Best block this hand can produce within the remaining energy."""
        S = self.renderer.S
        cards = frame.tables[int(S.Table.CARDS)].tolist()
        energy = max(0, int(state["energy"]))
        best = [0] * (energy + 1)
        for index, card in enumerate(cards):
            if int(card[int(S.CardCol.ZONE)]) != int(S.Zone.HAND):
                continue
            meta = self._card_meta(card)
            if meta is None:
                continue
            if str(meta.get("type") or "").lower() in {"curse", "status"}:
                continue
            cost = int(card[int(S.CardCol.ENERGY_COST)])
            if cost < 0 or cost > energy:
                continue
            base_block = _var(meta.get("vars") or {}, "Block")
            if meta.get("gains_block") and base_block <= 0:
                base_block = 5
            block_value = self._shown_value(
                frame,
                S.Table.CARDS,
                index,
                ("CalculatedBlock", "Block"),
                -1,
            )
            if block_value is None:
                block_value = base_block
            if block_value <= 0:
                continue
            for spent in range(energy, cost - 1, -1):
                best[spent] = max(best[spent], best[spent - cost] + block_value)
        return max(best)

    def _removal_card_score(
        self, context: _ActionContext, frame: Any
    ) -> tuple[float, str, str]:
        S = self.renderer.S
        cards = frame.tables[int(S.Table.CARDS)].tolist()
        if not 0 <= context.source_row < len(cards):
            return 0.0, "card row unavailable", ""
        card = cards[context.source_row]
        rating = self._removal_rating(card)
        if rating is None:
            return 5.0, "remove card", ""
        upgrade = int(card[int(S.CardCol.UPGRADE_LEVEL)])
        score = 10.0 - rating * 2.0 - upgrade * 0.5
        return score, "remove lowest-value card", ""

    def _upgrade_card_score(
        self, context: _ActionContext, frame: Any
    ) -> tuple[float, str, str]:
        S = self.renderer.S
        cards = frame.tables[int(S.Table.CARDS)].tolist()
        if not 0 <= context.source_row < len(cards):
            return 0.0, "card row unavailable", ""
        card = cards[context.source_row]
        rating = self._removal_rating(card)
        if rating is None:
            return 6.0, "upgrade card", ""
        score = 2.0 + rating * 2.0
        if int(card[int(S.CardCol.UPGRADE_LEVEL)]) > 0:
            score -= 3.0
        return score, "upgrade highest-value card", ""

    def _removal_rating(self, card: Any) -> int | None:
        if not USE_STATIC_RATINGS:
            return None
        S = self.renderer.S
        row = list(card)
        getter = getattr(self.renderer, "card_removal_rating", None)
        if not callable(getter):
            return None
        try:
            value = getter(int(row[int(S.CardCol.CARD_ID)]))
        except Exception:  # noqa: BLE001
            return None
        return int(value) if value is not None else None

    def _card_meta(self, card_row: Any) -> dict[str, Any] | None:
        S = self.renderer.S
        row = list(card_row)
        card_id = int(row[int(S.CardCol.CARD_ID)])
        upgrade = int(row[int(S.CardCol.UPGRADE_LEVEL)])
        return self.renderer._card_meta(card_id, upgrade)

    def _attack_preview(
        self, frame: Any, context: _ActionContext, base_damage: int
    ) -> tuple[int, int]:
        damage = self._shown_value(
            frame,
            self.renderer.S.Table.CARDS,
            context.source_row,
            ("CalculatedDamage", "Damage", "OstyDamage"),
            context.target_row,
        )
        hits = self._shown_value(
            frame,
            self.renderer.S.Table.CARDS,
            context.source_row,
            ("CalculatedHits", "HitCount"),
            context.target_row,
        )
        return (
            max(0, damage if damage is not None else base_damage),
            max(1, hits if hits is not None else 1),
        )

    def _block_preview(
        self, frame: Any, context: _ActionContext, base_block: int
    ) -> int:
        block = self._shown_value(
            frame,
            self.renderer.S.Table.CARDS,
            context.source_row,
            ("CalculatedBlock", "Block", "Summon"),
            context.target_row,
        )
        return max(0, block if block is not None else base_block)

    def _shown_value(
        self,
        frame: Any,
        owner_table: Any,
        owner_row: int,
        names: tuple[str, ...],
        target_row: int,
    ) -> int | None:
        """Read the host's public preview variable, mirroring SpireNet's ``_shown``."""
        S = self.renderer.S
        vocab = getattr(self.renderer, "vocab", None)
        if vocab is None:
            return None
        try:
            index = vocab["var_name"].index
            ids = [int(index[name]) for name in names if name in index]
        except Exception:  # noqa: BLE001 - hand-built test renderers have no vocab
            return None
        if not ids:
            return None
        vars_table = frame.tables[int(S.Table.VARS)].tolist()
        match = None
        fallback = None
        for row in vars_table:
            if int(row[int(S.VarCol.OWNER_TABLE)]) != int(owner_table):
                continue
            if int(row[int(S.VarCol.OWNER_ROW)]) != int(owner_row):
                continue
            if int(row[int(S.VarCol.VAR_ID)]) not in ids:
                continue
            target = int(row[int(S.VarCol.TARGET_ROW)])
            if target == int(target_row):
                match = row
                break
            if target == -1 and fallback is None:
                fallback = row
        chosen = match if match is not None else fallback
        if chosen is None:
            return None
        return int(chosen[int(S.VarCol.SHOWN)])


def _var(vars_: dict[str, Any], name: str) -> int:
    value = vars_.get(name)
    if not isinstance(value, dict):
        return 0
    try:
        return int(value.get("base") or 0)
    except (TypeError, ValueError):
        return 0


def _label_int(text: str, pattern: str) -> int | None:
    match = re.search(pattern, text)
    if match is None:
        return None
    try:
        return int(match.group(1))
    except (IndexError, ValueError):
        return None


def _card_roles(meta: dict[str, Any]) -> set[str]:
    text = str(meta.get("text") or "").lower()
    keywords = [str(item).lower() for item in (meta.get("keywords") or [])]
    joined = f"{text} {' '.join(keywords)}"
    card_type = str(meta.get("type") or "").lower()
    roles: set[str] = set()
    if card_type == "attack":
        roles.add("attack")
    if meta.get("gains_block"):
        roles.add("block")
    if "all enemies" in text or "all enemy" in text:
        roles.add("aoe")
    if "draw" in text:
        roles.add("draw")
    if "energy" in text and "gain" in text:
        roles.add("energy")
    if "exhaust" in joined:
        roles.add("exhaust")
    if any(word in text for word in ("vulnerable", "weak", "frail")):
        roles.add("debuff")
    if "strength" in text or "dexterity" in text:
        roles.add("scaling")
    if "heal" in text or "max hp" in text:
        roles.add("heal")
    if card_type == "power":
        roles.add("scaling")
        roles.add("utility")
    if card_type == "skill" and not (roles & {"block", "draw", "energy", "debuff"}):
        roles.add("utility")
    return roles


def _node_match(node: str, label: str) -> bool:
    value = node.strip().lower()
    if not value:
        return False
    aliases = {
        "monster": "monster",
        "fight": "monster",
        "elite": "elite",
        "rest": "rest",
        "camp": "rest",
        "shop": "shop",
        "store": "shop",
        "event": "event",
        "treasure": "treasure",
        "chest": "treasure",
        "boss": "boss",
    }
    return aliases.get(value, value) in label


def _price_from_label(label: str) -> int | None:
    match = re.search(r"\bprice\s+(\d+)\b", label.lower())
    return int(match.group(1)) if match else None


def needs_defense(incoming: int, block: int, hp: int) -> bool:
    return incoming > block and incoming >= max(8, hp * 0.25)


def _finite(value: float) -> float:
    return value if math.isfinite(value) else 0.0
