"""Summarize DSH headless ``--json`` event streams for P-group runs.

The stream is a projection of DSH's durable session log.  It carries one
``status`` event per model request with usage, tool-call events, and a final
turn reason, so it is enough to account for P-group token use and tool access
without reading DSH's private session store.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class DshEventSummary:
    """Aggregated facts from one DSH ``--json`` event stream."""

    event_count: int = 0
    invalid_lines: list[int] = field(default_factory=list)
    session_ids: list[str] = field(default_factory=list)
    usage_events: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    tool_call_total: int = 0
    tool_calls: Counter[str] = field(default_factory=Counter)
    tool_result_total: int = 0
    tool_result_errors: int = 0
    tool_error_by_tool: Counter[str] = field(default_factory=Counter)
    step_events: int = 0
    thinking_events: int = 0
    text_events: int = 0
    error_events: list[str] = field(default_factory=list)
    final_reason_kind: str | None = None
    final_text_present: bool = False
    completed: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable accounting record."""

        return {
            "event_count": self.event_count,
            "invalid_lines": self.invalid_lines,
            "session_ids": self.session_ids,
            "usage_events": self.usage_events,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "tool_call_total": self.tool_call_total,
            "tool_calls": dict(self.tool_calls),
            "tool_result_total": self.tool_result_total,
            "tool_result_errors": self.tool_result_errors,
            "tool_error_by_tool": dict(self.tool_error_by_tool),
            "step_events": self.step_events,
            "thinking_events": self.thinking_events,
            "text_events": self.text_events,
            "error_events": self.error_events,
            "final_reason_kind": self.final_reason_kind,
            "final_text_present": self.final_text_present,
            "completed": self.completed,
        }


def _usage_int(usage: dict[str, Any], key: str) -> int:
    value = usage.get(key, 0)
    if isinstance(value, bool):
        return 0
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, float) and value >= 0:
        return int(value)
    return 0


def summarize_dsh_events(path: str | Path) -> DshEventSummary:
    """Read one event stream and aggregate usage, tools, and completion."""

    summary = DshEventSummary()
    call_tool_by_id: dict[str, str] = {}
    seen_sessions: set[str] = set()
    path = Path(path)
    with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                summary.invalid_lines.append(line_number)
                continue
            if not isinstance(event, dict):
                summary.invalid_lines.append(line_number)
                continue

            summary.event_count += 1
            kind = event.get("type")
            if kind == "session":
                session_id = event.get("sessionId")
                if isinstance(session_id, str) and session_id not in seen_sessions:
                    seen_sessions.add(session_id)
                    summary.session_ids.append(session_id)
            elif kind == "status":
                phase = event.get("phase")
                if phase == "step_start":
                    summary.step_events += 1
                elif phase == "step_end":
                    usage = event.get("usage")
                    if isinstance(usage, dict):
                        summary.usage_events += 1
                        summary.input_tokens += _usage_int(usage, "inputTokens")
                        summary.output_tokens += _usage_int(usage, "outputTokens")
                        summary.total_tokens += _usage_int(usage, "totalTokens")
            elif kind == "tool_call":
                summary.tool_call_total += 1
                tool = event.get("tool")
                if isinstance(tool, str):
                    summary.tool_calls[tool] += 1
                    call_id = event.get("callId")
                    if isinstance(call_id, str):
                        call_tool_by_id[call_id] = tool
                else:
                    summary.tool_calls["<missing>"] += 1
            elif kind == "tool_result":
                summary.tool_result_total += 1
                call_id = event.get("callId")
                if isinstance(call_id, str):
                    tool = call_tool_by_id.get(call_id, "<unknown>")
                else:
                    tool = "<unknown>"
                if event.get("status") == "error" or "error" in event:
                    summary.tool_result_errors += 1
                    summary.tool_error_by_tool[tool] += 1
            elif kind == "thinking":
                summary.thinking_events += 1
            elif kind == "text":
                summary.text_events += 1
            elif kind == "error":
                message = event.get("message")
                summary.error_events.append(message if isinstance(message, str) else "error")
            elif kind == "final":
                reason = event.get("reason")
                if isinstance(reason, dict) and isinstance(reason.get("kind"), str):
                    summary.final_reason_kind = reason["kind"]
                text = event.get("text")
                summary.final_text_present = isinstance(text, str) and bool(text)
                summary.completed = summary.final_reason_kind == "completed"
    return summary

