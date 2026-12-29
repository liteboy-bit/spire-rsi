from __future__ import annotations

import json

from spire_rsi.llm.run_state import (
    RUN_STATE_BUCKETS,
    RUN_STATE_FEATURE_VERSION,
    RUN_STATE_NUMERIC_FEATURES,
    RunEntity,
    RunState,
    RunStateValueModel,
    encode_run_state,
    run_state_dim,
    run_state_feature_names,
)


class _Renderer:
    def name(self, kind: str, idx: int) -> str:
        return f"{kind}-{idx}"

    def _card_meta(self, card_id: int, upgrade: int) -> dict:
        return {"type": "Attack" if card_id % 2 else "Skill", "energy_cost": 1}


def _state() -> RunState:
    return RunState(
        hp=40,
        max_hp=80,
        gold=150,
        act_index=1,
        act_floor=4,
        total_floor=21,
        ascension=10,
        deck_count=6,
        cards=(
            RunEntity("card", 2, "Strike", 4, 0),
            RunEntity("card", 3, "Defend", 1, 1),
            RunEntity("card", 4, "Bash", 1, 0),
        ),
        relics=(RunEntity("relic", 1, "Burning Blood"),),
        potions=(RunEntity("potion", 2, "Fire Potion"),),
    )


def test_run_state_dim_and_names() -> None:
    assert run_state_dim() == len(RUN_STATE_NUMERIC_FEATURES) + sum(
        RUN_STATE_BUCKETS.values()
    )
    assert len(run_state_feature_names()) == run_state_dim()
    assert RUN_STATE_FEATURE_VERSION == "run-state-hash-v1"


def test_encode_run_state_normalizes_and_tracks_tokens() -> None:
    vector, tokens = encode_run_state(_state(), _Renderer())
    assert vector.shape == (run_state_dim(),)
    assert vector[0] == 0.5
    assert vector[6] == 0.2
    assert vector[7] == 0.1
    assert vector[8] > 0
    assert any("card:2:u0" in token for token in tokens)
    assert any("card:3:upgraded" in token for token in tokens)
    assert any("relic:1" in token for token in tokens)
    assert any("potion:2" in token for token in tokens)
    assert any("@hash_" in token for token in tokens)


def test_run_state_value_model_predict_and_explain(tmp_path) -> None:
    vector, tokens = encode_run_state(_state(), _Renderer())
    weights = [0.0] * run_state_dim()
    weights[0] = 2.0
    payload = {
        "version": "run-state-value-v1",
        "feature_version": RUN_STATE_FEATURE_VERSION,
        "feature_dim": run_state_dim(),
        "feature_names": run_state_feature_names(),
        "target": "pwin",
        "weights": weights,
        "intercept": 0.25,
    }
    path = tmp_path / "value.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    model = RunStateValueModel.load(str(path))
    assert model.predict(vector) == 1.25
    explanation = model.explain(vector, tokens, top_k=1)
    assert explanation[0]["feature"] == "hp_fraction"
    assert explanation[0]["contribution"] == 1.0
