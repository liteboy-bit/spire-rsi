"""Deterministic RSI cost estimates from measured episode metrics (M1-05).

The estimator separates measured episode cost from unmeasured proposal and
reflection calls.  Missing unit prices stay unknown: the script reports token
counts and a token formula instead of inventing a currency amount.
"""

from __future__ import annotations

from typing import Any


def _cost(
    prompt_tokens: float,
    completion_tokens: float,
    input_price_per_mtok: float | None,
    output_price_per_mtok: float | None,
) -> float | None:
    if input_price_per_mtok is None or output_price_per_mtok is None:
        return None
    return (
        prompt_tokens * input_price_per_mtok
        + completion_tokens * output_price_per_mtok
    ) / 1_000_000.0


def estimate_rsi_cost(
    *,
    episode_prompt_tokens: float,
    episode_completion_tokens: float,
    episode_wall_seconds: float,
    rounds: int,
    candidates_per_round: int,
    proposal_calls_per_candidate: int = 0,
    proposal_prompt_tokens: float = 0.0,
    proposal_completion_tokens: float = 0.0,
    train_episodes_per_candidate: int = 0,
    validation_episodes_per_candidate: int = 0,
    reflection_calls_per_candidate: int = 0,
    reflection_prompt_tokens: float = 0.0,
    reflection_completion_tokens: float = 0.0,
    final_test_episodes: int = 0,
    episode_overhead_factor: float = 1.0,
    input_price_per_mtok: float | None = None,
    output_price_per_mtok: float | None = None,
    currency: str | None = None,
    workers: int = 1,
) -> dict[str, Any]:
    """Estimate per-round and total RSI cost.

    ``candidates_per_round`` must include rejected and failed candidates.
    Reasoning tokens are included in ``completion_tokens`` by the gateway, so
    they are not added a second time.
    """

    if rounds < 0 or candidates_per_round < 0:
        raise ValueError("rounds and candidates_per_round must be non-negative")
    if workers < 1:
        raise ValueError("workers must be >= 1")
    if min(
        proposal_calls_per_candidate,
        train_episodes_per_candidate,
        validation_episodes_per_candidate,
        reflection_calls_per_candidate,
        final_test_episodes,
    ) < 0:
        raise ValueError("call and episode counts must be non-negative")
    if episode_prompt_tokens < 0 or episode_completion_tokens < 0:
        raise ValueError("episode token counts must be non-negative")
    if episode_overhead_factor <= 0:
        raise ValueError("episode_overhead_factor must be positive")
    if (input_price_per_mtok is None) != (output_price_per_mtok is None):
        raise ValueError("both prices are required for a currency estimate")

    proposal_calls = candidates_per_round * proposal_calls_per_candidate
    train_episodes = candidates_per_round * train_episodes_per_candidate
    validation_episodes = (
        candidates_per_round * validation_episodes_per_candidate
    )
    reflection_calls = candidates_per_round * reflection_calls_per_candidate

    effective_episode_prompt = episode_prompt_tokens * episode_overhead_factor
    effective_episode_completion = (
        episode_completion_tokens * episode_overhead_factor
    )
    effective_episode_seconds = episode_wall_seconds * episode_overhead_factor

    proposal_prompt = proposal_calls * proposal_prompt_tokens
    proposal_completion = proposal_calls * proposal_completion_tokens
    episode_prompt = (
        train_episodes + validation_episodes
    ) * effective_episode_prompt
    episode_completion = (
        train_episodes + validation_episodes
    ) * effective_episode_completion
    reflection_prompt = reflection_calls * reflection_prompt_tokens
    reflection_completion = reflection_calls * reflection_completion_tokens

    per_round_prompt = proposal_prompt + episode_prompt + reflection_prompt
    per_round_completion = (
        proposal_completion + episode_completion + reflection_completion
    )
    per_round_total = per_round_prompt + per_round_completion

    final_prompt = final_test_episodes * effective_episode_prompt
    final_completion = final_test_episodes * effective_episode_completion
    total_prompt = rounds * per_round_prompt + final_prompt
    total_completion = rounds * per_round_completion + final_completion
    total_tokens = total_prompt + total_completion

    per_round_seconds = (
        train_episodes + validation_episodes
    ) * effective_episode_seconds
    total_episode_seconds = (
        rounds * per_round_seconds
        + final_test_episodes * effective_episode_seconds
    )

    unmeasured: list[str] = []
    if proposal_calls and not (proposal_prompt_tokens or proposal_completion_tokens):
        unmeasured.append("proposal_calls")
    if reflection_calls and not (
        reflection_prompt_tokens or reflection_completion_tokens
    ):
        unmeasured.append("reflection_calls")

    price_known = (
        input_price_per_mtok is not None and output_price_per_mtok is not None
    )
    return {
        "schema_version": "spire-rsi-cost-estimate-v1",
        "basis": {
            "episode_prompt_tokens": episode_prompt_tokens,
            "episode_completion_tokens": episode_completion_tokens,
            "episode_total_tokens": episode_prompt_tokens + episode_completion_tokens,
            "episode_wall_seconds": episode_wall_seconds,
            "episode_overhead_factor": episode_overhead_factor,
            "effective_episode_prompt_tokens": effective_episode_prompt,
            "effective_episode_completion_tokens": effective_episode_completion,
            "reasoning_note": "reasoning tokens are a subset of completion tokens",
        },
        "assumptions": {
            "rounds": rounds,
            "candidates_per_round": candidates_per_round,
            "proposal_calls_per_candidate": proposal_calls_per_candidate,
            "proposal_prompt_tokens_per_call": proposal_prompt_tokens,
            "proposal_completion_tokens_per_call": proposal_completion_tokens,
            "train_episodes_per_candidate": train_episodes_per_candidate,
            "validation_episodes_per_candidate": validation_episodes_per_candidate,
            "reflection_calls_per_candidate": reflection_calls_per_candidate,
            "reflection_prompt_tokens_per_call": reflection_prompt_tokens,
            "reflection_completion_tokens_per_call": reflection_completion_tokens,
            "final_test_episodes": final_test_episodes,
            "episode_overhead_factor": episode_overhead_factor,
            "workers": workers,
            "candidate_count_includes_rejected": True,
        },
        "per_round": {
            "proposal_calls": proposal_calls,
            "train_episodes": train_episodes,
            "validation_episodes": validation_episodes,
            "reflection_calls": reflection_calls,
            "prompt_tokens": per_round_prompt,
            "completion_tokens": per_round_completion,
            "total_tokens": per_round_total,
            "episode_wall_seconds_serial": per_round_seconds,
            "episode_wall_seconds_ideal_parallel": per_round_seconds / workers,
            "cost": _cost(
                per_round_prompt,
                per_round_completion,
                input_price_per_mtok,
                output_price_per_mtok,
            ),
        },
        "total": {
            "rounds": rounds,
            "final_test_episodes": final_test_episodes,
            "prompt_tokens": total_prompt,
            "completion_tokens": total_completion,
            "total_tokens": total_tokens,
            "episode_wall_seconds_serial": total_episode_seconds,
            "episode_wall_seconds_ideal_parallel": total_episode_seconds / workers,
            "cost": _cost(
                total_prompt,
                total_completion,
                input_price_per_mtok,
                output_price_per_mtok,
            ),
        },
        "pricing": {
            "currency": (currency or "specified") if price_known else "unknown",
            "input_price_per_mtok": input_price_per_mtok,
            "output_price_per_mtok": output_price_per_mtok,
            "knowledge_note": (
                "prices are caller-supplied; no provider price is assumed"
            ),
        },
        "unmeasured_components": unmeasured,
        "caveats": [
            "episode tokens come from a measured baseline and may change under a candidate harness",
            "validation cost uses the same episode count for every candidate; "
            "early stopping can lower it",
            "proposal calls and multi-turn tool use are not measured unless supplied",
            "wall time is an ideal parallel estimate, not a scheduling guarantee",
            "failed and rejected candidates are counted to reflect RSI tax",
        ],
    }
