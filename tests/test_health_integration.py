import pytest
from django.test import AsyncClient

from core.container import build_health_check

pytestmark = pytest.mark.integration


async def test_real_postgres_and_redis() -> None:
    report = await build_health_check().execute()
    assert report.database, "PostgreSQL must be reachable using POSTGRES_*"
    assert report.redis, "Redis must be reachable using REDIS_URL"
    assert report.ready


async def test_real_readiness_endpoint(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["ready"] is True
