from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.test import AsyncClient
from redis.asyncio import Redis

from core.application.health import CheckHealth
from core.container import build_authentication, build_market_repositories
from core.domain.errors import ServiceUnavailable
from identity.models import User
from tests.market_data import DAY, INDUSTRY, SECURITY_TYPE, closing, instrument, snapshot
from tests.test_health import Probe

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


@pytest.fixture
async def account() -> AsyncIterator[User]:
    encoded = await sync_to_async(make_password, thread_sensitive=False)("test-password")
    user = await User.objects.acreate(username="investor", password=encoded)
    try:
        yield user
    finally:
        async with Redis.from_url(settings.REDIS_URL) as client:
            await client.delete(f"active_sid:{user.pk}", f"refresh_jti:{user.pk}")


async def login(client: AsyncClient) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        data={"username": "investor", "password": "test-password"},
        content_type="application/json",
    )
    assert response.status_code == 200, response.content
    assert response["Cache-Control"] == "no-store"
    payload: dict[str, str] = response.json()
    assert set(payload) == {"access", "refresh"}
    return payload


async def test_login_single_session_refresh_reuse_logout(
    async_client: AsyncClient, account: User
) -> None:
    failed = await async_client.post(
        "/api/v1/auth/login",
        data={"username": "investor", "password": "wrong"},
        content_type="application/json",
    )
    assert failed.status_code == 401 and failed.json()["error"]["code"] == "unauthorized"
    first = await login(async_client)
    header = {"Authorization": f"Bearer {first['access']}"}
    me = await async_client.get("/api/v1/auth/me", headers=header)
    assert me.status_code == 200 and me.json()["id"] == account.pk
    second = await login(async_client)
    assert (await async_client.get("/api/v1/auth/me", headers=header)).status_code == 401
    response = await async_client.post(
        "/api/v1/auth/refresh", data={"refresh": second["refresh"]}, content_type="application/json"
    )
    assert response.status_code == 200
    rotated = response.json()
    replay = await async_client.post(
        "/api/v1/auth/refresh", data={"refresh": second["refresh"]}, content_type="application/json"
    )
    assert replay.status_code == 401
    header = {"Authorization": f"Bearer {rotated['access']}"}
    assert (await async_client.post("/api/v1/auth/logout", headers=header)).status_code == 204
    assert (await async_client.get("/api/v1/auth/me", headers=header)).status_code == 401
    assert (
        await async_client.post(
            "/api/v1/auth/refresh",
            data={"refresh": rotated["refresh"]},
            content_type="application/json",
        )
    ).status_code == 401


@pytest.mark.parametrize(
    "path",
    [
        "/auth/me",
        "/market/instruments",
        "/market/instruments/1/latest",
        "/market/instruments/1/history",
        "/market/industries",
        "/market/security-types",
        "/market/rankings/top-value-symbols",
        "/market/rankings/top-value-industries",
        "/market/rankings/top-volatility",
    ],
)
async def test_every_market_endpoint_requires_auth(async_client: AsyncClient, path: str) -> None:
    response = await async_client.get("/api/v1" + path)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_expired_tampered_wrong_type_and_disabled_account(
    async_client: AsyncClient, account: User
) -> None:
    pair = await login(async_client)
    service = build_authentication()
    claims = service.tokens.decode(pair["access"], "access")
    expired = service.tokens.encode(replace(claims, iat=claims.iat - 1000, exp=claims.iat - 1))
    for token in (expired, pair["access"][:-10] + "tampered00", pair["refresh"]):
        response = await async_client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 401
    await User.objects.filter(pk=account.pk).aupdate(is_active=False)
    assert (
        await async_client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {pair['access']}"}
        )
    ).status_code == 401


async def test_session_outage_is_503_and_never_authenticates(
    async_client: AsyncClient, account: User
) -> None:
    pair = await login(async_client)
    with patch(
        "identity.infrastructure.sessions.RedisSessionStore.matches",
        new=AsyncMock(side_effect=ServiceUnavailable()),
    ):
        response = await async_client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {pair['access']}"}
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"


async def test_filters_pagination_latest_daily_history_and_rankings(
    async_client: AsyncClient, account: User
) -> None:
    repos = build_market_repositories()
    await repos.industries.upsert([INDUSTRY])
    await repos.security_types.upsert([SECURITY_TYPE])
    items = await repos.instruments.upsert(
        [instrument("1001", symbol="Alpha"), instrument("1002", symbol="Beta")]
    )
    await repos.snapshots.upsert([snapshot(item) for item in items])
    await repos.closings.upsert(
        [closing(items[0], DAY), closing(items[0], DAY - timedelta(days=1))]
    )
    pair = await login(async_client)
    headers = {"Authorization": f"Bearer {pair['access']}", "X-Request-ID": "ui-test"}
    response = await async_client.get(
        "/api/v1/market/instruments?industry=01&security_type=300&page=2&page_size=1",
        headers=headers,
    )
    assert response.status_code == 200, response.content
    assert response["X-Request-ID"] == "ui-test"
    data = response.json()
    assert set(data) == {"items", "total", "page", "page_size"}
    assert data["total"] == 2 and data["items"][0]["symbol"] == "Beta"
    assert data["items"][0]["industry"] == {"code": "01", "name": INDUSTRY.name}
    assert data["items"][0]["open"] == "100.1250"
    assert "trade_count" in data["items"][0]
    searched = await async_client.get("/api/v1/market/instruments?search=alpha", headers=headers)
    assert searched.json()["total"] == 1
    pk = items[0].id
    assert (
        await async_client.get(f"/api/v1/market/instruments/{pk}/latest", headers=headers)
    ).status_code == 200
    history = await async_client.get(
        f"/api/v1/market/instruments/{pk}/history?date_from={DAY}&date_to={DAY}&page_size=1",
        headers=headers,
    )
    assert history.status_code == 200 and history.json()["total"] == 1
    assert history.json()["items"][0]["trade_date"] == str(DAY)
    for path in ("industries", "security-types"):
        assert (
            await async_client.get(f"/api/v1/market/{path}", headers=headers)
        ).status_code == 200
    async with Redis.from_url(settings.REDIS_URL) as client:
        await client.delete("rankings:current")
    for name in ("top-value-symbols", "top-value-industries", "top-volatility"):
        first = await async_client.get(f"/api/v1/market/rankings/{name}?limit=1", headers=headers)
        second = await async_client.get(f"/api/v1/market/rankings/{name}?limit=1", headers=headers)
        assert first.status_code == 200, first.content
        assert first.json() == second.json() and len(first.json()) == 1


async def test_validation_not_found_unexpected_and_health(
    async_client: AsyncClient, account: User
) -> None:
    pair = await login(async_client)
    headers = {"Authorization": f"Bearer {pair['access']}"}
    for url in ("/market/instruments?page_size=101", "/market/rankings/top-volatility?limit=0"):
        response = await async_client.get("/api/v1" + url, headers=headers)
        assert (
            response.status_code == 422 and response.json()["error"]["code"] == "validation_error"
        )
    missing = await async_client.get("/api/v1/market/instruments/99999/latest", headers=headers)
    assert missing.status_code == 404
    with patch(
        "market.api.router.build_market_queries", side_effect=RuntimeError("never-expose-me")
    ):
        failure = await async_client.get("/api/v1/market/industries", headers=headers)
    assert failure.status_code == 500 and b"never-expose-me" not in failure.content
    with patch("api.health.build_health_check", return_value=CheckHealth(Probe(False), Probe(), 1)):
        assert (await async_client.get("/api/v1/health")).status_code == 503
    assert (await async_client.get("/api/v1/health")).status_code == 200
