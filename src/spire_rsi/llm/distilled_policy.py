"""Runtime adapter for the teacher-distilled low-level candidate scorer.

The policy grid remains the fallback for any decision kind without a trained
head.  A model is a small masked-softmax MLP; this module only evaluates the
candidate logits and turns them into the same ``GridDecision`` record the grid
returns.  No teacher model is loaded or called at runtime.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

from .decision_features import (
    GENERIC_FEATURE_VERSION,
    generic_action_features,
)
from .entity_features import ENTITY_FEATURE_VERSION, entity_features
from .policy_grid import (
    GridDecision,
    PolicyGrid,
    combat_feature_names,
    combat_feature_names_v2,
    combat_state_features,
)


def _combat_feature_version() -> str:
    return f"combat-feature-v1:{len(combat_feature_names())}"


def _combat_feature_version_v2() -> str:
    return f"combat-feature-v2:{len(combat_feature_names_v2())}"


class CandidateModel:
    """A serialized masked-softmax MLP for one decision kind."""

    def __init__(self, payload: Mapping[str, Any]) -> None:
        self.payload = dict(payload)
        self.members: list[CandidateModel] = []
        ensemble_payloads = payload.get("ensemble")
        if isinstance(ensemble_payloads, list) and ensemble_payloads:
            self.members = [
                CandidateModel(item)
                for item in ensemble_payloads
                if isinstance(item, Mapping)
            ]
            if not self.members:
                raise ValueError("ensemble payload has no valid members")
            first = self.members[0]
            for member in self.members[1:]:
                if (
                    member.kind != first.kind
                    or member.feature_dim != first.feature_dim
                    or member.state_dim != first.state_dim
                    or member.entity_dim != first.entity_dim
                    or member.input_dim != first.input_dim
                    or member.action_context != first.action_context
                ):
                    raise ValueError("ensemble members have incompatible shapes")
            self.kind = first.kind
            self.feature_version = first.feature_version
            self.feature_dim = first.feature_dim
            self.state_dim = first.state_dim
            self.entity_dim = first.entity_dim
            self.input_dim = first.input_dim
            self.skip_bias = first.skip_bias
            self.action_context = first.action_context
            self.weights = []
            self.biases = []
            self.mean = None
            self.std = None
            self.normalize_full = False
            return
        self.kind = str(payload.get("kind", ""))
        self.feature_version = str(payload.get("feature_version", ""))
        self.feature_dim = int(payload.get("feature_dim", 0))
        self.state_dim = int(payload.get("state_dim", 0))
        self.entity_dim = int(payload.get("entity_dim", 0))
        self.input_dim = int(payload.get("input_dim", 0))
        self.skip_bias = float(payload.get("skip_bias", 0.0) or 0.0)
        self.action_context = str(payload.get("action_context", "none") or "none")
        if self.action_context not in {"none", "centered"}:
            raise ValueError(
                f"unknown action_context in model payload: {self.action_context}"
            )
        weights = payload.get("weights") or []
        biases = payload.get("biases") or []
        if not weights or len(weights) != len(biases):
            raise ValueError("model payload has no consistent layers")
        self.weights = [np.asarray(layer, dtype=np.float64) for layer in weights]
        self.biases = [np.asarray(layer, dtype=np.float64) for layer in biases]
        if self.weights[-1].shape[0] != 1:
            raise ValueError("candidate model must emit one scalar per candidate")
        feature_width = self.feature_dim * (
            2 if self.action_context == "centered" else 1
        )
        expected = feature_width + self.state_dim + self.entity_dim
        if expected != self.input_dim:
            raise ValueError(
                f"model input width {self.input_dim} does not match parts {expected}"
            )
        normalization = payload.get("normalization")
        self.mean: np.ndarray | None = None
        self.std: np.ndarray | None = None
        self.normalize_full = False
        if isinstance(normalization, Mapping):
            mean = normalization.get("mean")
            std = normalization.get("std")
            if mean is not None and std is not None:
                self.mean = np.asarray(mean, dtype=np.float64)
                self.std = np.asarray(std, dtype=np.float64)
                if self.mean.shape == (self.input_dim,) and self.std.shape == (
                    self.input_dim,
                ):
                    self.normalize_full = True
                elif self.mean.shape != (feature_width,) or self.std.shape != (
                    feature_width,
                ):
                    raise ValueError(
                        "normalization shape does not match feature_dim or input_dim"
                    )

    def score(self, features: np.ndarray) -> np.ndarray:
        """Return one logit per row; rows must be legal candidates."""
        matrix = np.asarray(features, dtype=np.float64)
        if matrix.ndim != 2 or matrix.shape[1] != self.input_dim:
            raise ValueError(
                f"candidate matrix {matrix.shape} does not match input width "
                f"{self.input_dim}"
            )
        if self.members:
            return np.mean(
                np.stack([member.score(matrix) for member in self.members]),
                axis=0,
            )
        if self.mean is not None and self.std is not None:
            matrix = matrix.copy()
            if self.normalize_full:
                matrix = (matrix - self.mean) / self.std
            else:
                matrix[:, : self.feature_dim] = (
                    matrix[:, : self.feature_dim] - self.mean
                ) / self.std
        activation = matrix
        for index, (weight, bias) in enumerate(
            zip(self.weights, self.biases, strict=True)
        ):
            if weight.shape[1] != activation.shape[1]:
                raise ValueError("layer width does not match candidate input")
            activation = activation @ weight.T + bias
            if index < len(self.weights) - 1:
                activation = np.maximum(activation, 0.0)
        return activation[:, 0]


def load_model_dir(path: str | Path) -> dict[str, CandidateModel]:
    """Load every ``*.json`` model in a directory, keyed by its ``kind``."""
    root = Path(path)
    if not root.is_dir():
        raise FileNotFoundError(f"low-level model directory not found: {root}")
    models: dict[str, CandidateModel] = {}
    for file_path in sorted(root.glob("*.json")):
        try:
            payload = json.loads(file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict) or "kind" not in payload:
            continue
        try:
            model = CandidateModel(payload)
        except ValueError:
            continue
        if model.kind:
            models[model.kind] = model
    return models


class DistilledLowLevelPolicy:
    """Use a trained candidate model for supported kinds, grid otherwise."""

    name = "distilled_low_level"

    def __init__(
        self,
        grid: PolicyGrid,
        models: Mapping[str, CandidateModel],
        card_reward_mode: str = "model",
        confidence_threshold: float | None = None,
    ) -> None:
        if card_reward_mode not in {"model", "skip_gate"}:
            raise ValueError(f"unknown card_reward_mode: {card_reward_mode}")
        if confidence_threshold is not None and not 0.0 <= confidence_threshold <= 1.0:
            raise ValueError("confidence_threshold must be in [0, 1]")
        self.grid = grid
        self.models = dict(models)
        self.card_reward_mode = card_reward_mode
        self.confidence_threshold = confidence_threshold
        self.fallbacks: Counter[str] = Counter()
        self._reward_card_skipped = False

    def _note_reward_decision(
        self, kind_name: str, decision: GridDecision, action_labels: list[str]
    ) -> None:
        if kind_name != "CARD_REWARD":
            return
        if 0 <= decision.action < len(action_labels):
            label = action_labels[decision.action].lower()
            self._reward_card_skipped = "skip" in label
        else:
            self._reward_card_skipped = False

    def _reward_after_card_skip(
        self,
        frame: Any,
        plan: Any,
        action_labels: list[str],
        context: Any,
    ) -> GridDecision:
        """Leave the reward screen without re-opening a skipped card reward.

        The base grid ranks "take card reward" above every other reward.  A
        learned policy that legitimately skips the card would otherwise be sent
        back to the same reward screen forever.  Prefer potion/relic/gold, then
        leave; never select another card option while the skip is pending.
        """
        best: tuple[int, int] | None = None
        for index, label in enumerate(action_labels):
            low = label.lower()
            if "card" in low:
                continue
            if "potion" in low:
                priority = 5
            elif "relic" in low:
                priority = 4
            elif "gold" in low:
                priority = 3
            elif "proceed" in low or "skip" in low:
                priority = 1
            else:
                priority = 2
            if best is None or priority > best[0]:
                best = (priority, index)
        if best is None:
            return self.grid.select(frame, "REWARD", plan, action_labels, context)
        return GridDecision(
            action=best[1],
            score=float(best[0]),
            margin=0.0,
            confidence=1.0,
            cell="reward:after_card_skip",
            reason="card reward already skipped; collect non-card reward or leave",
        )

    def _card_reward_take_best(
        self,
        frame: Any,
        plan: Any,
        action_labels: list[str],
        context: Any,
        skip_index: int,
    ) -> GridDecision | None:
        """Keep the model's skip gate, but use the grid to rank card choices."""
        allowed = {
            index for index in range(len(action_labels)) if index != skip_index
        }
        if not allowed:
            return None
        decision = self.grid.select(
            frame,
            "CARD_REWARD",
            plan,
            action_labels,
            context,
            allowed_indices=allowed,
        )
        return GridDecision(
            action=decision.action,
            score=decision.score,
            margin=decision.margin,
            confidence=decision.confidence,
            cell=decision.cell,
            reason=f"{decision.reason} (card choice; skip gate by model)",
            high_impact=decision.high_impact,
            high_impact_reason=decision.high_impact_reason,
            infeasible=decision.infeasible,
            alternatives=decision.alternatives,
        )

    def _grid_fallback(
        self,
        kind_name: str,
        frame: Any,
        plan: Any,
        action_labels: list[str],
        context: Any,
    ) -> GridDecision:
        self.fallbacks[kind_name] += 1
        decision = self.grid.select(frame, kind_name, plan, action_labels, context)
        self._note_reward_decision(kind_name, decision, action_labels)
        return decision

    def _supports(self, kind_name: str, model: CandidateModel) -> bool:
        if kind_name == "COMBAT":
            if model.feature_version not in {
                "combat-feature-v1",
                "combat-feature-v2",
                _combat_feature_version(),
                _combat_feature_version_v2(),
            }:
                return False
        elif model.feature_version != GENERIC_FEATURE_VERSION:
            return False
        if model.entity_dim not in {0, 64}:
            return False
        if model.entity_dim:
            # The entity hasher is versioned; a model can only use the version
            # it was trained with.
            if model.payload.get("entity_features") not in {
                None,
                ENTITY_FEATURE_VERSION,
            }:
                return False
        return True

    def select(
        self,
        frame: Any,
        kind_name: str,
        plan: Any,
        action_labels: list[str],
        context: Any = None,
    ) -> GridDecision:
        if kind_name not in {"REWARD", "CARD_REWARD"}:
            self._reward_card_skipped = False
        if kind_name == "REWARD" and self._reward_card_skipped:
            return self._reward_after_card_skip(
                frame, plan, action_labels, context
            )
        model = self.models.get(kind_name)
        if model is None or not self._supports(kind_name, model):
            return self._grid_fallback(
                kind_name, frame, plan, action_labels, context
            )
        contexts = self.grid.action_contexts(frame, action_labels)
        state = self.grid._state(frame, plan)
        if kind_name == "COMBAT":
            uses_v2 = model.feature_version in {
                "combat-feature-v2",
                _combat_feature_version_v2(),
            } or model.feature_dim == len(combat_feature_names_v2())
            builder = (
                self.grid.combat_features_v2
                if uses_v2
                else self.grid.combat_features
            )
            base = np.asarray(
                [
                    builder(frame, state, item)
                    for item in contexts
                ],
                dtype=np.float64,
            )
        else:
            base = np.asarray(
                [
                    generic_action_features(self.grid, frame, state, item)
                    for item in contexts
                ],
                dtype=np.float64,
            )
        if base.shape[1] != model.feature_dim:
            return self._grid_fallback(
                kind_name, frame, plan, action_labels, context
            )
        if model.action_context == "centered":
            mean = base.mean(axis=0, keepdims=True)
            base = np.concatenate([base, base - mean], axis=1)
        parts = [base]
        if model.state_dim:
            state_vector = np.asarray(combat_state_features(state), dtype=np.float64)
            if state_vector.shape != (model.state_dim,):
                return self._grid_fallback(
                    kind_name, frame, plan, action_labels, context
                )
            parts.append(np.repeat(state_vector[None, :], len(contexts), axis=0))
        if model.entity_dim:
            entity_vector = np.asarray(
                entity_features(frame, self.grid.renderer), dtype=np.float64
            )
            if entity_vector.shape != (model.entity_dim,):
                return self._grid_fallback(
                    kind_name, frame, plan, action_labels, context
                )
            parts.append(np.repeat(entity_vector[None, :], len(contexts), axis=0))
        matrix = np.concatenate(parts, axis=1)
        try:
            scores = model.score(matrix)
        except ValueError:
            return self._grid_fallback(
                kind_name, frame, plan, action_labels, context
            )
        if kind_name == "CARD_REWARD" and model.skip_bias:
            scores = scores.copy()
            for index, label in enumerate(action_labels):
                if "skip" in label.lower():
                    scores[index] += model.skip_bias
        best = int(np.argmax(scores))
        ordered = np.argsort(scores)[::-1]
        top_score = float(scores[best])
        second_score = (
            float(scores[int(ordered[1])]) if len(ordered) > 1 else top_score - 4.0
        )
        margin = max(0.0, top_score - second_score)
        shifted = np.exp(scores - float(np.max(scores)))
        confidence = float(shifted[best] / max(1.0e-12, float(shifted.sum())))
        alternatives = tuple(
            (
                int(index),
                float(scores[int(index)]),
                "distilled low-level candidate model",
            )
            for index in ordered
        )
        decision = GridDecision(
            action=best,
            score=top_score,
            margin=margin,
            confidence=confidence,
            cell=kind_name,
            reason="distilled low-level candidate model",
            alternatives=alternatives,
        )
        if kind_name == "CARD_REWARD" and self.card_reward_mode == "skip_gate":
            skip_index = next(
                (
                    index
                    for index, label in enumerate(action_labels)
                    if "skip" in label.lower()
                ),
                -1,
            )
            if skip_index >= 0 and best != skip_index:
                gated = self._card_reward_take_best(
                    frame, plan, action_labels, context, skip_index
                )
                if gated is not None:
                    self._note_reward_decision(kind_name, gated, action_labels)
                    return gated
        if (
            self.confidence_threshold is not None
            and decision.confidence < self.confidence_threshold
        ):
            gated = self._grid_fallback(
                kind_name, frame, plan, action_labels, context
            )
            self._note_reward_decision(kind_name, gated, action_labels)
            return gated
        self._note_reward_decision(kind_name, decision, action_labels)
        return decision
