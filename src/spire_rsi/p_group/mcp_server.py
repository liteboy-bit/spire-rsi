"""Minimal stdio MCP server for the restricted P-group Spire interface.

The server exposes exactly two tools: ``observe`` and ``step``. It intentionally
implements only the small MCP surface needed by a game controller, and it never
forwards a seed, split label, file path, or SpireNet probability/value.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol, TextIO

SERVER_NAME = "spire-p-group"
SERVER_VERSION = "1.0.0"
DEFAULT_PROTOCOL_VERSION = "2025-06-18"


class ActionError(ValueError):
    """Raised when the controller submits an action that cannot be applied."""


class GameSession(Protocol):
    def observe(self) -> str: ...

    def step(self, action_index: int) -> str: ...

    def record_tool_call(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        ok: bool,
        error: str | None,
    ) -> None: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]

    def as_mcp(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


TOOLS = (
    ToolSpec(
        name="observe",
        description=(
            "Return the current public Slay the Spire 2 state and all legal action "
            "indices. Call this before choosing an action when needed."
        ),
        input_schema={
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="step",
        description=(
            "Apply one legal action_index from the current public observation and "
            "return the next observation. Repeat until the run is terminal."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "action_index": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Zero-based index from the current ACTIONS list.",
                }
            },
            "required": ["action_index"],
            "additionalProperties": False,
        },
    ),
)


def _jsonrpc_result(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _jsonrpc_error(
    request_id: Any, code: int, message: str, data: Any | None = None
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _text_result(text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


class SpireMcpServer:
    """MCP JSON-RPC handler around a game session."""

    def __init__(self, session: GameSession) -> None:
        self.session = session

    def _call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name == "observe":
            try:
                text = self.session.observe()
            except Exception as exc:  # noqa: BLE001 - convert tool failures to text
                self.session.record_tool_call(
                    name, arguments, ok=False, error=f"{type(exc).__name__}: {exc}"
                )
                return _text_result("The game could not be observed.", is_error=True)
            self.session.record_tool_call(name, arguments, ok=True, error=None)
            return _text_result(text)

        if name == "step":
            raw_index = arguments.get("action_index")
            if isinstance(raw_index, bool) or not isinstance(raw_index, int):
                error = "action_index must be an integer from the current ACTIONS list."
                self.session.record_tool_call(name, arguments, ok=False, error=error)
                return _text_result(error, is_error=True)
            try:
                text = self.session.step(raw_index)
            except ActionError as exc:
                self.session.record_tool_call(
                    name, arguments, ok=False, error=str(exc)
                )
                return _text_result(str(exc), is_error=True)
            except Exception as exc:  # noqa: BLE001 - convert tool failures to text
                self.session.record_tool_call(
                    name, arguments, ok=False, error=f"{type(exc).__name__}: {exc}"
                )
                return _text_result("The game could not apply that action.", is_error=True)
            self.session.record_tool_call(name, arguments, ok=True, error=None)
            return _text_result(text)

        error = f"Unknown tool {name!r}. Only observe and step are available."
        self.session.record_tool_call(name, arguments, ok=False, error=error)
        return _text_result(error, is_error=True)

    def handle(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict):
            return _jsonrpc_error(None, -32600, "Invalid Request")
        request_id = message.get("id")
        method = message.get("method")
        if not isinstance(method, str):
            if "id" in message:
                return _jsonrpc_error(request_id, -32600, "Invalid Request")
            return None

        params = message.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return _jsonrpc_error(request_id, -32602, "Invalid params")

        # Notifications have no id and must not receive a response.
        if method.startswith("notifications/") or "id" not in message:
            return None

        if method == "initialize":
            protocol = params.get("protocolVersion")
            if not isinstance(protocol, str) or not protocol:
                protocol = DEFAULT_PROTOCOL_VERSION
            return _jsonrpc_result(
                request_id,
                {
                    "protocolVersion": protocol,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                    "instructions": (
                        "Restricted Slay the Spire 2 interface. Only observe and step are "
                        "available. Use only the public state and legal ACTIONS returned "
                        "by these tools, and continue until the run is terminal."
                    ),
                },
            )

        if method == "ping":
            return _jsonrpc_result(request_id, {})

        if method == "tools/list":
            return _jsonrpc_result(
                request_id, {"tools": [tool.as_mcp() for tool in TOOLS]}
            )

        if method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments")
            if arguments is None:
                arguments = {}
            if not isinstance(name, str) or not isinstance(arguments, dict):
                return _jsonrpc_error(request_id, -32602, "Invalid params")
            return _jsonrpc_result(request_id, self._call_tool(name, arguments))

        if method == "resources/list":
            return _jsonrpc_result(request_id, {"resources": []})
        if method == "resources/templates/list":
            return _jsonrpc_result(request_id, {"resourceTemplates": []})
        if method == "prompts/list":
            return _jsonrpc_result(request_id, {"prompts": []})

        if method == "shutdown":
            return _jsonrpc_result(request_id, {})

        return _jsonrpc_error(request_id, -32601, f"Method not found: {method}")


def _responses_for_message(
    server: SpireMcpServer, message: Any
) -> list[dict[str, Any]]:
    if isinstance(message, list):
        responses: list[dict[str, Any]] = []
        for item in message:
            response = server.handle(item)
            if response is not None:
                responses.append(response)
        return responses
    response = server.handle(message)
    return [response] if response is not None else []


def serve_stream(
    server: SpireMcpServer,
    source: Iterable[str] | TextIO,
    sink: TextIO,
) -> int:
    """Serve newline-delimited JSON-RPC until input ends or exit is requested."""

    for line in source:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            response = _jsonrpc_error(None, -32700, f"Parse error: {exc.msg}")
            sink.write(json.dumps(response, ensure_ascii=False) + "\n")
            sink.flush()
            continue
        for response in _responses_for_message(server, message):
            sink.write(json.dumps(response, ensure_ascii=False) + "\n")
            sink.flush()
        if isinstance(message, dict) and message.get("method") == "exit":
            return 0
    return 0


def serve_stdio(session: GameSession) -> int:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        return serve_stream(SpireMcpServer(session), sys.stdin, sys.stdout)
    finally:
        session.close()
