from __future__ import annotations

from pathlib import Path

import pytest

from spire_rsi.llm.macro import MacroPolicy, SpireNetExecutor


class FakeEngine:
    def __init__(self, response: dict) -> None:
        self.response = response
        self.calls: list[dict] = []

    def infer(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class FakeBaseline:
    character = "IRONCLAD"
    checkpoint = Path("fake-ironclad.pt")

    def __init__(self, response: dict) -> None:
        self.engine = FakeEngine(response)

    def create_engine(self):
        return self.engine


class FakeFrame:
    payload = b"frame"


def test_macro_policy_selects_only_named_kinds() -> None:
    policy = MacroPolicy.from_csv(
        "card_reward, event",
        executor=SpireNetExecutor(FakeBaseline({"ok": True, "actions": []})),
    )
    assert policy.should_call_llm("CARD_REWARD")
    assert policy.should_call_llm("event")
    assert not policy.should_call_llm("COMBAT")
    assert policy.metadata()["llm_kinds"] == ["CARD_REWARD", "EVENT"]
    assert policy.metadata()["executor"]["name"] == "spirenet-v2.2"


def test_spirenet_executor_picks_highest_probability_legal_action() -> None:
    baseline = FakeBaseline(
        {
            "ok": True,
            "actions": [
                {"row": 0, "prob": 0.1, "banned": False},
                {"row": 1, "prob": 0.8, "banned": True},
                {"row": 2, "prob": 0.7, "banned": False},
                {"row": 3, "prob": 0.0, "banned": False},
            ],
        }
    )
    executor = SpireNetExecutor(baseline)
    action = executor.select_action(
        FakeFrame(),
        prev_action=4,
        req_id=7,
        game="macro-ironclad-2000",
        action_count=5,
    )
    assert action == 2
    call = baseline.engine.calls[0]
    assert call["prev_action"] == 4
    assert call["req_id"] == 7
    assert call["game"] == "macro-ironclad-2000"
    assert call["peek"] is False


def test_spirenet_executor_rejects_out_of_range_row() -> None:
    executor = SpireNetExecutor(
        FakeBaseline(
            {"ok": True, "actions": [{"row": 9, "prob": 0.9, "banned": False}]}
        )
    )
    with pytest.raises(RuntimeError, match="out-of-range"):
        executor.select_action(
            FakeFrame(),
            prev_action=-1,
            req_id=1,
            game="macro-ironclad-2000",
            action_count=3,
        )
