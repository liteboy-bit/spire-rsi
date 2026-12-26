"""Protocol tests for the restricted P-group MCP surface."""

from __future__ import annotations

import io
import json

from spire_rsi.p_group.mcp_server import (
    TOOLS,
    SpireMcpServer,
    serve_stream,
)
from spire_rsi.p_group.spire_session import LazySpireSession


class FakeSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object], bool, str | None]] = []
        self.actions = ["END_TURN", "PLAY_CARD Strike"]
        self.closed = False

    def observe(self) -> str:
        return "STATE\nACTIONS\n[0] END_TURN\n[1] PLAY_CARD Strike"

    def step(self, action_index: int) -> str:
        if not 0 <= action_index < len(self.actions):
            raise ValueError("bad action")
        return f"APPLIED_ACTION: [{action_index}] {self.actions[action_index]}"

    def record_tool_call(
        self,
        name: str,
        arguments: dict[str, object],
        *,
        ok: bool,
        error: str | None,
    ) -> None:
        self.calls.append((name, arguments, ok, error))

    def close(self) -> None:
        self.closed = True


def _serve(messages: list[dict[str, object]], session: FakeSession) -> list[dict[str, object]]:
    source = io.StringIO("".join(json.dumps(message) + "\n" for message in messages))
    sink = io.StringIO()
    serve_stream(SpireMcpServer(session), source, sink)
    return [json.loads(line) for line in sink.getvalue().splitlines() if line]


def test_tool_list_exposes_only_observe_and_step() -> None:
    session = FakeSession()
    responses = _serve([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}], session)
    assert len(responses) == 1
    tools = responses[0]["result"]["tools"]
    assert [tool["name"] for tool in tools] == ["observe", "step"]
    assert [tool.name for tool in TOOLS] == ["observe", "step"]
    assert all(tool["inputSchema"]["type"] == "object" for tool in tools)
    rendered = json.dumps(responses, ensure_ascii=False).lower()
    for forbidden in ("bash", "powershell", "read_file", "write_file", "http", "seed", "spirenet"):
        assert forbidden not in rendered


def test_initialize_and_notification() -> None:
    session = FakeSession()
    responses = _serve(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2026-07-28"},
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        ],
        session,
    )
    assert [response["id"] for response in responses] == [1, 2]
    init = responses[0]["result"]
    assert init["protocolVersion"] == "2026-07-28"
    assert init["capabilities"]["tools"]["listChanged"] is False
    assert "seed" not in json.dumps(init, ensure_ascii=False).lower()


def test_observe_and_step_results_and_failures() -> None:
    session = FakeSession()
    responses = _serve(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "observe", "arguments": {}},
            },
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "step", "arguments": {"action_index": 1}},
            },
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "step", "arguments": {"action_index": 99}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "bash", "arguments": {"command": "dir"}},
            },
        ],
        session,
    )
    results = [response["result"] for response in responses]
    assert results[0]["isError"] is False
    assert "PLAY_CARD Strike" in results[0]["content"][0]["text"]
    assert results[1]["isError"] is False
    assert "APPLIED_ACTION: [1]" in results[1]["content"][0]["text"]
    assert results[2]["isError"] is True
    assert results[3]["isError"] is True
    assert "Only observe and step" in results[3]["content"][0]["text"]
    assert [call[0] for call in session.calls] == ["observe", "step", "step", "bash"]
    assert [call[2] for call in session.calls] == [True, True, False, False]


def test_resources_are_empty() -> None:
    session = FakeSession()
    responses = _serve(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "resources/list"},
            {"jsonrpc": "2.0", "id": 2, "method": "prompts/list"},
        ],
        session,
    )
    assert responses[0]["result"]["resources"] == []
    assert responses[1]["result"]["prompts"] == []


def test_lazy_session_does_not_create_a_game_for_the_probe() -> None:
    created: list[FakeSession] = []

    def factory() -> FakeSession:
        session = FakeSession()
        created.append(session)
        return session

    lazy = LazySpireSession(factory)  # type: ignore[arg-type]
    assert created == []
    lazy.record_tool_call("bad", {}, ok=False, error="unknown")
    assert created == []
    assert lazy.observe().startswith("STATE")
    assert len(created) == 1
    assert created[0].calls == [("bad", {}, False, "unknown")]
    lazy.close()
    assert created[0].closed is True
