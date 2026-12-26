"""Tests for DSH headless JSON event accounting."""

from __future__ import annotations

import json
from pathlib import Path

from spire_rsi.p_group.dsh_events import summarize_dsh_events


def _write_events(path: Path, events: list[dict[str, object] | str]) -> None:
    lines = []
    for event in events:
        lines.append(event if isinstance(event, str) else json.dumps(event))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_summarizes_usage_tools_errors_and_final(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    _write_events(
        path,
        [
            {"type": "session", "sessionId": "s1", "cwd": "C:/work"},
            {"type": "status", "phase": "turn_start", "turn": 1},
            {"type": "status", "phase": "step_start", "turn": 1, "step": 1},
            {
                "type": "status",
                "phase": "step_end",
                "usage": {"inputTokens": 100, "outputTokens": 20, "totalTokens": 120},
            },
            {
                "type": "status",
                "phase": "step_end",
                "usage": {"inputTokens": 50, "outputTokens": 5, "totalTokens": 55},
            },
            {"type": "thinking", "text": "reasoning"},
            {"type": "text", "text": "answer"},
            {
                "type": "tool_call",
                "callId": "c1",
                "tool": "mcp__spire__observe",
                "input": {},
            },
            {
                "type": "tool_result",
                "callId": "c1",
                "status": "completed",
                "result": "STATUS: IN_PROGRESS",
            },
            {"type": "tool_call", "callId": "c2", "tool": "mcp__spire__step", "input": {}},
            {
                "type": "tool_result",
                "callId": "c2",
                "status": "error",
                "error": {"name": "ActionError"},
            },
            {"type": "final", "sessionId": "s1", "reason": {"kind": "completed"}, "text": "WIN"},
        ],
    )

    summary = summarize_dsh_events(path)

    assert summary.event_count == 12
    assert summary.invalid_lines == []
    assert summary.session_ids == ["s1"]
    assert summary.usage_events == 2
    assert summary.input_tokens == 150
    assert summary.output_tokens == 25
    assert summary.total_tokens == 175
    assert summary.step_events == 1
    assert summary.tool_call_total == 2
    assert summary.tool_calls == {
        "mcp__spire__observe": 1,
        "mcp__spire__step": 1,
    }
    assert summary.tool_result_total == 2
    assert summary.tool_result_errors == 1
    assert summary.tool_error_by_tool == {"mcp__spire__step": 1}
    assert summary.final_reason_kind == "completed"
    assert summary.final_text_present is True
    assert summary.completed is True


def test_counts_non_json_lines_and_missing_final(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    _write_events(
        path,
        [
            {"type": "session", "sessionId": "s2"},
            "not json",
            {"type": "error", "message": "runner failed"},
            {"type": "final", "sessionId": "s2", "reason": {"kind": "aborted"}, "text": ""},
        ],
    )

    summary = summarize_dsh_events(path)

    assert summary.event_count == 3
    assert summary.invalid_lines == [2]
    assert summary.error_events == ["runner failed"]
    assert summary.final_reason_kind == "aborted"
    assert summary.final_text_present is False
    assert summary.completed is False


def test_empty_stream_is_incomplete(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    path.write_text("", encoding="utf-8")

    summary = summarize_dsh_events(path)

    assert summary.event_count == 0
    assert summary.completed is False
    assert summary.to_dict()["tool_calls"] == {}
