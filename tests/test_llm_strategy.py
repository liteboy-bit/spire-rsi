from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "spirenet" / "py"
if str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

from spire import schema as S  # noqa: E402

from spire_rsi.llm import policy_grid as policy_grid_module  # noqa: E402
from spire_rsi.llm.client import LLMResponse, LLMUsage  # noqa: E402
from spire_rsi.llm.policy_grid import (  # noqa: E402
    PolicyGrid,
    combat_state_feature_names,
    combat_state_features,
)
from spire_rsi.llm.run_plan import (  # noqa: E402
    PlanValidationError,
    default_run_plan,
    merge_plan,
)
from spire_rsi.llm.strategy import (  # noqa: E402
    StrategicPolicy,
    StrategyConfig,
    plan_hash,
)
from spire_rsi.llm.value_search import (  # noqa: E402
    ReplayValueSearch,
    StateValueModel,
)


class _Renderer:
    S = S

    def __init__(self, cards: dict[int, dict] | None = None) -> None:
        self.cards = cards or {}

    def name(self, category: str, idx: int) -> str:
        return "Monster"

    def _card_meta(self, card_id: int, upgrade: int) -> dict | None:
        return self.cards.get(int(card_id))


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


class _Client:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: list[dict] = []

    def chat(self, messages, **kwargs):
        self.calls.append({"messages": messages, "kwargs": kwargs})
        return LLMResponse(
            text=self.text,
            reasoning="",
            model="fake-strategy",
            finish_reason="stop",
            usage=LLMUsage(total_tokens=12),
            latency_seconds=0.01,
        )


def _tables() -> list[np.ndarray]:
    tables = [np.zeros((0, 8), dtype=np.int32) for _ in range(16)]
    tables[int(S.Table.SEATS)] = np.zeros((1, 32), dtype=np.int32)
    tables[int(S.Table.CARDS)] = np.zeros((0, 10), dtype=np.int32)
    tables[int(S.Table.CREATURES)] = np.zeros((0, 16), dtype=np.int32)
    tables[int(S.Table.INTENTS)] = np.zeros((0, 8), dtype=np.int32)
    tables[int(S.Table.ACTIONS)] = np.zeros((0, 7), dtype=np.int32)
    return tables


def _map_frame(act_index: int = 0) -> _Frame:
    tables = _tables()
    seat = tables[int(S.Table.SEATS)]
    seat[0, int(S.SeatCol.HP)] = 70
    seat[0, int(S.SeatCol.MAX_HP)] = 80
    seat[0, int(S.SeatCol.ENERGY)] = 3
    seat[0, int(S.SeatCol.GOLD)] = 60
    actions = np.zeros((2, 7), dtype=np.int32)
    actions[0, int(S.ActionCol.VERB)] = 6  # TRAVEL
    actions[1, int(S.ActionCol.VERB)] = 6
    tables[int(S.Table.ACTIONS)] = actions
    return _Frame(tables, act_index=act_index)


def _combat_frame() -> _Frame:
    tables = _tables()
    seat = tables[int(S.Table.SEATS)]
    seat[0, int(S.SeatCol.HP)] = 40
    seat[0, int(S.SeatCol.MAX_HP)] = 80
    seat[0, int(S.SeatCol.ENERGY)] = 3
    seat[0, int(S.SeatCol.BLOCK)] = 0
    cards = np.zeros((1, 10), dtype=np.int32)
    cards[0, int(S.CardCol.CARD_ID)] = 1
    cards[0, int(S.CardCol.ENERGY_COST)] = 1
    tables[int(S.Table.CARDS)] = cards
    creatures = np.zeros((2, 16), dtype=np.int32)
    creatures[0, int(S.CreatureCol.KIND)] = int(S.CreatureKind.PLAYER)
    creatures[0, int(S.CreatureCol.HP)] = 40
    creatures[0, int(S.CreatureCol.MAX_HP)] = 80
    creatures[0, int(S.CreatureCol.ALIVE)] = 1
    creatures[1, int(S.CreatureCol.KIND)] = int(S.CreatureKind.ENEMY)
    creatures[1, int(S.CreatureCol.HP)] = 10
    creatures[1, int(S.CreatureCol.MAX_HP)] = 30
    creatures[1, int(S.CreatureCol.ALIVE)] = 1
    tables[int(S.Table.CREATURES)] = creatures
    intents = np.zeros((1, 8), dtype=np.int32)
    intents[0, int(S.IntentCol.OWNER_ROW)] = 1
    intents[0, int(S.IntentCol.HITS)] = 1
    intents[0, int(S.IntentCol.DMG_SEAT0)] = 15
    tables[int(S.Table.INTENTS)] = intents
    actions = np.zeros((2, 7), dtype=np.int32)
    actions[0, int(S.ActionCol.VERB)] = 3  # PLAY_CARD
    actions[0, int(S.ActionCol.SRC_ROW)] = 0
    actions[0, int(S.ActionCol.TGT_ROW)] = 1
    actions[1, int(S.ActionCol.VERB)] = 1  # END_TURN
    tables[int(S.Table.ACTIONS)] = actions
    return _Frame(tables, room_type=0, combat_round=1)


