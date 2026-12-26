"""Tests for P-group aggregate accounting."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spire_rsi.p_group.aggregate import (
    aggregate_p_group_runs,
    find_p_group_run_dirs,
    load_p_group_run,
)


def _write_run(
    root: Path,
    seed: int,
    *,
    result: str,
    token_input: int,
    token_output: int,
    events: bool = True,
    tool: str = "mcp__spire__step",
) -> Path:
    run = root / str(seed)
    run.mkdir(parents=True)
    summary = {
        "seed": seed,
        "product": "dsh",
        "model": "deepseek-v4.1-flash",
        "reasoning_effort": "medium",
        "result_name": result,
        "completed": result in {"WIN", "LOSS"},
        "terminal": result in {"WIN", "LOSS"},
        "decisions": 10,
        "furthest_floor": 4,
        "final_floor": 3,
        "invalid_actions": 1,
        "tool_calls_total": 2,
        "tool_call_counts": {"observe": 1, "step": 1},
        "tool_errors_total": 1,
        "tool_error_counts": {"step": 1},
        "wall_seconds": 12.0,
        "error": None,
    }
    (run / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    if events:
        lines = [
            {"type": "session", "sessionId": f"s-{seed}"},
            {
                "type": "status",
                "phase": "step_end",
                "usage": {
                    "inputTokens": token_input,
                    "outputTokens": token_output,
                    "totalTokens": token_input + token_output,
                },
            },
            {"type": "tool_call", "callId": "c1", "tool": tool, "input": {}},
            {"type": "tool_result", "callId": "c1", "status": "completed", "result": "ok"},
            {"type": "final", "reason": {"kind": "completed"}, "text": result},
        ]
        (run / "dsh-events.jsonl").write_text(
            "\n".join(json.dumps(line) for line in lines) + "\n",
            encoding="utf-8",
        )
    (run / "process.json").write_text(
        json.dumps(
            {
                "dsh_exit": 0,
                "process_wall_seconds": 15.0,
                "dsh_version": "0.2.2-alpha.2",
            }
        ),
        encoding="utf-8",
    )
    return run


def test_aggregate_counts_tokens_tools_and_pairs(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    _write_run(root, 2000, result="WIN", token_input=100, token_output=20)
    _write_run(root, 2001, result="LOSS", token_input=80, token_output=10)
    runs = [load_p_group_run(path) for path in find_p_group_run_dirs(root)]

    aggregate = aggregate_p_group_runs(
        runs,
        expected_seeds=[2000, 2001, 2002],
        baseline_rows=[
            {"seed": 2000, "result_name": "LOSS", "furthest_floor": 2},
            {"seed": 2001, "result_name": "LOSS", "furthest_floor": 3},
        ],
    )

    assert aggregate["n_attempted"] == 2
    assert aggregate["n_valid"] == 2
    assert aggregate["missing_seeds"] == [2002]
    assert aggregate["wins"] == 1
    assert aggregate["losses"] == 1
    assert aggregate["win_rate"] == 0.5
    assert aggregate["win_rate_ci95"] == pytest.approx(
        [0.09453120573423074, 0.9054687942657693]
    )
    assert aggregate["invalid_actions"] == 2
    assert aggregate["dsh_total_tokens"] == 210
    assert aggregate["dsh_input_tokens"] == 180
    assert aggregate["dsh_output_tokens"] == 30
    assert aggregate["tool_calls"] == {"mcp__spire__step": 2}
    assert aggregate["mcp_tool_calls"] == {"observe": 2, "step": 2}
    assert aggregate["unauthorized_tool_calls"] == {}
    assert aggregate["mean_furthest_floor"] == 4.0
    assert aggregate["paired"]["n_pairs"] == 2
    assert aggregate["paired"]["p_group_only_win"] == 1
    assert aggregate["paired"]["both_not_win"] == 1


def test_aggregate_flags_missing_events_and_unauthorized_tool(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    _write_run(
        root,
        2000,
        result="LOSS",
        token_input=1,
        token_output=1,
        events=False,
    )
    _write_run(
        root,
        2001,
        result="LOSS",
        token_input=1,
        token_output=1,
        tool="shell",
    )
    runs = [load_p_group_run(path) for path in find_p_group_run_dirs(root)]

    aggregate = aggregate_p_group_runs(runs, expected_seeds=[2000, 2001])

    assert aggregate["dsh_missing_events_seeds"] == [2000]
    assert aggregate["dsh_incomplete_seeds"] == []
    assert aggregate["dsh_unauthorized_tool_calls"] == {"shell": 1}
    assert aggregate["unauthorized_tool_calls"] == {"shell": 1}
    assert aggregate["tool_calls"] == {"shell": 1}
