from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable, Mapping

from llmgw.providers.base import Provider, ProviderError
from llmgw.schemas import Attempt, ChatRequest, ProviderResult


class CircuitBreaker:
    """Circuit breaker simples por provedor.

    closed -> (N falhas consecutivas) -> open -> (cooldown) -> half-open (1 tentativa)
    """

    def __init__(
        self,
        failure_threshold: int,
        cooldown_s: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._threshold = failure_threshold
        self._cooldown = cooldown_s
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None

    def allow(self) -> bool:
        if self._opened_at is None:
            return True
        if self._clock() - self._opened_at >= self._cooldown:
            return True  # half-open: deixa passar uma tentativa
        return False

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self._threshold:
            self._opened_at = self._clock()

    @property
    def is_open(self) -> bool:
        return self._opened_at is not None and not self.allow()


class RoutingError(Exception):
    """Falha em todos os destinos da rota (ou erro não recuperável do cliente)."""

    def __init__(self, message: str, attempts: list[Attempt], status: int = 502) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.status = status


class UnknownRouteError(Exception):
    pass


class Router:
    """Resolve alias -> destinos e executa com retry, fallback e circuit breaker."""

    def __init__(
        self,
        providers: Mapping[str, Provider],
        routes: Mapping[str, list[str]],
        *,
        max_attempts: int = 2,
        backoff_base_s: float = 0.3,
        breaker_failure_threshold: int = 5,
        breaker_cooldown_s: float = 30.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._providers = providers
        self._routes = routes
        self._max_attempts = max_attempts
        self._backoff = backoff_base_s
        self._sleep = sleep
        self._breakers = {
            name: CircuitBreaker(breaker_failure_threshold, breaker_cooldown_s, clock)
            for name in providers
        }

    def resolve(self, model: str) -> list[str]:
        """'default' -> rota configurada; 'provedor:modelo' -> destino direto."""
        if model in self._routes:
            return self._routes[model]
        if ":" in model and model.split(":", 1)[0] in self._providers:
            return [model]
        raise UnknownRouteError(model)

    async def complete(self, req: ChatRequest) -> tuple[ProviderResult, list[Attempt]]:
        attempts: list[Attempt] = []

        for target in self.resolve(req.model):
            provider_name, _, model = target.partition(":")
            provider = self._providers.get(provider_name)
            if provider is None:
                attempts.append(Attempt(target=target, outcome="error", detail="not configured"))
                continue

            breaker = self._breakers[provider_name]
            if not breaker.allow():
                attempts.append(Attempt(target=target, outcome="circuit_open"))
                continue

            for n in range(self._max_attempts):
                try:
                    result = await provider.complete(model, req)
                except ProviderError as exc:
                    attempts.append(Attempt(target=target, outcome="error", detail=str(exc)))
                    if not exc.fallback and not exc.retryable:
                        # Erro do cliente (ex.: 400): não adianta insistir nem trocar de provedor.
                        raise RoutingError(str(exc), attempts, status=exc.status or 400) from exc
                    if exc.retryable and n < self._max_attempts - 1:
                        await self._sleep(self._backoff * 2**n + random.uniform(0, self._backoff))
                        continue
                    breaker.record_failure()
                    break
                else:
                    breaker.record_success()
                    attempts.append(Attempt(target=target, outcome="ok"))
                    return result, attempts

        raise RoutingError("all providers failed", attempts)
