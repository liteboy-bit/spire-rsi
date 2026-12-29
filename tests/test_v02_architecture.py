from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "spirenet" / "py"
if str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

from spire import schema as S  # noqa: E402

from spire_rsi.llm.entity_features import (  # noqa: E402
    ENTITY_FEATURE_COUNT,
    entity_features,
)
from spire_rsi.llm.evolve import (  # noqa: E402
    DemoBank,
    DemoCase,
    FailureCase,
    HarnessEvolver,
)
from spire_rsi.llm.memory import MemoryQuery, MemoryStore  # noqa: E402
from spire_rsi.llm.policy_contract import (  # noqa: E402
    HeuristicGrid,
    PolicyContext,
    PolicyRouter,
    RouteRule,
)
from spire_rsi.llm.policy_grid import GridDecision  # noqa: E402
from spire_rsi.llm.run_plan import default_run_plan  # noqa: E402
from spire_rsi.llm.skills import Skill, SkillLibrary  # noqa: E402
from spire_rsi.llm.strategic_packet import (  # noqa: E402
    ExecutionReport,
    StrategicPacketBuilder,
)


class _Renderer:
    S = S


def _frame_with_card(card_id: int = 1) -> object:
    tables = [np.zeros((0, 8), dtype=np.int32) for _ in range(16)]
    cards = np.zeros((1, 25), dtype=np.int32)
    cards[0, int(S.CardCol.ZONE)] = int(S.Zone.HAND)
    cards[0, int(S.CardCol.CARD_ID)] = card_id
    cards[0, int(S.CardCol.COUNT)] = 1
    tables[int(S.Table.CARDS)] = cards
    relics = np.zeros((1, 9), dtype=np.int32)
    relics[0, int(S.RelicCol.RELIC_ID)] = 7
    tables[int(S.Table.RELICS)] = relics
    creatures = np.zeros((1, 16), dtype=np.int32)
    creatures[0, int(S.CreatureCol.MODEL_ID)] = 11
    creatures[0, int(S.CreatureCol.ALIVE)] = 1
    tables[int(S.Table.CREATURES)] = creatures

    class Frame:
        def __init__(self) -> None:
            self.tables = tables
            self.gvals = [0] * 64

    return Frame()


def test_memory_requires_promotion_and_filters_retrieval() -> None:
    store = MemoryStore()
    candidate = store.propose(
        "Keep the deck small before the second elite.",
        kind="strategic_lesson",
        act=1,
        archetype="balanced",
        tags=("elite", "deck"),
        confidence=0.4,
    )
    assert candidate.status == "candidate"
    assert store.retrieve(MemoryQuery(act=1)) == ()
    store.promote(candidate.item_id, evidence=("replay:1",), confidence=0.8)
    retrieved = store.retrieve(MemoryQuery(act=1, tags=("elite",)))
    assert [item.item_id for item in retrieved] == [candidate.item_id]
    store.retire(candidate.item_id)
    assert store.retrieve(MemoryQuery(act=1)) == ()


def test_skill_library_versions_and_predicates() -> None:
    library = SkillLibrary()
    library.register(
        Skill(
            name="save_for_boss",
            version="0.1",
            description="Keep potions for the boss.",
            tags=("boss", "resource"),
            predicate=lambda state: state.get("kind") == "MAP",
            apply=lambda state: {"potion_policy": "save_for_boss"},
        )
    )
    assert library.available({"kind": "COMBAT"}) == ()
    assert len(library.available({"kind": "MAP"})) == 1
    assert library.execute("save_for_boss", {"kind": "MAP"}) == {
        "potion_policy": "save_for_boss"
    }
    library.register(
        Skill(
            name="save_for_boss",
            version="0.2",
            description="New version.",
            predicate=lambda state: True,
        )
    )
    assert library.get("save_for_boss").version == "0.2"
    library.disable("save_for_boss")
    assert library.available({"kind": "MAP"}) == ()


def test_policy_router_selects_by_rule_and_falls_back() -> None:
    class Policy:
        name = "fake"

        def __init__(self, action: int) -> None:
            self.action = action

        def select(self, frame, kind_name, plan, action_labels, context=None):
            return GridDecision(
                action=self.action,
                score=1.0,
                margin=0.5,
                confidence=0.9,
                cell="fake",
                reason=f"fake-{self.action}",
            )

    router = PolicyRouter(
        {"default": Policy(0), "combat": Policy(1)},
        default="default",
        rules=(
            RouteRule(
                name="combat_only",
                predicate=lambda ctx: ctx.kind_name == "COMBAT",
                policy="combat",
            ),
        ),
    )
    plan = default_run_plan()
    context = PolicyContext(plan=plan, metadata={"act": 1})
    assert router.select(None, "MAP", plan, ["a"], context).action == 0
    assert router.last_route == "default"
    assert router.select(None, "COMBAT", plan, ["a"], context).action == 1
    assert router.last_route == "combat"
    assert router.report()["routes"]["combat:combat_only"] == 1


