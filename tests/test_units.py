from __future__ import annotations

from conftest import FakeClock
from llmgw.cache import TTLCache, cache_key, is_cacheable
from llmgw.costs import estimate_cost_usd
from llmgw.ratelimit import SlidingWindowRateLimiter
from llmgw.schemas import ChatRequest, Message, ProviderResult, Usage


def _result(text: str = "x") -> ProviderResult:
    return ProviderResult(provider="p", model="m", content=text)


def test_cache_ttl_and_lru_eviction() -> None:
    clock = FakeClock()
    cache = TTLCache(ttl_s=10, max_entries=2, clock=clock)
    cache.set("a", _result("a"))
    cache.set("b", _result("b"))
    assert cache.get("a") is not None  # "a" vira o mais recente
    cache.set("c", _result("c"))  # expulsa "b" (menos recente)
    assert cache.get("b") is None and cache.get("a") and cache.get("c")
    clock.advance(11)
    assert cache.get("a") is None  # expirou


def test_cache_key_isolated_per_tenant() -> None:
    req = ChatRequest(messages=[Message(role="user", content="oi")], temperature=0)
    assert cache_key("acme", req) != cache_key("globex", req)
    assert cache_key("acme", req) == cache_key("acme", req.model_copy())


def test_is_cacheable() -> None:
    msgs = [Message(role="user", content="oi")]
    assert is_cacheable(ChatRequest(messages=msgs, temperature=0))
    assert not is_cacheable(ChatRequest(messages=msgs))
    assert not is_cacheable(ChatRequest(messages=msgs, temperature=0.7))


def test_rate_limiter_window_slides() -> None:
    clock = FakeClock()
    rl = SlidingWindowRateLimiter(clock=clock)
    assert rl.check("k", 2)[0] and rl.check("k", 2)[0]
    allowed, retry_after = rl.check("k", 2)
    assert not allowed and 0 < retry_after <= 60
    clock.advance(61)
    assert rl.check("k", 2)[0]


def test_rate_limiter_isolated_per_key() -> None:
    rl = SlidingWindowRateLimiter(clock=FakeClock())
    assert rl.check("a", 1)[0]
    assert not rl.check("a", 1)[0]
    assert rl.check("b", 1)[0]


def test_cost_prefix_match_and_unknown_model() -> None:
    usage = Usage(prompt_tokens=1_000_000, completion_tokens=1_000_000)
    assert estimate_cost_usd("gpt-4o-mini-2024-07-18", usage) == 0.15 + 0.60  # prefixo mais longo
    assert estimate_cost_usd("modelo-desconhecido", usage) is None
