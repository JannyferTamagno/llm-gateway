from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from llmgw.auth import authenticate
from llmgw.cache import TTLCache, cache_key, is_cacheable
from llmgw.config import ApiKeyConfig, Settings
from llmgw.costs import estimate_cost_usd
from llmgw.metrics import Metrics
from llmgw.providers import AnthropicProvider, OpenAIProvider, Provider
from llmgw.ratelimit import SlidingWindowRateLimiter
from llmgw.router import Router, RoutingError, UnknownRouteError
from llmgw.schemas import (
    ChatRequest,
    ChatResponse,
    Choice,
    GatewayInfo,
    Message,
    ProviderResult,
    UsageOut,
)

logger = logging.getLogger("llmgw")


def build_providers(settings: Settings, client: httpx.AsyncClient) -> dict[str, Provider]:
    providers: dict[str, Provider] = {}
    if settings.openai_api_key:
        providers["openai"] = OpenAIProvider(
            client, settings.openai_api_key, settings.openai_base_url
        )
    if settings.anthropic_api_key:
        providers["anthropic"] = AnthropicProvider(
            client, settings.anthropic_api_key, settings.anthropic_base_url
        )
    return providers


def create_app(
    settings: Settings | None = None,
    providers: Mapping[str, Provider] | None = None,
) -> FastAPI:
    """App factory. `providers` permite injetar provedores falsos nos testes."""
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client = httpx.AsyncClient(timeout=settings.request_timeout_s)
        try:
            active = providers if providers is not None else build_providers(settings, client)
            app.state.router = Router(
                active,
                settings.routes,
                max_attempts=settings.max_attempts_per_provider,
                backoff_base_s=settings.backoff_base_s,
                breaker_failure_threshold=settings.breaker_failure_threshold,
                breaker_cooldown_s=settings.breaker_cooldown_s,
            )
            yield
        finally:
            await client.aclose()

    app = FastAPI(title="LLM Gateway", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.metrics = Metrics()
    app.state.cache = TTLCache(settings.cache_ttl_s, settings.cache_max_entries)
    app.state.limiter = SlidingWindowRateLimiter()

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        logger.info(
            "request_id=%s method=%s path=%s status=%s duration_ms=%.1f",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - start) * 1000,
        )
        return response

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(app.state.metrics.registry), media_type=CONTENT_TYPE_LATEST)

    @app.post("/v1/chat/completions", response_model=ChatResponse)
    async def chat_completions(
        req: ChatRequest,
        request: Request,
        response: Response,
        key: Annotated[ApiKeyConfig, Depends(authenticate)],
    ) -> ChatResponse:
        state = request.app.state
        metrics: Metrics = state.metrics
        router: Router = state.router

        allowed, retry_after = state.limiter.check(key.tenant, key.rpm)
        if not allowed:
            metrics.rate_limited.labels(tenant=key.tenant).inc()
            raise HTTPException(
                429, "rate limit exceeded", headers={"Retry-After": str(int(retry_after) + 1)}
            )

        # 1) cache (só respostas determinísticas)
        ckey = cache_key(key.tenant, req) if settings.cache_enabled and is_cacheable(req) else None
        if ckey is not None:
            hit = state.cache.get(ckey)
            if hit is not None:
                metrics.cache.labels(result="hit").inc()
                return _build_response(hit, GatewayInfo(cached=True))
            metrics.cache.labels(result="miss").inc()

        # 2) roteamento com retry/fallback
        started = time.perf_counter()
        try:
            result, attempts = await router.complete(req)
        except UnknownRouteError as exc:
            raise HTTPException(400, f"unknown model or route: {exc}") from exc
        except RoutingError as exc:
            metrics.requests.labels(provider="none", model=req.model, status="error").inc()
            raise HTTPException(
                exc.status,
                {"error": str(exc), "attempts": [a.model_dump() for a in exc.attempts]},
            ) from exc
        finally:
            metrics.latency.labels(route=req.model).observe(time.perf_counter() - started)

        # 3) custo e métricas
        cost = estimate_cost_usd(result.model, result.usage)
        cost_usd = cost or 0.0
        metrics.requests.labels(provider=result.provider, model=result.model, status="ok").inc()
        metrics.tokens.labels(provider=result.provider, direction="prompt").inc(
            result.usage.prompt_tokens
        )
        metrics.tokens.labels(provider=result.provider, direction="completion").inc(
            result.usage.completion_tokens
        )
        metrics.cost.labels(tenant=key.tenant).inc(cost_usd)
        if len(attempts) > 1:
            metrics.fallbacks.inc()

        if ckey is not None:
            state.cache.set(ckey, result)

        response.headers["x-gateway-provider"] = result.provider
        response.headers["x-gateway-cost-usd"] = f"{cost_usd:.6f}"
        return _build_response(result, GatewayInfo(cost_usd=cost_usd, attempts=attempts))

    return app


def _build_response(result: ProviderResult, info: GatewayInfo) -> ChatResponse:
    return ChatResponse(
        id=f"gw-{uuid.uuid4().hex[:24]}",
        model=result.model,
        provider=result.provider,
        choices=[
            Choice(
                message=Message(role="assistant", content=result.content),
                finish_reason=result.finish_reason,
            )
        ],
        usage=UsageOut(
            prompt_tokens=result.usage.prompt_tokens,
            completion_tokens=result.usage.completion_tokens,
            total_tokens=result.usage.total_tokens,
        ),
        gateway=info,
    )


def app_factory() -> FastAPI:
    """Entrypoint para `uvicorn llmgw.main:app_factory --factory`."""
    return create_app()
