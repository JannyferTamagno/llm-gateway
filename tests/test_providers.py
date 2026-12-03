from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from llmgw.providers import AnthropicProvider, OpenAIProvider, ProviderError
from llmgw.schemas import ChatRequest, Message

REQ = ChatRequest(
    messages=[
        Message(role="system", content="seja breve"),
        Message(role="user", content="oi"),
    ],
    temperature=0.2,
)


def client_with(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler)


def test_openai_maps_request_and_response() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "gpt-4o-mini",
                "choices": [{"message": {"content": "olá"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3},
            },
        )

    async def go() -> None:
        async with client_with(httpx.MockTransport(handler)) as c:
            p = OpenAIProvider(c, "sk-x", "https://api.test/v1")
            result = await p.complete("gpt-4o-mini", REQ)
        assert result.content == "olá"
        assert result.usage.prompt_tokens == 7 and result.usage.completion_tokens == 3

    asyncio.run(go())
    assert seen["auth"] == "Bearer sk-x"
    assert seen["body"]["messages"][0]["role"] == "system"  # type: ignore[index]


def test_anthropic_moves_system_prompt_and_maps_usage() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "claude-sonnet-5-5",
                "content": [{"type": "text", "text": "olá"}],
                "stop_reason": "max_tokens",
                "usage": {"input_tokens": 11, "output_tokens": 4},
            },
        )

    async def go() -> None:
        async with client_with(httpx.MockTransport(handler)) as c:
            p = AnthropicProvider(c, "sk-ant", "https://api.test")
            result = await p.complete("claude-sonnet-5-5", REQ)
        assert result.content == "olá"
        assert result.finish_reason == "length"
        assert (result.usage.prompt_tokens, result.usage.completion_tokens) == (11, 4)

    asyncio.run(go())
    body = seen["body"]
    assert body["system"] == "seja breve"  # type: ignore[index]
    assert all(m["role"] != "system" for m in body["messages"])  # type: ignore[index]
    assert seen["headers"]["x-api-key"] == "sk-ant"  # type: ignore[index]


@pytest.mark.parametrize(
    ("status", "retryable", "fallback"),
    [
        (429, True, True),
        (500, True, True),
        (503, True, True),
        (401, False, True),
        (400, False, False),
    ],
)
def test_error_classification(status: int, retryable: bool, fallback: bool) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": "x"})

    async def go() -> ProviderError:
        async with client_with(httpx.MockTransport(handler)) as c:
            p = OpenAIProvider(c, "k", "https://api.test/v1")
            with pytest.raises(ProviderError) as exc:
                await p.complete("m", REQ)
            return exc.value

    err = asyncio.run(go())
    assert (err.retryable, err.fallback) == (retryable, fallback)


def test_timeout_is_retryable_and_fallback() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    async def go() -> ProviderError:
        async with client_with(httpx.MockTransport(handler)) as c:
            p = AnthropicProvider(c, "k", "https://api.test")
            with pytest.raises(ProviderError) as exc:
                await p.complete("m", REQ)
            return exc.value

    err = asyncio.run(go())
    assert err.retryable and err.fallback
