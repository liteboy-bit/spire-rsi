from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "spirenet" / "py"
if str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

from spire import schema as S  # noqa: E402

from spire_rsi.llm.decision_features import (  # noqa: E402
    GENERIC_ACTION_FEATURE_COUNT,
    GENERIC_FEATURE_VERSION,
    generic_action_feature_names,
    generic_action_features,
)
from spire_rsi.llm.distilled_policy import (  # noqa: E402
    CandidateModel,
    DistilledLowLevelPolicy,
)
from spire_rsi.llm.policy_grid import PolicyGrid  # noqa: E402
from spire_rsi.llm.run_plan import default_run_plan  # noqa: E402


class _Renderer:
    S = S

    def name(self, category: str, idx: int) -> str:
        return "Monster"

    def _card_meta(self, card_id: int, upgrade: int) -> dict | None:
        if int(card_id) == 7:
            return {
                "type": "attack",
                "rarity": "rare",
                "vars": {"Damage": {"base": 12}},
                "text": "Deal 12 damage.",
            }
        return None


class _Frame:
    def __init__(
        self,
        tables: list[np.ndarray],
        *,
        act_index: int = 0,
        room_type: int = 0,
        combat_round: int = 0,
    ) -> None:
        self.tables = tables
        self.gvals = [0] * 64
        self.gvals[int(S.G.ACT_INDEX)] = act_index
        self.gvals[int(S.G.ROOM_TYPE)] = room_type
        self.gvals[int(S.G.COMBAT_ROUND)] = combat_round


def _tables() -> list[np.ndarray]:
    tables = [np.zeros((0, 8), dtype=np.int32) for _ in range(16)]
    tables[int(S.Table.SEATS)] = np.zeros((1, 32), dtype=np.int32)
    tables[int(S.Table.CARDS)] = np.zeros((0, 10), dtype=np.int32)
    tables[int(S.Table.CREATURES)] = np.zeros((0, 16), dtype=np.int32)
    tables[int(S.Table.INTENTS)] = np.zeros((0, 8), dtype=np.int32)
    tables[int(S.Table.POWERS)] = np.zeros((0, 8), dtype=np.int32)
    tables[int(S.Table.ACTIONS)] = np.zeros((0, 7), dtype=np.int32)
    return tables


def _reward_screen_frame(labels: list[str]) -> _Frame:
    tables = _tables()
    actions = np.zeros((len(labels), 7), dtype=np.int32)
    for index, label in enumerate(labels):
        actions[index, int(S.ActionCol.VERB)] = (
            13 if label.startswith("PROCEED") else 11
        )
    tables[int(S.Table.ACTIONS)] = actions
    return _Frame(tables)


def _map_frame() -> _Frame:
    tables = _tables()
    seat = tables[int(S.Table.SEATS)]
    seat[0, int(S.SeatCol.HP)] = 70
    seat[0, int(S.SeatCol.MAX_HP)] = 80
    seat[0, int(S.SeatCol.ENERGY)] = 3
    seat[0, int(S.SeatCol.GOLD)] = 60
    seat[0, int(S.SeatCol.DECK_COUNT)] = 12
    actions = np.zeros((2, 7), dtype=np.int32)
    actions[0, int(S.ActionCol.VERB)] = 6  # TRAVEL
    actions[1, int(S.ActionCol.VERB)] = 6
    tables[int(S.Table.ACTIONS)] = actions
    return _Frame(tables)


def _reward_frame() -> _Frame:
    tables = _tables()
    seat = tables[int(S.Table.SEATS)]
    seat[0, int(S.SeatCol.HP)] = 70
    seat[0, int(S.SeatCol.MAX_HP)] = 80
    seat[0, int(S.SeatCol.ENERGY)] = 3
    seat[0, int(S.SeatCol.GOLD)] = 60
    cards = np.zeros((1, 10), dtype=np.int32)
    cards[0, int(S.CardCol.CARD_ID)] = 7
    cards[0, int(S.CardCol.ENERGY_COST)] = 1
    tables[int(S.Table.CARDS)] = cards
    actions = np.zeros((2, 7), dtype=np.int32)
    actions[0, int(S.ActionCol.VERB)] = 12  # PICK_OFFER_CARD
    actions[0, int(S.ActionCol.SRC_ROW)] = 0
    actions[1, int(S.ActionCol.VERB)] = 10  # SKIP
    tables[int(S.Table.ACTIONS)] = actions
    return _Frame(tables)


