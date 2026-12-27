import json

import httpx
import pytest

from spire_rsi.config import LLMConfig
from spire_rsi.llm.client import LLMRequestError, OpenAIChatClient


def _client(handler, *, config=None):
    cfg = config or LLMConfig(
        base_url="https://example.invalid/v1",
        model="test-model",
        reasoning_effort="xhigh",
        max_tokens=256,
        timeout_seconds=5,
    )
    return OpenAIChatClient(
        cfg,
        api_key="test-key",
        transport=httpx.MockTransport(handler),
    )


def test_chat_sends_reasoning_effort_and_parses_usage() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "returned-model",
                "choices": [
                    {
                        "message": {
                            "content": "OK",
                            "reasoning_content": "thinking",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 4,
                    "total_tokens": 14,
                    "completion_tokens_details": {"reasoning_tokens": 2},
                },
            },
        )

    response = _client(handler).chat([{"role": "user", "content": "ping"}])

    assert seen["url"] == "https://example.invalid/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["reasoning_effort"] == "xhigh"
    assert seen["body"]["model"] == "test-model"
    assert response.text == "OK"
    assert response.reasoning == "thinking"
    assert response.model == "returned-model"
    assert response.usage.reasoning_tokens == 2
    assert response.usage.total_tokens == 14


def test_chat_can_disable_reasoning_effort() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "OK"}}]},
        )

    _client(handler).chat([{"role": "user", "content": "ping"}], reasoning_effort=None)

    assert "reasoning_effort" not in seen["body"]


def test_chat_can_send_no_reasoning_effort() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "OK"}}]},
        )

    _client(handler).chat([{"role": "user", "content": "ping"}], reasoning_effort="none")

    assert seen["body"]["reasoning_effort"] == "none"


def test_chat_raises_on_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="bad credential")

    with pytest.raises(LLMRequestError) as exc:
        _client(handler).chat([{"role": "user", "content": "ping"}])

    assert exc.value.status_code == 401
    assert "401" in str(exc.value)


def test_chat_requires_base_url_and_model() -> None:
    cfg = LLMConfig(base_url=None, model=None)
    with pytest.raises(LLMRequestError):
        OpenAIChatClient(cfg, api_key="x").chat([{"role": "user", "content": "ping"}])
