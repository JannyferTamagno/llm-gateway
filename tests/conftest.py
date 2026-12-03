from __future__ import annotations

from collections.abc import Callable

from llmgw.providers.base import ProviderError
from llmgw.schemas import ChatRequest, ProviderResult, Usage


class FakeProvider:
    """Provedor falso e programável: cada chamada consome o próximo item de `script`.

    Item pode ser um ProviderError (levantado) ou um ProviderResult/None (sucesso padrão).
    """

    def __init__(self, name: str, script: list[ProviderError | None] | None = None) -> None:
        self.name = name
        self.script = list(script or [])
        self.calls = 0

    async def complete(self, model: str, req: ChatRequest) -> ProviderResult:
        self.calls += 1
        step = self.script.pop(0) if self.script else None
        if isinstance(step, ProviderError):
            raise step
        return ProviderResult(
            provider=self.name,
            model=model,
            content=f"resposta de {self.name}",
            usage=Usage(prompt_tokens=1000, completion_tokens=500),
        )


def server_error() -> ProviderError:
    return ProviderError("HTTP 500", retryable=True, fallback=True, status=500)


def bad_request() -> ProviderError:
    return ProviderError("HTTP 400", retryable=False, fallback=False, status=400)


def auth_error() -> ProviderError:
    return ProviderError("HTTP 401", retryable=False, fallback=True, status=401)


async def no_sleep(_: float) -> None:
    return None


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


ClockFn = Callable[[], float]