def test_strategic_packet_is_bounded_and_uses_active_memory() -> None:
    store = MemoryStore()
    candidate = store.propose(
        "A" * 3000,
        kind="strategic_lesson",
        act=1,
        archetype="balanced",
        tags=("elite",),
    )
    store.promote(candidate.item_id)
    builder = StrategicPacketBuilder(
        store,
        max_memory_items=2,
        max_memory_chars=120,
        max_observation_chars=200,
    )
    packet = builder.build(
        trigger="run_start",
        priority=100,
        detail="first",
        act=1,
        kind_name="MAP",
        step_id=1,
        observation="B" * 500,
        plan=default_run_plan(),
        execution_report=ExecutionReport(decisions=2),
        budget={"remaining_calls": 3},
    )
    assert len(packet.observation) == 200
    assert packet.memory == ()
    rendered = packet.render()
    assert "trigger" in rendered and "execution_report" in rendered
    assert len(rendered) < 5000


def test_demo_bank_and_harness_evolver_propose_and_gate() -> None:
    bank = DemoBank(
        [
            DemoCase(
                demo_id="demo-1",
                state={"act": 1},
                action="play",
                outcome="success",
                score=0.8,
                tags=("elite",),
            )
        ]
    )
    assert len(bank.retrieve(tags=("elite",))) == 1
    evolver = HarnessEvolver(bank)
    failures = [
        FailureCase("f1", "strategy", "missing route evidence", tags=("route",)),
        FailureCase("f2", "strategy", "missing route evidence", tags=("route",)),
        FailureCase("f3", "execution", "grid chose a losing card"),
    ]
    attribution = evolver.attribute(failures)
    assert attribution["counts"]["strategy"] == 2
    candidates = evolver.propose(failures)
    assert len(candidates) == 2
    assert candidates[0].kind == "strategic"
    evaluated = evolver.evaluate(
        candidates[0].candidate_id,
        lambda candidate: {"passed": True, "score": 0.9, "evidence": ["unit"]},
    )
    assert evaluated.status == "promoted"
    assert evaluated.score == 0.9


def test_entity_features_are_deterministic_and_identity_sensitive() -> None:
    renderer = _Renderer()
    first = entity_features(_frame_with_card(1), renderer)
    same = entity_features(_frame_with_card(1), renderer)
    other = entity_features(_frame_with_card(2), renderer)
    assert len(first) == ENTITY_FEATURE_COUNT
    assert first == same
    assert first != other
    assert abs(sum(value * value for value in first) - 1.0) < 1.0e-9


def test_combat_model_inserts_entity_block_before_card_buckets() -> None:
    from spire_rsi.llm.policy_grid import PolicyGrid, combat_feature_names

    grid = PolicyGrid(_Renderer())
    base_width = len(combat_feature_names())
    grid.combat_weights = {
        "context_features": None,
        "state_features": None,
        "entity_features": "entity-hash-v1",
        "normalization": None,
        "layers": [
            (
                np.eye(base_width + ENTITY_FEATURE_COUNT),
                np.zeros(base_width + ENTITY_FEATURE_COUNT),
            )
        ],
    }
    entity = [0.0] * ENTITY_FEATURE_COUNT
    entity[0] = 1.0
    vectors = grid._combat_model_vectors([[0.0] * base_width], entity=entity)
    assert len(vectors[0]) == base_width + ENTITY_FEATURE_COUNT
    assert vectors[0][49] == 1.0
    assert vectors[0][49 + ENTITY_FEATURE_COUNT :] == [0.0] * 128


def test_heuristic_grid_adapter_accepts_context() -> None:
    class Grid:
        def select(self, frame, kind_name, plan, action_labels, context=None):
            return GridDecision(
                action=0,
                score=0.0,
                margin=0.0,
                reason="adapter",
                confidence=1.0,
                cell="adapter",
            )

    adapter = HeuristicGrid(Grid())
    decision = adapter.select(
        None,
        "MAP",
        default_run_plan(),
        ["a"],
        PolicyContext(plan=default_run_plan()),
    )
    assert decision.reason == "adapter"
