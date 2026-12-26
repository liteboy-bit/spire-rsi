"""Aggregate restricted P-group episodes and DSH event accounting."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from ..eval_stats import wilson_interval
from .dsh_events import summarize_dsh_events

ALLOWED_PRODUCT_TOOLS = {
    "mcp__spire__observe",
    "mcp__spire__step",
    "observe",
    "step",
}


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return data if isinstance(data, dict) else None


def load_p_group_run(run_dir: str | Path) -> dict[str, Any]:
    """Load one run directory written by the P-group MCP session."""

    directory = Path(run_dir)
    summary = _read_json(directory / "summary.json")
    if summary is None:
        raise ValueError(f"missing summary.json in {directory}")
    events_path = directory / "dsh-events.jsonl"
    events = summarize_dsh_events(events_path).to_dict() if events_path.exists() else None
    process = _read_json(directory / "process.json")
    return {
        "directory": str(directory),
        "summary": summary,
        "events": events,
        "process": process,
    }


def find_p_group_run_dirs(root: str | Path) -> list[Path]:
    """Return run directories containing a P-group summary.json."""

    root = Path(root)
    if (root / "summary.json").exists():
        return [root]
    return sorted({path.parent for path in root.rglob("summary.json")})


def _as_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return 0


def aggregate_p_group_runs(
    runs: list[dict[str, Any]],
    *,
    expected_seeds: list[int] | None = None,
    baseline_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Aggregate P-group outcomes, tools, tokens, and floors."""

    summaries = [run["summary"] for run in runs]
    valid = [
        row
        for row in summaries
        if row.get("completed") is True
        and row.get("result_name") in {"WIN", "LOSS"}
        and not row.get("error")
    ]
    incomplete = [row for row in summaries if row not in valid]
    wins = sum(1 for row in valid if row.get("result_name") == "WIN")
    losses = sum(1 for row in valid if row.get("result_name") == "LOSS")

    seed_values = [int(row["seed"]) for row in summaries if isinstance(row.get("seed"), int)]
    expected = sorted(expected_seeds) if expected_seeds is not None else []
    missing = [seed for seed in expected if seed not in set(seed_values)]
    invalid_actions = sum(_as_int(row.get("invalid_actions")) for row in valid)
    decisions = sum(_as_int(row.get("decisions")) for row in valid)
    tool_call_counts: Counter[str] = Counter()
    tool_error_counts: Counter[str] = Counter()
    for row in valid:
        tool_call_counts.update(
            {str(k): _as_int(v) for k, v in (row.get("tool_call_counts") or {}).items()}
        )
        tool_error_counts.update(
            {str(k): _as_int(v) for k, v in (row.get("tool_error_counts") or {}).items()}
        )

    dsh_usage_events = 0
    dsh_input_tokens = 0
    dsh_output_tokens = 0
    dsh_total_tokens = 0
    dsh_tool_calls: Counter[str] = Counter()
    dsh_tool_result_errors = 0
    dsh_event_errors: list[str] = []
    dsh_missing_events: list[int | None] = []
    dsh_incomplete: list[int | None] = []
    process_wall_seconds = 0.0
    mcp_wall_seconds = 0.0
    versions: set[str] = set()
    exit_codes: list[int] = []
    for run in runs:
        summary = run["summary"]
        events = run.get("events")
        seed = summary.get("seed")
        if events is None:
            dsh_missing_events.append(seed)
        else:
            dsh_usage_events += _as_int(events.get("usage_events"))
            dsh_input_tokens += _as_int(events.get("input_tokens"))
            dsh_output_tokens += _as_int(events.get("output_tokens"))
            dsh_total_tokens += _as_int(events.get("total_tokens"))
            dsh_tool_calls.update(
                {str(k): _as_int(v) for k, v in (events.get("tool_calls") or {}).items()}
            )
            dsh_tool_result_errors += _as_int(events.get("tool_result_errors"))
            dsh_event_errors.extend(str(item) for item in (events.get("error_events") or []))
            if not events.get("completed"):
                dsh_incomplete.append(seed)
        process = run.get("process") or {}
        if isinstance(process.get("process_wall_seconds"), (int, float)):
            process_wall_seconds += float(process["process_wall_seconds"])
        if isinstance(process.get("dsh_exit"), int) and not isinstance(
            process.get("dsh_exit"), bool
        ):
            exit_codes.append(int(process["dsh_exit"]))
        if isinstance(process.get("dsh_version"), str) and process["dsh_version"]:
            versions.add(process["dsh_version"])
        mcp_wall_seconds += float(summary.get("wall_seconds") or 0.0)

    mcp_tool_calls = tool_call_counts
    dsh_unauthorized = {
        name: count
        for name, count in dsh_tool_calls.items()
        if name not in ALLOWED_PRODUCT_TOOLS
    }
    mcp_unauthorized = {
        name: count
        for name, count in mcp_tool_calls.items()
        if name not in ALLOWED_PRODUCT_TOOLS
    }
    unauthorized = {
        name: max(
            int(dsh_unauthorized.get(name, 0)),
            int(mcp_unauthorized.get(name, 0)),
        )
        for name in set(dsh_unauthorized) | set(mcp_unauthorized)
    }
    valid_count = len(valid)
    floor_values = [
        int(row["furthest_floor"])
        for row in valid
        if isinstance(row.get("furthest_floor"), int)
        and not isinstance(row.get("furthest_floor"), bool)
    ]

    record: dict[str, Any] = {
        "schema_version": "spire-p-group-aggregate-v1",
        "product_labels": sorted(
            {str(row.get("product")) for row in summaries if row.get("product")}
        ),
        "models": sorted({str(row.get("model")) for row in summaries if row.get("model")}),
        "reasoning_efforts": sorted(
            {str(row.get("reasoning_effort")) for row in summaries if row.get("reasoning_effort")}
        ),
        "dsh_versions": sorted(versions),
        "n_attempted": len(summaries),
        "n_completed": valid_count,
        "n_valid": valid_count,
        "n_requested": len(expected),
        "n_incomplete": len(incomplete),
        "n_errors": sum(1 for row in summaries if row.get("error")),
        "seeds_requested": expected,
        "seeds_completed": sorted(seed_values),
        "missing_seeds": missing,
        "wins": wins,
        "losses": losses,
        "win_rate": wins / valid_count if valid_count else None,
        "win_rate_ci95": wilson_interval(wins, valid_count),
        "invalid_actions": invalid_actions,
        "invalid_action_rate": invalid_actions / decisions if decisions else None,
        "decisions": decisions,
        "tool_calls": (
            dict(dsh_tool_calls) if dsh_tool_calls else dict(mcp_tool_calls)
        ),
        "tool_call_source": "dsh_events" if dsh_tool_calls else "mcp_summary",
        "mcp_tool_calls": dict(mcp_tool_calls),
        "dsh_tool_calls": dict(dsh_tool_calls),
        "tool_errors": dict(tool_error_counts),
        "tool_errors_total": sum(_as_int(row.get("tool_errors_total")) for row in valid),
        "mcp_unauthorized_tool_calls": mcp_unauthorized,
        "dsh_unauthorized_tool_calls": dsh_unauthorized,
        "unauthorized_tool_calls": unauthorized,
        "dsh_usage_events": dsh_usage_events,
        "dsh_input_tokens": dsh_input_tokens,
        "dsh_output_tokens": dsh_output_tokens,
        "dsh_total_tokens": dsh_total_tokens,
        "dsh_tool_result_errors": dsh_tool_result_errors,
        "dsh_event_errors": dsh_event_errors,
        "dsh_missing_events_seeds": dsh_missing_events,
        "dsh_incomplete_seeds": dsh_incomplete,
        "dsh_exit_codes": exit_codes,
        "mean_tokens_per_valid_game": dsh_total_tokens / valid_count if valid_count else None,
        "mean_input_tokens_per_valid_game": dsh_input_tokens / valid_count if valid_count else None,
        "mean_output_tokens_per_valid_game": (
            dsh_output_tokens / valid_count if valid_count else None
        ),
        "process_wall_seconds": round(process_wall_seconds, 3) if process_wall_seconds else None,
        "mean_process_wall_seconds": (
            process_wall_seconds / len(summaries) if summaries and process_wall_seconds else None
        ),
        "mcp_wall_seconds": round(mcp_wall_seconds, 3) if mcp_wall_seconds else None,
        "mean_mcp_wall_seconds": (
            mcp_wall_seconds / len(summaries) if summaries and mcp_wall_seconds else None
        ),
        "mean_furthest_floor": sum(floor_values) / len(floor_values) if floor_values else None,
        "max_furthest_floor": max(floor_values) if floor_values else None,
        "furthest_floor_by_seed": {
            str(row.get("seed")): row.get("furthest_floor")
            for row in valid
            if isinstance(row.get("furthest_floor"), int)
        },
        "estimated_cost": None,
        "cost_note": (
            "No per-token prices supplied; token counts are reported without a cost estimate."
        ),
        "error_runs": [
            {
                "seed": row.get("seed"),
                "result_name": row.get("result_name"),
                "error": row.get("error"),
            }
            for row in incomplete
        ],
    }

    if baseline_rows:
        baseline_by_seed = {
            int(row["seed"]): row.get("result_name")
            for row in baseline_rows
            if isinstance(row.get("seed"), int)
        }
        pairs = []
        for row in valid:
            seed = int(row["seed"])
            if seed not in baseline_by_seed:
                continue
            pairs.append(
                {
                    "seed": seed,
                    "baseline": baseline_by_seed[seed],
                    "p_group": row.get("result_name"),
                    "furthest_floor_baseline": next(
                        (
                            base.get("furthest_floor")
                            for base in baseline_rows
                            if base.get("seed") == seed
                        ),
                        None,
                    ),
                    "furthest_floor_p_group": row.get("furthest_floor"),
                }
            )
        record["paired"] = {
            "n_pairs": len(pairs),
            "both_win": sum(1 for p in pairs if p["baseline"] == "WIN" and p["p_group"] == "WIN"),
            "p_group_only_win": sum(
                1 for p in pairs if p["baseline"] != "WIN" and p["p_group"] == "WIN"
            ),
            "baseline_only_win": sum(
                1 for p in pairs if p["baseline"] == "WIN" and p["p_group"] != "WIN"
            ),
            "both_not_win": sum(
                1 for p in pairs if p["baseline"] != "WIN" and p["p_group"] != "WIN"
            ),
            "pairs": pairs,
        }
    return record

