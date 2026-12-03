from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Histogram


class Metrics:
    """Métricas Prometheus em registry próprio (permite várias apps/instâncias nos testes)."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.requests = Counter(
            "llmgw_requests_total",
            "Requisições de completion",
            ["provider", "model", "status"],
            registry=self.registry,
        )
        self.latency = Histogram(
            "llmgw_provider_latency_seconds",
            "Latência total da chamada (inclui retries e fallbacks)",
            ["route"],
            buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 30),
            registry=self.registry,
        )
        self.tokens = Counter(
            "llmgw_tokens_total",
            "Tokens consumidos",
            ["provider", "direction"],
            registry=self.registry,
        )
        self.cost = Counter(
            "llmgw_cost_usd_total",
            "Custo estimado em USD por tenant",
            ["tenant"],
            registry=self.registry,
        )
        self.cache = Counter(
            "llmgw_cache_total", "Cache hits/misses", ["result"], registry=self.registry
        )
        self.fallbacks = Counter(
            "llmgw_fallbacks_total",
            "Requisições atendidas por um destino que não era o preferido",
            registry=self.registry,
        )
        self.rate_limited = Counter(
            "llmgw_rate_limited_total", "Requisições barradas", ["tenant"], registry=self.registry
        )
