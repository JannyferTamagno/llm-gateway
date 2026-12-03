from __future__ import annotations

from llmgw.schemas import Usage

# USD por 1M de tokens: (entrada, saída).
# ATENÇÃO: valores de referência. Confira a tabela oficial de cada provedor antes de usar
# o custo para cobrança. Modelos sem entrada aqui têm custo 0 (e são contados como "unpriced").
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-sonnet": (3.00, 15.00),
    "claude-haiku": (1.00, 5.00),
}


def _lookup(model: str) -> tuple[float, float] | None:
    """Casa por prefixo mais longo (ex.: 'gpt-4o-mini-2024-07-18' -> 'gpt-4o-mini')."""
    matches = [p for p in PRICES_PER_MTOK if model.startswith(p)]
    if not matches:
        return None
    return PRICES_PER_MTOK[max(matches, key=len)]


def estimate_cost_usd(model: str, usage: Usage) -> float | None:
    """Custo estimado em USD, ou None se o modelo não tem preço cadastrado."""
    price = _lookup(model)
    if price is None:
        return None
    in_price, out_price = price
    return (usage.prompt_tokens * in_price + usage.completion_tokens * out_price) / 1_000_000
