import pytest

from spire_rsi.cost_estimate import estimate_rsi_cost


def _base_estimate(**overrides):
    values = {
        "episode_prompt_tokens": 100,
        "episode_completion_tokens": 20,
        "episode_wall_seconds": 10,
        "rounds": 2,
        "candidates_per_round": 3,
        "proposal_calls_per_candidate": 1,
        "proposal_prompt_tokens": 50,
        "proposal_completion_tokens": 10,
        "train_episodes_per_candidate": 1,
        "validation_episodes_per_candidate": 2,
        "reflection_calls_per_candidate": 1,
        "reflection_prompt_tokens": 30,
        "reflection_completion_tokens": 5,
        "final_test_episodes": 4,
        "workers": 2,
    }
    values.update(overrides)
    return estimate_rsi_cost(**values)


def test_rsi_cost_counts_rounds_candidates_and_final_test() -> None:
    result = _base_estimate()
    per_round = result["per_round"]
    assert per_round["proposal_calls"] == 3
    assert per_round["train_episodes"] == 3
    assert per_round["validation_episodes"] == 6
    assert per_round["reflection_calls"] == 3
    assert per_round["prompt_tokens"] == 1140
    assert per_round["completion_tokens"] == 225
    assert per_round["total_tokens"] == 1365
    assert per_round["episode_wall_seconds_serial"] == 90
    assert per_round["episode_wall_seconds_ideal_parallel"] == 45

    total = result["total"]
    assert total["prompt_tokens"] == 2680
    assert total["completion_tokens"] == 530
    assert total["total_tokens"] == 3210
    assert total["episode_wall_seconds_serial"] == 220
    assert total["episode_wall_seconds_ideal_parallel"] == 110
    assert result["pricing"]["currency"] == "unknown"
    assert result["per_round"]["cost"] is None


def test_rsi_cost_uses_supplied_prices() -> None:
    result = _base_estimate(
        input_price_per_mtok=2.0,
        output_price_per_mtok=8.0,
        currency="USD",
    )
    assert result["pricing"]["currency"] == "USD"
    assert result["per_round"]["cost"] == pytest.approx(0.00408)
    assert result["total"]["cost"] == pytest.approx(0.0096)


def test_rsi_cost_reports_unmeasured_calls() -> None:
    result = _base_estimate(
        proposal_prompt_tokens=0,
        proposal_completion_tokens=0,
        reflection_prompt_tokens=0,
        reflection_completion_tokens=0,
    )
    assert "proposal_calls" in result["unmeasured_components"]
    assert "reflection_calls" in result["unmeasured_components"]


def test_rsi_cost_applies_episode_overhead_factor() -> None:
    result = _base_estimate(episode_overhead_factor=1.5)
    per_round = result["per_round"]
    assert per_round["prompt_tokens"] == 1140 + 450
    assert per_round["completion_tokens"] == 225 + 90
    assert per_round["episode_wall_seconds_serial"] == 135
    assert result["total"]["prompt_tokens"] == 2 * 1590 + 600
    assert result["total"]["completion_tokens"] == 2 * 315 + 120


def test_rsi_cost_requires_both_prices() -> None:
    with pytest.raises(ValueError, match="both prices"):
        _base_estimate(input_price_per_mtok=2.0)
