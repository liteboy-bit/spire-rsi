from __future__ import annotations

import json
import math

import pytest

from spire_rsi.llm.concept_value import ConceptValueModel


def test_concept_value_predicts_sigmoid() -> None:
    model = ConceptValueModel(
        feature_names=("a", "b"),
        weights=(1.0, 0.0),
        intercept=0.0,
        mean=(0.0, 0.0),
        std=(1.0, 1.0),
    )
    assert model.predict_concepts({"a": 0.0, "b": 100.0}) == pytest.approx(0.5)
    assert model.predict_concepts({"a": 1.0, "b": 0.0}) == pytest.approx(
        1.0 / (1.0 + math.exp(-1.0))
    )


def test_concept_value_loads_offline_payload(tmp_path) -> None:
    payload = {
        "model": "concepts",
        "feature_names": ["a"],
        "weights": [1.0],
        "intercept": -1.0,
        "mean": [0.0],
        "std": [1.0],
    }
    path = tmp_path / "concept.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    model = ConceptValueModel.load(path)
    assert model.feature_names == ("a",)
    assert model.predict_concepts({"a": 0.0}) == pytest.approx(
        1.0 / (1.0 + math.exp(1.0))
    )
