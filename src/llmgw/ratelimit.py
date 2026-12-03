from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable


class SlidingWindowRateLimiter:
    """Rate limit por chave com janela deslizante de 60s (em memória, por processo)."""

    WINDOW_S = 60.0

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int) -> tuple[bool, float]:
        """Retorna (permitido, retry_after_s). Registra o hit só quando permitido."""
        now = self._clock()
        hits = self._hits[key]
        while hits and now - hits[0] >= self.WINDOW_S:
            hits.popleft()
        if len(hits) >= limit:
            return False, self.WINDOW_S - (now - hits[0])
        hits.append(now)
        return True, 0.0