def _reward_frame() -> _Frame:
    tables = _tables()
    seat = tables[int(S.Table.SEATS)]
    seat[0, int(S.SeatCol.HP)] = 70
    seat[0, int(S.SeatCol.MAX_HP)] = 80
    cards = np.zeros((1, 10), dtype=np.int32)
    cards[0, int(S.CardCol.CARD_ID)] = 2
    cards[0, int(S.CardCol.ENERGY_COST)] = 1
    tables[int(S.Table.CARDS)] = cards
    actions = np.zeros((2, 7), dtype=np.int32)
    actions[0, int(S.ActionCol.VERB)] = 12  # PICK_OFFER_CARD
    actions[0, int(S.ActionCol.SRC_ROW)] = 0
    actions[1, int(S.ActionCol.VERB)] = 10  # SKIP
    tables[int(S.Table.ACTIONS)] = actions
    return _Frame(tables)


def test_run_plan_merge_is_partial_and_revisioned() -> None:
    plan = default_run_plan()
    changed, fields = merge_plan(
        plan,
        {
            "route": {"risk_level": "high", "preferred_nodes": ["Elite"]},
            "resources": {"hp_floor": 0.4},
        },
    )
    assert changed.revision == 1
    assert changed.route.risk_level == "high"
    assert changed.route.preferred_nodes == ("Elite",)
    assert changed.resources.hp_floor == 0.4
    assert set(fields) == {
        "route.risk_level",
        "route.preferred_nodes",
        "resources.hp_floor",
    }

    confirmed, confirmed_fields = merge_plan(
        changed, {"route": {"risk_level": "high"}}
    )
    assert confirmed is changed
    assert confirmed_fields == ()


def test_run_plan_rejects_unknown_fields_and_roles() -> None:
    with pytest.raises(PlanValidationError, match="unknown run_plan fields"):
        default_run_plan().from_mapping({"mystery": {}})
    with pytest.raises(PlanValidationError, match="unsupported roles"):
        merge_plan(default_run_plan(), {"deck": {"role_targets": ["teleport"]}})


def test_policy_grid_prefers_planned_map_node() -> None:
    plan, _ = merge_plan(
        default_run_plan(),
        {"route": {"risk_level": "high", "preferred_nodes": ["Elite"]}},
    )
    decision = PolicyGrid(_Renderer()).select(
        _map_frame(),
        "MAP",
        plan,
        ["TRAVEL Elite", "TRAVEL Monster"],
    )
    assert decision.action == 0
    assert decision.reason == "preferred node Elite"
    assert decision.confidence > 0.5


def test_policy_grid_plays_lethal_attack_before_end_turn() -> None:
    renderer = _Renderer(
        {
            1: {
                "type": "attack",
                "rarity": "common",
                "energy_cost": 1,
                "vars": {"Damage": {"base": 12}},
                "text": "Deal 12 damage.",
            }
        }
    )
    decision = PolicyGrid(renderer).select(
        _combat_frame(),
        "COMBAT",
        default_run_plan(),
        ["PLAY_CARD Strike -> Enemy", "END_TURN"],
    )
    assert decision.action == 0
    assert decision.reason == "lethal attack"


