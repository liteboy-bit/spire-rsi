"""A very small OpenAI-compatible chat-completions client.

The research loop only needs one synchronous decision at a time, so this client
deliberately avoids a framework dependency. It records token usage and reasoning
tokens, which are part of the RSI cost accounting.
"""

from __future__ import annotations

import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from ..config import LLMConfig

_UNSET = object()


@dataclass(frozen=True)
class LLMUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0


@dataclass(frozen=True)
class LLMResponse:
    text: str
    reasoning: str
    model: str
    finish_reason: str | None
    usage: LLMUsage
    latency_seconds: float


class LLMRequestError(RuntimeError):
    """Raised when the gateway rejects a request or returns an invalid body."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


class OpenAIChatClient:
    """Minimal client for ``{base_url}/chat/completions``.

    ``api_key`` can be passed explicitly for a one-off call; otherwise the
    environment variable named by ``LLMConfig.api_key_env`` is used. No secrets
    are written to logs or response objects.
    """

    def __init__(
        self,
        config: LLMConfig,
        *,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self._api_key = api_key if api_key is not None else os.environ.get(config.api_key_env)
        self._transport = transport

    def _endpoint(self) -> str:
        if not self.config.base_url:
            raise LLMRequestError("llm.base_url is not configured")
        if not self.config.model:
            raise LLMRequestError("llm.model is not configured")
        base = self.config.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def chat(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        reasoning_effort: str | None | object = _UNSET,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        """Send a chat request and return the assistant message and usage."""

        endpoint = self._endpoint()
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": list(messages),
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": self.config.max_tokens if max_tokens is None else max_tokens,
        }
        effort = self.config.reasoning_effort if reasoning_effort is _UNSET else reasoning_effort
        if effort:
            payload["reasoning_effort"] = str(effort)

        headers = {"Content-Type": "application/json", "User-Agent": "spire-rsi/0.1"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        timeout = self.config.timeout_seconds if timeout_seconds is None else timeout_seconds
        started = time.perf_counter()
        try:
            with httpx.Client(
                timeout=httpx.Timeout(timeout),
                transport=self._transport,
            ) as client:
                response = client.post(endpoint, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise LLMRequestError(f"LLM request failed: {exc}") from exc
        elapsed = time.perf_counter() - started

        if response.status_code >= 400:
            body = response.text[:1000]
            raise LLMRequestError(
                f"LLM request returned HTTP {response.status_code}: {body}",
                status_code=response.status_code,
            )

        try:
            data = response.json()
            choice = data["choices"][0]
            message = choice.get("message") or {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMRequestError("LLM response did not contain choices[0].message") from exc

        usage_raw = data.get("usage") or {}
        completion_details = usage_raw.get("completion_tokens_details") or {}
        usage = LLMUsage(
            prompt_tokens=_as_int(usage_raw.get("prompt_tokens")),
            completion_tokens=_as_int(usage_raw.get("completion_tokens")),
            reasoning_tokens=_as_int(completion_details.get("reasoning_tokens")),
            total_tokens=_as_int(usage_raw.get("total_tokens")),
        )
        return LLMResponse(
            text=message.get("content") or "",
            reasoning=message.get("reasoning_content") or "",
            model=str(data.get("model") or self.config.model),
            finish_reason=choice.get("finish_reason"),
            usage=usage,
            latency_seconds=elapsed,
        )


def llm_smoke_test(config: LLMConfig) -> LLMResponse:
    """Make the smallest useful request to verify credentials and routing."""

    client = OpenAIChatClient(config)
    return client.chat(
        [
            {"role": "system", "content": "Reply with exactly OK."},
            {"role": "user", "content": "ping"},
        ],
        max_tokens=32,
        temperature=0.0,
    )
