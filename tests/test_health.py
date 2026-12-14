import asyncio
from dataclasses import dataclass
from unittest.mock import patch

import pytest
from django.test import AsyncClient

from core.application.health import CheckHealth
from core.domain.health import HealthReport


@dataclass
class Probe:
    available: bool = True

    async def check(self) -> bool:
        return self.available


class FailingProbe:
    async def check(self) -> bool:
        raise ConnectionError("secret-database-password")


class StalledProbe:
    async def check(self) -> bool:
        await asyncio.Event().wait()
        return True


@pytest.mark.parametrize("database,redis", [(True, True), (False, True), (True, False)])
async def test_health_reports_readiness(database: bool, redis: bool) -> None:
    report = await CheckHealth(Probe(database), Probe(redis), 1).execute()
    assert report == HealthReport(database, redis)
    assert report.ready is (database and redis)


async def test_dependency_exception_is_unready() -> None:
    report = await CheckHealth(FailingProbe(), Probe(), 1).execute()
    assert report == HealthReport(database=False, redis=True)


async def test_dependency_timeout_does_not_hide_healthy_dependency() -> None:
    report = await asyncio.wait_for(CheckHealth(StalledProbe(), Probe(), 0.01).execute(), 1)
    assert report == HealthReport(database=False, redis=True)


async def test_probes_run_concurrently() -> None:
    entered: set[str] = set()
    rendezvous = asyncio.Event()

    @dataclass
    class RendezvousProbe:
        name: str

        async def check(self) -> bool:
            entered.add(self.name)
            if len(entered) == 2:
                rendezvous.set()
            await rendezvous.wait()
            return True

    report = await CheckHealth(RendezvousProbe("db"), RendezvousProbe("redis"), 0.5).execute()
    assert report.ready


async def test_cancellation_propagates() -> None:
    task = asyncio.create_task(CheckHealth(StalledProbe(), StalledProbe(), 10).execute())
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.parametrize(
    "database,redis,status", [(True, True, 200), (False, True, 503), (True, False, 503)]
)
async def test_public_health_endpoint(
    async_client: AsyncClient, database: bool, redis: bool, status: int
) -> None:
    with patch(
        "api.health.build_health_check", return_value=CheckHealth(Probe(database), Probe(redis), 1)
    ):
        response = await async_client.get(
            "/api/v1/health", headers={"X-Request-ID": "health-test-1"}
        )
    assert response.status_code == status
    assert response.json() == {
        "status": "ok" if status == 200 else "degraded",
        "alive": True,
        "ready": status == 200,
        "checks": {"database": "ok" if database else "error", "redis": "ok" if redis else "error"},
    }
    assert response["X-Request-ID"] == "health-test-1"


async def test_failure_does_not_expose_exception(async_client: AsyncClient) -> None:
    with patch(
        "api.health.build_health_check", return_value=CheckHealth(FailingProbe(), Probe(), 1)
    ):
        response = await async_client.get("/api/v1/health")
    assert response.status_code == 503
    assert b"secret-database-password" not in response.content
