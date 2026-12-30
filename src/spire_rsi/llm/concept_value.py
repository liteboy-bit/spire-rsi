"""Runtime adapter for the offline concept value model.

The offline model predicts P(win) from a small explicit concept vocabulary.
This adapter exposes that prediction to the H strategic layer so the LLM sees
a compact, calibrated value signal and can be triggered when the run value
falls below a configured threshold.  It does not select atomic actions.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .run_concepts import extract_concepts
from .run_state import extract_run_state


@dataclass(frozen=True)
class ConceptValueModel:
    feature_names: tuple[str, ...]
    weights: tuple[float, ...]
    intercept: float
    mean: tuple[float, ...]
    std: tuple[float, ...]
    path: str = ""

    @classmethod
    def load(cls, path: str | Path) -> ConceptValueModel:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if payload.get("model") not in {"concepts", "concept_explicit"}:
            raise ValueError(
                f"unsupported concept model type: {payload.get('model')!r}"
            )
        names = tuple(str(name) for name in payload["feature_names"])
        weights = tuple(float(value) for value in payload["weights"])
        mean = tuple(float(value) for value in payload.get("mean", [0.0] * len(names)))
        std = tuple(float(value) for value in payload.get("std", [1.0] * len(names)))
        if not (len(names) == len(weights) == len(mean) == len(std)):
            raise ValueError("concept model feature/weight dimensions disagree")
        return cls(
            feature_names=names,
            weights=weights,
            intercept=float(payload.get("intercept", 0.0)),
            mean=mean,
            std=std,
            path=str(path),
        )

    def predict_concepts(self, concepts: dict[str, float]) -> float:
        values = []
        for name, _weight, mean, std in zip(
            self.feature_names, self.weights, self.mean, self.std, strict=True
        ):
            value = float(concepts.get(name, 0.0))
            values.append((value - mean) / (std if abs(std) > 1e-12 else 1.0))
        logit = float(np.dot(np.asarray(values), np.asarray(self.weights))) + self.intercept
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))

    def predict_frame(
        self, frame: Any, renderer: Any
    ) -> tuple[float, dict[str, float]]:
        state = extract_run_state(frame, renderer)
        concepts = extract_concepts(state, renderer)
        return self.predict_concepts(concepts), concepts

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "feature_names": list(self.feature_names),
            "weights": list(self.weights),
            "intercept": self.intercept,
            "mean": list(self.mean),
            "std": list(self.std),
        }
