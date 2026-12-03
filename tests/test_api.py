from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from conftest import FakeProvider, server_error
from llmgw.config import ApiKeyConfig, Settings
from llmgw.main import create_app

AUTH = {"Authorization": "Bearer sk-gw-test"}
BODY = {"messages": [{"role": "user", "content": "oi"}]}


def make_client(
    providers: dict[str, FakeProvider], rpm: int = 100, **overrides: object
) -> TestClient:
    settings = Settings(
        api_keys={"sk-gw-test": ApiKeyConfig(tenant="acme", rpm=rpm)},
        routes={"default": ["a:gpt-4o-mini", "b:gpt-4o-mini"]},
        backoff_base_s=0.0,
        **overrides,  # type: ignore[arg-type]
    )
    return TestClient(create_app(settings, providers))  # type: ignore[arg-type]


@pytest.fixture
def client() -> Iterator[TestClient]:
    with make_client({"a": FakeProvider("a"), "b": FakeProvider("b")}) as c:
        yield c


def test_requires_auth(client: TestClient) -> None:
    assert client.post("/v1/chat/completions", json=BODY).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.post("/v1/chat/completions", json=BODY, headers=bad).status_code == 401


def test_happy_path_returns_openai_like_payload_and_cost(client: TestClient) -> None:
    r = client.post("/v1/chat/completions", json=BODY, headers=AUTH)
    assert r.status_code == 200
    data = r.json()
    assert data["choices"][0]["message"]["content"] == "resposta de a"
    assert data["usage"] == {"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500}
    # gpt-4o-mini: 1000 * 0.15/1M + 500 * 0.60/1M = 0.00045
    assert data["gateway"]["cost_usd"] == pytest.approx(0.00045)
    assert r.headers["x-gateway-provider"] == "a"
    assert "x-request-id" in r.headers


def test_fallback_is_reported(client: TestClient) -> None:
    a = FakeProvider("a", [server_error()] * 2)
    with make_client({"a": a, "b": FakeProvider("b")}) as c:
        r = c.post("/v1/chat/completions", json=BODY, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["provider"] == "b"
    assert [x["outcome"] for x in r.json()["gateway"]["attempts"]] == ["error", "error", "ok"]


def test_cache_hit_only_for_temperature_zero() -> None:
    a = FakeProvider("a")
    with make_client({"a": a, "b": FakeProvider("b")}) as c:
        body = {**BODY, "temperature": 0}
        first = c.post("/v1/chat/completions", json=body, headers=AUTH).json()
        second = c.post("/v1/chat/completions", json=body, headers=AUTH).json()
        assert first["gateway"]["cached"] is False
        assert second["gateway"]["cached"] is True
        assert a.calls == 1

        # sem temperature=0 não há cache
        c.post("/v1/chat/completions", json=BODY, headers=AUTH)
        c.post("/v1/chat/completions", json=BODY, headers=AUTH)
        assert a.calls == 3


def test_rate_limit() -> None:
    with make_client({"a": FakeProvider("a")}, rpm=2) as c:
        codes = [
            c.post("/v1/chat/completions", json=BODY, headers=AUTH).status_code for _ in range(3)
        ]
        assert codes == [200, 200, 429]
        r = c.post("/v1/chat/completions", json=BODY, headers=AUTH)
        assert int(r.headers["retry-after"]) >= 1


def test_unknown_model_is_400(client: TestClient) -> None:
    r = client.post("/v1/chat/completions", json={**BODY, "model": "nope"}, headers=AUTH)
    assert r.status_code == 400


def test_all_providers_down_is_502_with_attempts() -> None:
    a = FakeProvider("a", [server_error()] * 2)
    b = FakeProvider("b", [server_error()] * 2)
    with make_client({"a": a, "b": b}) as c:
        r = c.post("/v1/chat/completions", json=BODY, headers=AUTH)
    assert r.status_code == 502
    assert len(r.json()["detail"]["attempts"]) == 4


def test_metrics_endpoint(client: TestClient) -> None:
    client.post("/v1/chat/completions", json=BODY, headers=AUTH)
    text = client.get("/metrics").text
    assert 'llmgw_requests_total{model="gpt-4o-mini",provider="a",status="ok"} 1.0' in text
    assert 'llmgw_cost_usd_total{tenant="acme"}' in text


def test_healthz(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
