"""Aggregate metrics for frozen-LLM batch evaluations (M1-03)."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

Z_95 = 1.959963984540054


def wilson_interval(successes: int, total: int, *, z: float = Z_95) -> list[float] | None:
    """Return a two-sided Wilson score interval for a binomial proportion."""

    if total <= 0:
        return None
    if successes < 0 or successes > total:
        raise ValueError("successes must be within 0..total")
    p = successes / total
    denominator = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denominator
    margin = (
        z
        * math.sqrt(p * (1.0 - p) / total + z * z / (4.0 * total * total))
        / denominator
    )
    return [max(0.0, center - margin), min(1.0, center + margin)]


def aggregate_summaries(
    summaries: Iterable[Mapping[str, Any]], *, seeds: Iterable[int] | None = None
) -> dict[str, Any]:
    """Aggregate episode summaries; error summaries are reported separately."""

    rows = [dict(row) for row in summaries if not row.get("error")]
    errors = [dict(row) for row in summaries if row.get("error")]
    n = len(rows)

    def total(path: str) -> int:
        return sum(int((row.get("usage") or {}).get(path, 0)) for row in rows)

    def total_field(name: str) -> int:
        return sum(int(row.get(name, 0)) for row in rows)

    wins = sum(1 for row in rows if row.get("result_name") == "WIN")
    losses = sum(1 for row in rows if row.get("result_name") == "LOSS")
    aborted = sum(1 for row in rows if row.get("result_name") == "ABORTED")
    decisions = total_field("decisions")
    requests = total("requests")
    invalid_replies = total_field("invalid_replies")
    fallbacks = total_field("fallbacks")
    wall_seconds = sum(float((row.get("timing") or {}).get("wall_seconds", 0.0)) for row in rows)
    floor_rows = [
        int(row["furthest_floor"])
        for row in rows
        if isinstance(row.get("furthest_floor"), int)
        and not isinstance(row.get("furthest_floor"), bool)
    ]

    aggregate: dict[str, Any] = {
        "schema_version": "spire-eval-aggregate-v1",
        "n_attempted": n + len(errors),
        "n_completed": n,
        "n_errors": len(errors),
        "wins": wins,
        "losses": losses,
        "aborted": aborted,
        "win_rate": wins / n if n else None,
        "win_rate_ci95": wilson_interval(wins, n),
        "invalid_replies": invalid_replies,
        "invalid_reply_rate": invalid_replies / requests if requests else None,
        "fallbacks": fallbacks,
        "fallback_rate": fallbacks / decisions if decisions else None,
        "repair_requests": total_field("repair_requests"),
        "mean_furthest_floor": (
            sum(floor_rows) / len(floor_rows) if floor_rows else None
        ),
        "max_furthest_floor": max(floor_rows) if floor_rows else None,
        "furthest_floor_by_seed": {
            str(row.get("seed")): row["furthest_floor"]
            for row in rows
            if isinstance(row.get("furthest_floor"), int)
            and not isinstance(row.get("furthest_floor"), bool)
        },
        "decisions": decisions,
        "requests": requests,
        "llm_calls_per_game": requests / n if n else None,
        "tokens_per_game": total("total_tokens") / n if n else None,
        "prompt_tokens": total("prompt_tokens"),
        "completion_tokens": total("completion_tokens"),
        "reasoning_tokens": total("reasoning_tokens"),
        "total_tokens": total("total_tokens"),
        "avg_llm_seconds": (
            sum(float((row.get("usage") or {}).get("llm_seconds", 0.0)) for row in rows)
            / requests
            if requests
            else None
        ),
        "total_llm_seconds": sum(
            float((row.get("usage") or {}).get("llm_seconds", 0.0)) for row in rows
        ),
        "total_episode_wall_seconds": wall_seconds,
        "mean_episode_wall_seconds": wall_seconds / n if n else None,
        "models_seen": sorted(
            {str(row.get("model_seen")) for row in rows if row.get("model_seen")}
        ),
        "seeds_requested": sorted(int(seed) for seed in seeds) if seeds is not None else [],
        "seeds_completed": sorted(
            int(row["seed"]) for row in rows if row.get("seed") is not None
        ),
        "error_seeds": [
            {"seed": row.get("seed"), "error": row.get("error")} for row in errors
        ],
    }
    return aggregate