def test_policy_grid_picks_deck_role_from_card_reward() -> None:
    renderer = _Renderer(
        {
            2: {
                "type": "attack",
                "rarity": "uncommon",
                "energy_cost": 1,
                "vars": {"Damage": {"base": 10}},
                "text": "Deal 10 damage.",
            }
        }
    )
    decision = PolicyGrid(renderer).select(
        _reward_frame(),
        "CARD_REWARD",
        default_run_plan(),
        ["PICK_OFFER_CARD Strike", "SKIP"],
    )
    assert decision.action == 0
    assert "attack" in decision.reason


def test_strategy_llm_updates_plan_and_respects_call_cap() -> None:
    client = _Client(
        json.dumps(
            {
                "schema_version": "run-plan-v1",
                "action": "update",
                "reason": "set an aggressive route",
                "update": {
                    "route": {
                        "risk_level": "high",
                        "preferred_nodes": ["Elite"],
                    }
                },
            }
        )
    )
    policy = StrategicPolicy(
        _Renderer(),
        StrategyConfig(
            mode="llm",
            max_calls_per_game=1,
            reserve_for_mandatory=0,
        ),
        client=client,
    )
    decision, call = policy.choose(
        _map_frame(), "MAP", "public map", ["TRAVEL Elite", "TRAVEL Monster"]
    )
    assert call is not None
    assert call.outcome == "changed"
    assert policy.plan.revision == 1
    assert policy.plan.route.preferred_nodes == ("Elite",)
    assert decision.action == 0
    assert len(client.calls) == 1

    second_decision, second_call = policy.choose(
        _map_frame(act_index=1),
        "MAP",
        "public map",
        ["TRAVEL Elite", "TRAVEL Monster"],
    )
    assert second_call is None
    assert second_decision.action == 0
    assert policy.skipped[-1]["reason"] == "max_calls_reached"


def test_grid_mode_never_calls_strategy_llm() -> None:
    class FailingClient:
        def chat(self, *args, **kwargs):
            raise AssertionError("grid mode must not call the LLM")

    policy = StrategicPolicy(
        _Renderer(),
        StrategyConfig(mode="grid"),
        client=FailingClient(),
    )
    decision, call = policy.choose(
        _map_frame(), "MAP", "public map", ["TRAVEL Elite", "TRAVEL Monster"]
    )
    assert call is None
    assert decision.action in {0, 1}
    assert policy.used_calls == 0


def test_policy_grid_applies_combat_model_normalization() -> None:
    grid = PolicyGrid(_Renderer())
    grid.combat_weights = {
        "layers": [
            (np.asarray([[2.0]], dtype=np.float64), np.asarray([1.0], dtype=np.float64))
        ],
        "normalization": {"count": 1, "mean": [10.0], "std": [2.0]},
    }
    assert grid._combat_model_score([14.0]) == pytest.approx(5.0)


def test_policy_grid_can_disable_static_teacher_ratings(monkeypatch) -> None:
    class RatingRenderer(_Renderer):
        def card_removal_rating(self, card_id: int) -> int:
            return 3

    grid = PolicyGrid(RatingRenderer())
    card = [0] * 16
    card[int(S.CardCol.CARD_ID)] = 7

    monkeypatch.setattr(policy_grid_module, "USE_STATIC_RATINGS", False)
    assert grid._removal_rating(card) is None

    monkeypatch.setattr(policy_grid_module, "USE_STATIC_RATINGS", True)
    assert grid._removal_rating(card) == 3


def test_plan_hash_is_stable_for_equivalent_mappings() -> None:
    left = StrategyConfig(
        fixed_plan={"route": {"risk_level": "high"}}
    ).initial_plan()
    right = StrategyConfig(
        fixed_plan={"route": {"risk_level": "high"}}
    ).initial_plan()
    assert plan_hash(left) == plan_hash(right)


