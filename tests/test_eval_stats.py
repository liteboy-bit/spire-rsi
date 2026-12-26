import pytest

from spire_rsi.eval_stats import aggregate_summaries, wilson_interval


def _summary(seed: int, result: str, *, error: str | None = None) -> dict:
    return {
        "seed": seed,
        "result_name": result,
        "error": error,
        "decisions": 2,
        "invalid_replies": 1,
        "repair_requests": 1,
        "fallbacks": 0,
        "furthest_floor": 12,
        "final_floor": 12,
        "model_seen": "model-x",
        "usage": {
            "requests": 2,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "reasoning_tokens": 2,
            "total_tokens": 15,
            "llm_seconds": 1.5,
        },
        "timing": {"wall_seconds": 2.0},
    }


def test_wilson_interval_bounds_and_validation() -> None:
    low, high = wilson_interval(5, 10)
    assert 0.0 <= low < 0.5 < high <= 1.0
    assert wilson_interval(0, 0) is None
    assert wilson_interval(0, 30)[0] == 0.0
    assert wilson_interval(30, 30)[1] == pytest.approx(1.0)
    with pytest.raises(ValueError):
        wilson_interval(31, 30)


def test_aggregate_keeps_errors_out_of_completed_metrics() -> None:
    rows = [
        _summary(2000, "WIN"),
        _summary(2001, "LOSS"),
        _summary(2002, "WIN", error="LLMRequestError: timeout"),
    ]
    result = aggregate_summaries(rows, seeds=[2000, 2001, 2002])
    assert result["n_attempted"] == 3
    assert result["n_completed"] == 2
    assert result["n_errors"] == 1
    assert result["wins"] == 1
    assert result["win_rate"] == 0.5
    assert result["requests"] == 4
    assert result["total_tokens"] == 30
    assert result["invalid_reply_rate"] == 2 / 4
    assert result["fallback_rate"] == 0.0
    assert result["llm_calls_per_game"] == 2
    assert result["tokens_per_game"] == 15
    assert result["seeds_completed"] == [2000, 2001]
    assert result["mean_furthest_floor"] == 12.0
    assert result["max_furthest_floor"] == 12
    assert result["furthest_floor_by_seed"] == {"2000": 12, "2001": 12}
    assert result["error_seeds"] == [{"seed": 2002, "error": "LLMRequestError: timeout"}]
    assert result["win_rate_ci95"] is not None
