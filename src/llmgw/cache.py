from __future__ import annotations

import hashlib
import time
from collections import OrderedDict
from collections.abc import Callable

from llmgw.schemas import ChatRequest, ProviderResult


def cache_key(tenant: str, req: ChatRequest) -> str:
    """Chave determinística: tenant + request normalizado (tenants nunca compartilham cache)."""
    raw = f"{tenant}\x00{req.model_dump_json()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def is_cacheable(req: ChatRequest) -> bool:
    """Só cacheamos respostas determinísticas (temperature == 0 explícita)."""
    return req.temperature == 0


class TTLCache:
    """Cache LRU com TTL em memória (por processo). Ver ADR-0002 para a evolução com Redis."""

    def __init__(
        self,
        ttl_s: float,
        max_entries: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_s
        self._max = max_entries
        self._clock = clock
        self._data: OrderedDict[str, tuple[float, ProviderResult]] = OrderedDict()

    def get(self, key: str) -> ProviderResult | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires_at, value = item
        if self._clock() >= expires_at:
            del self._data[key]
            return None
        self._data.move_to_end(key)
        return value

    def set(self, key: str, value: ProviderResult) -> None:
        self._data[key] = (self._clock() + self._ttl, value)
        self._data.move_to_end(key)
        while len(self._data) > self._max:
            self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)