def test_generic_feature_width_and_determinism() -> None:
    assert len(generic_action_feature_names()) == GENERIC_ACTION_FEATURE_COUNT
    grid = PolicyGrid(_Renderer())
    plan = default_run_plan()
    frame = _map_frame()
    state = grid._state(frame, plan)
    contexts = grid.action_contexts(
        frame,
        [
            "TRAVEL to row 1 column 2 (Monster)",
            "TRAVEL to row 2 column 1 (Elite)",
        ],
    )
    first = generic_action_features(grid, frame, state, contexts[0])
    second = generic_action_features(grid, frame, state, contexts[0])
    elite = generic_action_features(grid, frame, state, contexts[1])
    assert first == second
    assert len(first) == GENERIC_ACTION_FEATURE_COUNT
    names = generic_action_feature_names()
    first_by_name = dict(zip(names, first, strict=True))
    elite_by_name = dict(zip(names, elite, strict=True))
    assert first_by_name["category_monster"] == 1.0
    assert first_by_name["category_elite"] == 0.0
    assert elite_by_name["category_elite"] == 1.0


def test_generic_card_features_use_metadata_and_card_bucket() -> None:
    grid = PolicyGrid(_Renderer())
    plan = default_run_plan()
    frame = _reward_frame()
    state = grid._state(frame, plan)
    contexts = grid.action_contexts(
        frame,
        ["PICK_OFFER_CARD Deal 12 damage", "SKIP"],
    )
    vector = generic_action_features(grid, frame, state, contexts[0])
    by_name = dict(zip(generic_action_feature_names(), vector, strict=True))
    assert by_name["category_card"] == 1.0
    assert by_name["category_attack"] == 1.0
    assert by_name["is_card"] == 1.0
    assert by_name["cost"] > 0.0
    assert by_name["card_bucket_7"] == 1.0
    skip = generic_action_features(grid, frame, state, contexts[1])
    skip_by_name = dict(
        zip(generic_action_feature_names(), skip, strict=True)
    )
    assert skip_by_name["category_skip"] == 1.0
    assert skip_by_name["is_card"] == 0.0


def test_distilled_policy_uses_model_and_falls_back() -> None:
    names = generic_action_feature_names()
    weights = np.zeros((1, GENERIC_ACTION_FEATURE_COUNT), dtype=np.float64)
    weights[0, names.index("category_elite")] = 1.0
    model = CandidateModel(
        {
            "kind": "MAP",
            "feature_version": GENERIC_FEATURE_VERSION,
            "feature_dim": GENERIC_ACTION_FEATURE_COUNT,
            "state_dim": 0,
            "entity_dim": 0,
            "input_dim": GENERIC_ACTION_FEATURE_COUNT,
            "weights": [weights.tolist()],
            "biases": [[0.0]],
        }
    )
    grid = PolicyGrid(_Renderer())
    policy = DistilledLowLevelPolicy(grid, {"MAP": model})
    frame = _map_frame()
    plan = default_run_plan()
    labels = [
        "TRAVEL to row 1 column 2 (Monster)",
        "TRAVEL to row 2 column 1 (Elite)",
    ]
    decision = policy.select(frame, "MAP", plan, labels)
    assert decision.action == 1
    assert decision.reason == "distilled low-level candidate model"
    assert not policy.fallbacks

    broken = CandidateModel(
        {
            "kind": "MAP",
            "feature_version": "wrong-version",
            "feature_dim": GENERIC_ACTION_FEATURE_COUNT,
            "state_dim": 0,
            "entity_dim": 0,
            "input_dim": GENERIC_ACTION_FEATURE_COUNT,
            "weights": [weights.tolist()],
            "biases": [[0.0]],
        }
    )
    fallback_policy = DistilledLowLevelPolicy(grid, {"MAP": broken})
    fallback_decision = fallback_policy.select(frame, "MAP", plan, labels)
    grid_decision = grid.select(frame, "MAP", plan, labels)
    assert fallback_decision.action == grid_decision.action
    assert fallback_policy.fallbacks["MAP"] == 1


