from __future__ import annotations

import asyncio

import pytest

from conftest import FakeClock, FakeProvider, auth_error, bad_request, no_sleep, server_error
from llmgw.router import CircuitBreaker, Router, RoutingError, UnknownRouteError
from llmgw.schemas import ChatRequest, Message

REQ = ChatRequest(messages=[Message(role="user", content="oi")])
ROUTES = {"default": ["a:model-a", "b:model-b"]}


def make_router(providers: dict[str, FakeProvider], **kw: object) -> Router:
    return Router(providers, ROUTES, sleep=no_sleep, **kw)  # type: ignore[arg-type]


def run(coro):  # type: ignore[no-untyped-def]
    return asyncio.run(coro)


def test_uses_first_provider_when_healthy() -> None:
    a, b = FakeProvider("a"), FakeProvider("b")
    result, attempts = run(make_router({"a": a, "b": b}).complete(REQ))
    assert result.provider == "a"
    assert [x.outcome for x in attempts] == ["ok"]
    assert b.calls == 0


def test_retries_same_provider_before_falling_back() -> None:
    a = FakeProvider("a", [server_error(), None])  # falha 1x, depois ok
    b = FakeProvider("b")
    result, attempts = run(make_router({"a": a, "b": b}, max_attempts=2).complete(REQ))
    assert result.provider == "a"
    assert a.calls == 2 and b.calls == 0
    assert [x.outcome for x in attempts] == ["error", "ok"]


def test_falls_back_after_exhausting_retries() -> None:
    a = FakeProvider("a", [server_error(), server_error()])
    b = FakeProvider("b")
    result, attempts = run(make_router({"a": a, "b": b}, max_attempts=2).complete(REQ))
    assert result.provider == "b"
    assert a.calls == 2 and b.calls == 1
    assert len(attempts) == 3


def test_auth_error_falls_back_without_retry() -> None:
    a = FakeProvider("a", [auth_error()])
    b = FakeProvider("b")
    result, _ = run(make_router({"a": a, "b": b}, max_attempts=3).complete(REQ))
    assert result.provider == "b"
    assert a.calls == 1  # 401 não é retryable


def test_client_error_does_not_fall_back() -> None:
    a = FakeProvider("a", [bad_request()])
    b = FakeProvider("b")
    with pytest.raises(RoutingError) as exc:
        run(make_router({"a": a, "b": b}).complete(REQ))
    assert exc.value.status == 400
    assert b.calls == 0


def test_all_providers_failing_raises_with_attempt_history() -> None:
    a = FakeProvider("a", [server_error()] * 2)
    b = FakeProvider("b", [server_error()] * 2)
    with pytest.raises(RoutingError) as exc:
        run(make_router({"a": a, "b": b}, max_attempts=2).complete(REQ))
    assert exc.value.status == 502
    assert len(exc.value.attempts) == 4


def test_unknown_route() -> None:
    with pytest.raises(UnknownRouteError):
        run(make_router({"a": FakeProvider("a")}).complete(REQ.model_copy(update={"model": "x"})))


def test_direct_target_syntax() -> None:
    a = FakeProvider("a")
    req = REQ.model_copy(update={"model": "a:custom-model"})
    result, _ = run(make_router({"a": a}).complete(req))
    assert result.model == "custom-model"


def test_circuit_breaker_opens_and_skips_provider() -> None:
    a = FakeProvider("a", [server_error()] * 10)
    b = FakeProvider("b")
    router = make_router(
        {"a": a, "b": b}, max_attempts=1, breaker_failure_threshold=2, breaker_cooldown_s=30
    )
    run(router.complete(REQ))
    run(router.complete(REQ))  # 2ª falha abre o circuito de "a"
    calls_before = a.calls
    _, attempts = run(router.complete(REQ))
    assert a.calls == calls_before  # "a" foi pulado
    assert attempts[0].outcome == "circuit_open"


def test_circuit_breaker_half_open_after_cooldown() -> None:
    clock = FakeClock()
    cb = CircuitBreaker(failure_threshold=2, cooldown_s=30, clock=clock)
    cb.record_failure()
    cb.record_failure()
    assert not cb.allow()
    clock.advance(31)
    assert cb.allow()  # half-open
    cb.record_success()
    assert cb.allow() and not cb.is_open
