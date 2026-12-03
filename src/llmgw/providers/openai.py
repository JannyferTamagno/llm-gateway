from __future__ import annotations

from typing import Any

import httpx

from llmgw.providers.base import ProviderError, classify_status, error_detail, rejects_temperature
from llmgw.schemas import ChatRequest, ProviderResult, Usage


class OpenAIProvider:
    name = "openai"

    def __init__(self, client: httpx.AsyncClient, api_key: str, base_url: str) -> None:
        self._client = client
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        return await self._client.post(
            f"{self._base_url}/chat/completions",
            json=payload,
            headers={"Authorization": f"Bearer {self._api_key}"},
        )

    async def complete(self, model: str, req: ChatRequest) -> ProviderResult:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [m.model_dump() for m in req.messages],
            "max_tokens": req.max_tokens,
        }
        if req.temperature is not None:
            payload["temperature"] = req.temperature

        try:
            resp = await self._post(payload)
            if "temperature" in payload and rejects_temperature(resp):
                payload.pop("temperature")  # modelo não aceita: repete sem o parâmetro
                resp = await self._post(payload)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ProviderError(
                f"openai: {type(exc).__name__}", retryable=True, fallback=True
            ) from exc

        if resp.status_code >= 400:
            retryable, fallback = classify_status(resp.status_code)
            raise ProviderError(
                f"openai: HTTP {resp.status_code}: {error_detail(resp)}",
                retryable=retryable,
                fallback=fallback,
                status=resp.status_code,
            )

        data = resp.json()
        choice = data["choices"][0]
        usage = data.get("usage", {})
        return ProviderResult(
            provider=self.name,
            model=data.get("model", model),
            content=choice["message"].get("content") or "",
            finish_reason=choice.get("finish_reason") or "stop",
            usage=Usage(
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
            ),
        )