def test_combat_state_features_are_finite_and_named() -> None:
    grid = PolicyGrid(_Renderer())
    state = grid._state(_combat_frame(), default_run_plan())
    values = combat_state_features(state)
    names = combat_state_feature_names()
    assert len(values) == len(names) == 40
    assert all(np.isfinite(value) for value in values)
    assert values[names.index("hp_fraction")] == pytest.approx(0.5)
    assert values[names.index("incoming_fraction")] == pytest.approx(15.0 / 40.0)


def test_grid_decision_exposes_ranked_alternatives() -> None:
    grid = PolicyGrid(_Renderer())
    decision = grid.select(
        _combat_frame(),
        "COMBAT",
        default_run_plan(),
        ["PLAY_CARD", "END_TURN"],
    )
    assert len(decision.alternatives) == 2
    assert decision.alternatives[0][0] == decision.action
    assert decision.alternatives[0][1] >= decision.alternatives[1][1]


class _ReplayHost:
    def __init__(self, frame: _Frame) -> None:
        self.frame = frame
        self.step_id = 0

    def reset(self, seed, characters, ascension=0, flags=0):
        self.step_id = 0
        self.frame.step_id = 0
        return self.frame

    def step(self, action: int):
        self.step_id += 1
        self.frame.step_id = self.step_id
        return self.frame


def test_strategy_packet_replaces_transcript_and_keeps_memory_as_candidate() -> None:
    payload = {
        "action": "no_change",
        "reason": "keep the current plan",
        "memory_candidates": [
            {
                "text": "The first elite is safer after a block card.",
                "kind": "strategic_lesson",
                "tags": ["elite"],
                "confidence": 0.4,
            }
        ],
    }
    client = _Client(json.dumps(payload))
    strategy = StrategicPolicy(
        _Renderer(),
        StrategyConfig(max_calls_per_game=4),
        client=client,
    )
    decision, call = strategy.choose(
        _map_frame(), "MAP", "public observation", ["TRAVEL", "TRAVEL"]
    )
    assert decision.action in {0, 1}
    assert call is not None
    assert call.outcome == "confirmed"
    assert strategy.last_packet is not None
    packet = strategy.last_packet.as_dict()
    assert "observation" in packet
    assert packet["recent_calls"] == []
    assert "recent_calls" not in packet["observation"]
    assert packet["execution_report"]["llm_calls"] == 0
    assert strategy.execution_report().llm_calls == 1
    candidates = strategy.memory.candidates()
    assert len(candidates) == 1
    assert candidates[0].text == "The first elite is safer after a block card."
    assert strategy.memory.active_items() == ()
    report = strategy.report()
    assert report["policy_router"]["routes"]
    assert report["memory"]["statuses"] == {"candidate": 1}


def test_replay_value_search_keeps_grid_action_on_tie(tmp_path) -> None:
    width = 40
    payload = {
        "version": "state-value-v1",
        "kind": "COMBAT_VALUE",
        "width": width,
        "hidden1": 1,
        "hidden2": 1,
        "normalization": {"mean": [0.0] * width, "std": [1.0] * width},
        "weights": [[[0.0] * width]],
        "biases": [[0.0]],
    }
    model_path = tmp_path / "value.json"
    model_path.write_text(json.dumps(payload), encoding="utf-8")
    model = StateValueModel.load(model_path)

    frame = _combat_frame()
    frame.gvals[int(S.G.KIND)] = 2  # COMBAT
    frame.step_id = 2
    frame.is_terminal = False
    frame.result = 0
    grid = PolicyGrid(_Renderer())
    plan = default_run_plan()
    decision = grid.select(
        frame, "COMBAT", plan, ["PLAY_CARD", "END_TURN"]
    )
    search = ReplayValueSearch(
        _Renderer(),
        model,
        host=_ReplayHost(frame),
        grid=grid,
        seed=1,
        character_id=0,
        ascension=10,
        reset_flags=0,
        top_k=2,
        max_decisions=1,
        margin_threshold=100.0,
        rollout_steps=0,
    )
    result = search.choose(
        [0, 1], decision, plan, expected_step_id=2
    )
    assert result is not None
    assert result.action == decision.action
    assert len(result.candidates) == 2
    assert search.used_decisions == 1
    assert search.report()["traces"][0]["action"] == decision.action
