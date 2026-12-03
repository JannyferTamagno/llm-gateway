from __future__ import annotations

from typing import Any

import httpx

from llmgw.providers.base import ProviderError, classify_status, error_detail, rejects_temperature
from llmgw.schemas import ChatRequest, ProviderResult, Usage

_STOP_REASON_MAP = {"end_turn": "stop", "max_tokens": "length", "stop_sequence": "stop"}


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, client: httpx.AsyncClient, api_key: str, base_url: str) -> None:
        self._client = client
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        return await self._client.post(
            f"{self._base_url}/v1/messages",
            json=payload,
            headers={"x-api-key": self._api_key, "anthropic-version": "2023-06-01"},
        )

    async def complete(self, model: str, req: ChatRequest) -> ProviderResult:
        # A API da Anthropic recebe o system prompt fora da lista de mensagens.
        system = "\n".join(m.content for m in req.messages if m.role == "system")
        messages = [m.model_dump() for m in req.messages if m.role != "system"]

        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": req.max_tokens,
        }
        if system:
            payload["system"] = system
        if req.temperature is not None:
            payload["temperature"] = req.temperature

        try:
            resp = await self._post(payload)
            if "temperature" in payload and rejects_temperature(resp):
                payload.pop("temperature")  # modelo não aceita: repete sem o parâmetro
                resp = await self._post(payload)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ProviderError(
                f"anthropic: {type(exc).__name__}", retryable=True, fallback=True
            ) from exc

        if resp.status_code >= 400:
            retryable, fallback = classify_status(resp.status_code)
            raise ProviderError(
                f"anthropic: HTTP {resp.status_code}: {error_detail(resp)}",
                retryable=retryable,
                fallback=fallback,
                status=resp.status_code,
            )

        data = resp.json()
        text = "".join(
            b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"
        )
        usage = data.get("usage", {})
        return ProviderResult(
            provider=self.name,
            model=data.get("model", model),
            content=text,
            finish_reason=_STOP_REASON_MAP.get(data.get("stop_reason") or "", "stop"),
            usage=Usage(
                prompt_tokens=usage.get("input_tokens", 0),
                completion_tokens=usage.get("output_tokens", 0),
            ),
        )