def test_candidate_model_normalizes_full_input_when_configured() -> None:
    model = CandidateModel(
        {
            "kind": "MAP",
            "feature_version": GENERIC_FEATURE_VERSION,
            "feature_dim": 2,
            "state_dim": 1,
            "entity_dim": 0,
            "input_dim": 3,
            "normalization": {
                "mean": [0.0, 0.0, 1.0],
                "std": [1.0, 1.0, 1.0],
            },
            "weights": [[[0.0, 0.0, 1.0]], [[1.0]]],
            "biases": [[0.0], [0.0]],
        }
    )
    assert model.normalize_full is True
    scores = model.score(np.asarray([[0.0, 0.0, 5.0]], dtype=np.float64))
    assert scores.tolist() == [4.0]


def test_candidate_model_centered_action_context_uses_augmented_width() -> None:
    feature_dim = GENERIC_ACTION_FEATURE_COUNT
    input_dim = 2 * feature_dim + 40 + 64
    model = CandidateModel(
        {
            "kind": "MAP",
            "feature_version": GENERIC_FEATURE_VERSION,
            "feature_dim": feature_dim,
            "state_dim": 40,
            "entity_dim": 64,
            "input_dim": input_dim,
            "action_context": "centered",
            "weights": [
                np.zeros((1, input_dim), dtype=np.float64).tolist()
            ],
            "biases": [[0.0]],
        }
    )
    policy = DistilledLowLevelPolicy(PolicyGrid(_Renderer()), {"MAP": model})
    decision = policy.select(
        _map_frame(),
        "MAP",
        default_run_plan(),
        [
            "TRAVEL to row 1 column 2 (Monster)",
            "TRAVEL to row 2 column 1 (Elite)",
        ],
    )
    assert decision.action == 0
    assert not policy.fallbacks


def test_candidate_model_confidence_gate_falls_back_to_grid() -> None:
    model = CandidateModel(
        {
            "kind": "MAP",
            "feature_version": GENERIC_FEATURE_VERSION,
            "feature_dim": GENERIC_ACTION_FEATURE_COUNT,
            "state_dim": 0,
            "entity_dim": 0,
            "input_dim": GENERIC_ACTION_FEATURE_COUNT,
            "weights": [
                np.zeros((1, GENERIC_ACTION_FEATURE_COUNT), dtype=np.float64).tolist()
            ],
            "biases": [[0.0]],
        }
    )
    policy = DistilledLowLevelPolicy(
        PolicyGrid(_Renderer()), {"MAP": model}, confidence_threshold=0.6
    )
    decision = policy.select(
        _map_frame(),
        "MAP",
        default_run_plan(),
        [
            "TRAVEL to row 1 column 2 (Monster)",
            "TRAVEL to row 2 column 1 (Elite)",
        ],
    )
    assert decision.action in {0, 1}
    assert policy.fallbacks["MAP"] == 1


def test_candidate_model_ensemble_averages_logits() -> None:
    def payload(bias: float) -> dict:
        return {
            "kind": "MAP",
            "feature_version": GENERIC_FEATURE_VERSION,
            "feature_dim": GENERIC_ACTION_FEATURE_COUNT,
            "state_dim": 0,
            "entity_dim": 0,
            "input_dim": GENERIC_ACTION_FEATURE_COUNT,
            "weights": [
                np.zeros((1, GENERIC_ACTION_FEATURE_COUNT), dtype=np.float64).tolist()
            ],
            "biases": [[bias]],
        }

    model = CandidateModel({"ensemble": [payload(0.0), payload(2.0)]})
    scores = model.score(
        np.zeros((2, GENERIC_ACTION_FEATURE_COUNT), dtype=np.float64)
    )
    assert np.allclose(scores, 1.0)


