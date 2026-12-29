"""Deterministic replay-based shallow value search for combat decisions.

The host protocol has no portable mid-run snapshot on Windows.  Instead of
forking the host process, this module replays the public action prefix from a
fresh deterministic reset, applies one candidate action (plus an optional short
grid rollout), and scores the resulting public state with the learned
state-value head.  This is deliberately shallow and only runs at selected
combat decisions.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .policy_grid import PolicyGrid, combat_state_features


@dataclass(frozen=True)
class StateValueModel:
    """MLP state-value head (pwin) loaded from a JSON artifact."""

    width: int
    hidden1: int
    hidden2: int
    normalization_mean: np.ndarray
    normalization_std: np.ndarray
    weights: tuple[np.ndarray, ...]
    biases: tuple[np.ndarray, ...]
    version: str = "state-value-v1"
    source: str = ""

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> "StateValueModel":
        source = str(Path(path))
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if payload.get("version") != "state-value-v1":
            raise ValueError(f"unsupported state value model version: {payload.get('version')}")
        if payload.get("kind") != "COMBAT_VALUE":
            raise ValueError("state value model kind must be COMBAT_VALUE")
        normalization = payload["normalization"]
        mean = np.asarray(normalization["mean"], dtype=np.float64)
        std = np.asarray(normalization["std"], dtype=np.float64)
        width = int(payload["width"])
        if mean.shape != (width,) or std.shape != (width,):
            raise ValueError("state value model normalization shape mismatch")
        weights = tuple(np.asarray(layer, dtype=np.float64) for layer in payload["weights"])
        biases = tuple(np.asarray(layer, dtype=np.float64) for layer in payload["biases"])
        if len(weights) != len(biases):
            raise ValueError("state value model layer mismatch")
        if not weights or weights[0].shape[1] != width:
            raise ValueError("state value model input width mismatch")
        return cls(
            width=width,
            hidden1=int(payload.get("hidden1", weights[0].shape[0])),
            hidden2=int(payload.get("hidden2", weights[-1].shape[1])),
            normalization_mean=mean,
            normalization_std=std,
            weights=weights,
            biases=biases,
            version=str(payload.get("version", "state-value-v1")),
            source=source,
        )

    def predict_state(self, state: dict[str, Any]) -> float:
        vector = np.asarray(combat_state_features(state), dtype=np.float64)
        if vector.shape != (self.width,):
            raise ValueError(
                f"state value model width {self.width}, got {vector.shape[0]}"
            )
        value = (vector - self.normalization_mean) / np.where(
            self.normalization_std < 1.0e-6, 1.0, self.normalization_std
        )
        for index, (weights, bias) in enumerate(zip(self.weights, self.biases)):
            value = weights @ value + bias
            if index + 1 < len(self.weights):
                value = np.maximum(value, 0.0)
        # The trainer applies a final sigmoid to produce p(win).
        return float(1.0 / (1.0 + np.exp(-float(value[0]))))


@dataclass
class _CandidateScore:
    action: int
    value: float
    detail: str
    rollout_steps: int = 0
    terminal: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "value": round(self.value, 6),
            "detail": self.detail,
            "rollout_steps": self.rollout_steps,
            "terminal": self.terminal,
        }


@dataclass
class ReplaySearchResult:
    action: int
    value: float
    candidates: list[_CandidateScore] = field(default_factory=list)
    grid_action: int = -1
    margin: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "value": round(self.value, 6),
            "grid_action": self.grid_action,
            "margin": round(self.margin, 4),
            "candidates": [candidate.as_dict() for candidate in self.candidates],
        }


class ReplayValueSearch:
    """Shallow replay search guided by a learned state-value head."""

    def __init__(
        self,
        renderer: Any,
        value_model: StateValueModel,
        *,
        host_config: Any | None = None,
        host: Any | None = None,
        grid: PolicyGrid | None = None,
        seed: int = 0,
        character_id: int = 0,
        ascension: int = 0,
        reset_flags: int = 0,
        top_k: int = 2,
        max_decisions: int = 8,
        margin_threshold: float = 2.0,
        min_value_gain: float = 0.02,
        rollout_steps: int = 2,
    ) -> None:
        self.renderer = renderer
        self.value_model = value_model
        self.host_config = host_config
        self._host = host
        self._owns_host = False
        self.grid = grid or PolicyGrid(renderer)
        self.seed = int(seed)
        self.character_id = int(character_id)
        self.ascension = int(ascension)
        self.reset_flags = int(reset_flags)
        self.top_k = max(1, int(top_k))
        self.max_decisions = max(0, int(max_decisions))
        self.margin_threshold = float(margin_threshold)
        self.min_value_gain = max(0.0, float(min_value_gain))
        self.rollout_steps = max(0, int(rollout_steps))
        self.used_decisions = 0
        self.replay_mismatches = 0
        self.errors = 0
        self.seconds = 0.0
        self.traces: list[dict[str, Any]] = []

    @property
    def host(self) -> Any:
        if self._host is None:
            if self.host_config is None:
                raise RuntimeError("value search needs a host or host_config")
            from spire.host import HostProcess  # type: ignore

            self._host = HostProcess(self.host_config)
            self._host.__enter__()
            self._owns_host = True
        return self._host

    def should_search(self, kind_name: str, decision: Any) -> bool:
        if kind_name != "COMBAT":
            return False
        if self.used_decisions >= self.max_decisions:
            return False
        if len(decision.alternatives) < 2:
            return False
        return float(decision.margin) <= self.margin_threshold

    def choose(
        self,
        prefix_actions: list[int] | tuple[int, ...],
        decision: Any,
        plan: Any,
        *,
        expected_step_id: int | None = None,
    ) -> ReplaySearchResult | None:
        if not self.should_search("COMBAT", decision):
            return None
        started = time.perf_counter()
        self.used_decisions += 1
        candidates: list[int] = []
        for action, _score, _reason in decision.alternatives[: self.top_k]:
            if int(action) not in candidates:
                candidates.append(int(action))
        if int(decision.action) not in candidates:
            candidates.insert(0, int(decision.action))
        scores: list[_CandidateScore] = []
        try:
            for action in candidates:
                scores.append(
                    self._score_candidate(prefix_actions, action, plan, expected_step_id)
                )
        except Exception as exc:  # noqa: BLE001 - search is optional and must not kill a run
            self.errors += 1
            self.seconds += time.perf_counter() - started
            self.traces.append(
                {
                    "grid_action": int(decision.action),
                    "margin": round(float(decision.margin), 4),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            return None
        self.seconds += time.perf_counter() - started
        if not scores:
            return None
        # Higher value wins; ties prefer the grid action to avoid gratuitous churn.
        best = max(
            scores,
            key=lambda item: (item.value, item.action == int(decision.action)),
        )
        grid_score = next(
            (
                item
                for item in scores
                if item.action == int(decision.action)
            ),
            None,
        )
        if (
            grid_score is not None
            and best.action != grid_score.action
            and best.value - grid_score.value < self.min_value_gain
        ):
            best = grid_score
        result = ReplaySearchResult(
            action=int(best.action),
            value=float(best.value),
            candidates=scores,
            grid_action=int(decision.action),
            margin=float(decision.margin),
        )
        self.traces.append(
            {
                **result.as_dict(),
                "seconds": round(time.perf_counter() - started, 4),
            }
        )
        return result

    def report(self) -> dict[str, Any]:
        return {
            "enabled": True,
            "decisions": self.used_decisions,
            "top_k": self.top_k,
            "max_decisions": self.max_decisions,
            "margin_threshold": self.margin_threshold,
            "min_value_gain": self.min_value_gain,
            "rollout_steps": self.rollout_steps,
            "replay_mismatches": self.replay_mismatches,
            "errors": self.errors,
            "seconds": round(self.seconds, 3),
            "value_model": {
                "version": self.value_model.version,
                "width": self.value_model.width,
                "source": self.value_model.source,
            },
            "traces": self.traces,
        }

    def close(self) -> None:
        if self._host is not None and self._owns_host:
            try:
                self._host.__exit__(None, None, None)
            except Exception:  # noqa: BLE001 - cleanup is best effort
                pass
        self._host = None
        self._owns_host = False

    # ------------------------------------------------------------------ internals
    def _score_candidate(
        self,
        prefix_actions: list[int] | tuple[int, ...],
        action: int,
        plan: Any,
        expected_step_id: int | None,
    ) -> _CandidateScore:
        host = self.host
        frame = host.reset(
            self.seed,
            [self.character_id],
            ascension=self.ascension,
            flags=self.reset_flags,
        )
        for previous in prefix_actions:
            frame = host.step(int(previous))
        if expected_step_id is not None and int(frame.step_id) != int(expected_step_id):
            self.replay_mismatches += 1
            raise RuntimeError(
                f"replay diverged: expected step {expected_step_id}, got {frame.step_id}"
            )
        frame = host.step(int(action))
        rollout = 0
        S = self.renderer.S
        while rollout < self.rollout_steps and not frame.is_terminal:
            kind_name = self._kind_name(frame)
            if kind_name != "COMBAT":
                break
            _observation, labels = self.renderer.render(frame)
            next_decision = self.grid.select(frame, kind_name, plan, labels)
            frame = host.step(int(next_decision.action))
            rollout += 1
        value, detail = self._frame_value(frame, plan)
        return _CandidateScore(
            action=int(action),
            value=value,
            detail=detail,
            rollout_steps=rollout,
            terminal=bool(frame.is_terminal),
        )

    def _frame_value(self, frame: Any, plan: Any) -> tuple[float, str]:
        if frame.is_terminal:
            return (1.0 if int(frame.result) == 1 else 0.0), "terminal"
        kind_name = self._kind_name(frame)
        state = self.grid._state(frame, plan)
        if kind_name == "COMBAT":
            return float(self.value_model.predict_state(state)), "combat_value"
        # The value head was trained on combat states only.  Leaving combat is
        # treated as a conservative survival bonus rather than an out-of-domain
        # value prediction.
        return float(0.85 + 0.15 * float(state.get("hp_fraction", 0.0))), "post_combat"

    def _kind_name(self, frame: Any) -> str:
        S = self.renderer.S
        kind = int(frame.gvals[S.G.KIND])
        return {1: "MAP", 2: "COMBAT", 3: "CARD_SELECT", 4: "REWARD", 5: "CARD_REWARD", 6: "EVENT", 7: "SHOP", 8: "REST", 9: "TREASURE", 10: "CONFIRM", 11: "BUNDLE", 12: "CRYSTAL"}.get(kind, str(kind))
