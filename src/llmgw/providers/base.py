from __future__ import annotations

from typing import Protocol

import httpx

from llmgw.schemas import ChatRequest, ProviderResult


class ProviderError(Exception):
    """Erro de provedor classificado.

    retryable: vale tentar de novo no mesmo provedor (429, 5xx, timeout).
    fallback:  vale tentar o próximo provedor da rota (inclui 401/403 por chave quebrada).
    Erros 4xx do cliente (ex.: 400) não são retryable nem fallback: falhariam em qualquer lugar.
    """

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        fallback: bool = False,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.fallback = fallback
        self.status = status


def error_detail(resp: httpx.Response, limit: int = 300) -> str:
    """Trecho da mensagem de erro devolvida pelo provedor (sem credenciais), para diagnóstico."""
    try:
        data = resp.json()
        err = data.get("error", data) if isinstance(data, dict) else data
        text = err.get("message", str(err)) if isinstance(err, dict) else str(err)
    except ValueError:
        text = resp.text
    return text.strip()[:limit]


def classify_status(status: int) -> tuple[bool, bool]:
    """Retorna (retryable, fallback) para um status HTTP de erro."""
    if status == 429 or status >= 500:
        return True, True
    if status in (401, 403):
        return False, True
    return False, False


class Provider(Protocol):
    name: str

    async def complete(self, model: str, req: ChatRequest) -> ProviderResult: ...


def rejects_temperature(resp: httpx.Response) -> bool:
    """True se o provedor devolveu 400 reclamando do parâmetro `temperature`.

    Alguns modelos (ex.: raciocínio, ou versões novas) não aceitam `temperature`;
    nesse caso o provider repete a chamada sem o parâmetro.
    """
    return resp.status_code == 400 and "temperature" in error_detail(resp, limit=1000).lower()