def test_card_reward_skip_bias_prefers_skip() -> None:
    model = CandidateModel(
        {
            "kind": "CARD_REWARD",
            "feature_version": GENERIC_FEATURE_VERSION,
            "feature_dim": GENERIC_ACTION_FEATURE_COUNT,
            "state_dim": 0,
            "entity_dim": 0,
            "input_dim": GENERIC_ACTION_FEATURE_COUNT,
            "skip_bias": 0.2,
            "weights": [
                np.zeros((1, GENERIC_ACTION_FEATURE_COUNT), dtype=np.float64).tolist()
            ],
            "biases": [[0.0]],
        }
    )
    policy = DistilledLowLevelPolicy(PolicyGrid(_Renderer()), {"CARD_REWARD": model})
    decision = policy.select(
        _reward_frame(),
        "CARD_REWARD",
        default_run_plan(),
        ["PICK_OFFER_CARD Deal 12 damage", "CHOOSE_OPTION Skip"],
    )
    assert decision.action == 1
    assert model.skip_bias == 0.2


def test_card_reward_skip_gate_keeps_grid_card_choice() -> None:
    model = CandidateModel(
        {
            "kind": "CARD_REWARD",
            "feature_version": GENERIC_FEATURE_VERSION,
            "feature_dim": GENERIC_ACTION_FEATURE_COUNT,
            "state_dim": 0,
            "entity_dim": 0,
            "input_dim": GENERIC_ACTION_FEATURE_COUNT,
            "weights": [
                np.zeros((1, GENERIC_ACTION_FEATURE_COUNT), dtype=np.float64).tolist()
            ],
            "biases": [[0.0]],
        }
    )
    policy = DistilledLowLevelPolicy(
        PolicyGrid(_Renderer()),
        {"CARD_REWARD": model},
        card_reward_mode="skip_gate",
    )
    labels = ["PICK_OFFER_CARD Deal 12 damage", "CHOOSE_OPTION Skip"]
    decision = policy.select(
        _reward_frame(), "CARD_REWARD", default_run_plan(), labels
    )
    assert decision.action == 0
    assert "skip gate by model" in decision.reason


def test_distilled_policy_breaks_card_skip_reward_loop() -> None:
    names = generic_action_feature_names()
    weights = np.zeros((1, GENERIC_ACTION_FEATURE_COUNT), dtype=np.float64)
    weights[0, names.index("category_skip")] = 10.0
    model = CandidateModel(
        {
            "kind": "CARD_REWARD",
            "feature_version": GENERIC_FEATURE_VERSION,
            "feature_dim": GENERIC_ACTION_FEATURE_COUNT,
            "state_dim": 0,
            "entity_dim": 0,
            "input_dim": GENERIC_ACTION_FEATURE_COUNT,
            "weights": [weights.tolist()],
            "biases": [[0.0]],
        }
    )
    grid = PolicyGrid(_Renderer())
    policy = DistilledLowLevelPolicy(grid, {"CARD_REWARD": model})
    plan = default_run_plan()

    skipped = policy.select(
        _reward_frame(),
        "CARD_REWARD",
        plan,
        ["PICK_OFFER_CARD Deal 12 damage", "SKIP"],
    )
    assert skipped.action == 1

    after_skip = policy.select(
        _reward_screen_frame(
            ["CHOOSE_OPTION Card", "CHOOSE_OPTION Potion", "PROCEED"]
        ),
        "REWARD",
        plan,
        ["CHOOSE_OPTION Card", "CHOOSE_OPTION Potion", "PROCEED"],
    )
    assert after_skip.action == 1
    assert after_skip.cell == "reward:after_card_skip"

    leave = policy.select(
        _reward_screen_frame(["CHOOSE_OPTION Card", "PROCEED"]),
        "REWARD",
        plan,
        ["CHOOSE_OPTION Card", "PROCEED"],
    )
    assert leave.action == 1
