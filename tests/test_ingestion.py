import json
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from django.conf import settings
from redis.asyncio import Redis

from core.domain.errors import ProviderError, TransientProviderError
from market.application.ingest import IngestMarketData, PruneOldSnapshots, ReconcileDailyClosing
from market.domain.calendar import TEHRAN, TradingCalendar
from market.domain.entities import MarketWatchBatch, MarketWatchRow, TradingHoliday
from market.domain.values import DateRange, Pagination
from market.infrastructure.lock import RedisLock
from market.infrastructure.providers.tsetmc import (
    FixtureProvider,
    TSETMCProvider,
    parse_market_watch,
)
from tests.fakes import fake_market_repositories

FIXTURE = Path(__file__).parent / "fixtures/market_watch.json"


@dataclass
class FixedClock:
    instant: datetime = datetime(2026, 12, 14, 10, tzinfo=TEHRAN)

    def now(self) -> datetime:
        return self.instant


@dataclass
class StaticProvider:
    rows: list[MarketWatchRow]

    async def fetch_market_watch(self) -> list[MarketWatchRow]:
        return self.rows


def test_wire_fixture_partial_bad_rows_and_exact_money() -> None:
    payload = json.loads(FIXTURE.read_text())
    payload["marketwatch"].extend(
        [{"insCode": "broken"}, None, {**payload["marketwatch"][0], "qTotTran5J": -1}]
    )
    rows = parse_market_watch(json.dumps(payload))
    assert len(rows) == 2
    assert rows[0].open == Decimal("100.25")
    assert rows[0].industry_name == "فلزات اساسی"


@pytest.mark.parametrize(
    "payload", ["", "{}", "null", '{"marketwatch":[]}', '{"marketwatch":[{}]}']
)
def test_unusable_payload_is_domain_error(payload: str) -> None:
    with pytest.raises(ProviderError):
        parse_market_watch(payload)


async def test_fixture_provider() -> None:
    assert len(await FixtureProvider(FIXTURE).fetch_market_watch()) == 2


@pytest.mark.parametrize(
    "status,attempts,exception", [(503, 2, TransientProviderError), (400, 1, ProviderError)]
)
async def test_http_retry_classification(
    status: int, attempts: int, exception: type[ProviderError]
) -> None:
    calls = 0

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(exception):
            await TSETMCProvider(attempts=2)._get(client, "/test")
    assert calls == attempts


async def test_network_failure_retried_and_successful_live_shape() -> None:
    wire = json.loads(FIXTURE.read_text())
    calls: dict[str, int] = {}

    async def respond(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls[path] = calls.get(path, 0) + 1
        if "GetMarketWatch" in path:
            if calls[path] == 1:
                raise httpx.ConnectError("offline")
            return httpx.Response(200, json={"marketwatch": wire["marketwatch"]})
        if "GetStaticData" in path:
            return httpx.Response(200, json={"staticData": wire["staticData"]})
        return httpx.Response(200, json={"marketOverview": {"marketActivityDEven": 20261214}})

    rows = await TSETMCProvider(transport=httpx.MockTransport(respond)).fetch_market_watch()
    assert len(rows) == 2
    assert calls["/api/ClosingPrice/GetMarketWatch"] == 2


def test_calendar_weekends_holidays_window_and_groups() -> None:
    clock = FixedClock()
    calendar = TradingCalendar(clock)
    today = clock.now().date()
    assert calendar.is_trading_day(today)
    assert not calendar.is_trading_day(today, {today})
    assert not calendar.is_trading_day(today.replace(day=17))
    assert not calendar.is_trading_day(today.replace(day=18))
    assert calendar.is_trading_day(today.replace(day=19))
    for hour, minute, expected in [(8, 54, False), (8, 55, True), (18, 5, True), (18, 6, False)]:
        assert (
            calendar.is_within_ingest_window(clock.now().replace(hour=hour, minute=minute))
            is expected
        )
    noon = clock.now().replace(hour=12, minute=30)
    assert calendar.is_session_closed("300", noon)
    assert not calendar.is_session_closed("305", noon)
    assert calendar.is_session_closed("305", noon.replace(hour=18))
    assert calendar.session_end("unknown") == time(12, 30)


async def test_ingest_idempotent_stale_guard_partial_rows_and_hook() -> None:
    repos, clock = fake_market_repositories(), FixedClock()
    wire = json.loads(FIXTURE.read_text())
    wire["marketwatch"].append({})
    rows = parse_market_watch(json.dumps(wire))
    rows = MarketWatchBatch(
        [*rows, replace(rows[0], trade_date=clock.now().date() - timedelta(days=1))], received=4
    )
    hook = AsyncMock()
    ingest = IngestMarketData(
        StaticProvider(rows),
        repos.industries,
        repos.security_types,
        repos.instruments,
        repos.snapshots,
        repos.closings,
        repos.holidays,
        clock,
        TradingCalendar(clock),
        hook,
    )
    first = await ingest.execute()
    assert first.rows_valid == 2 and first.rows_skipped == 2 and first.rows_received == 4
    await ingest.execute()
    latest = await repos.snapshots.list_latest()
    assert len(latest) == 2 and hook.await_count == 2
    pk = latest[0].instrument.id
    assert pk is not None
    assert (await repos.snapshots.history(pk, DateRange(), Pagination())).total == 1
    assert (await repos.closings.history(pk, DateRange(), Pagination())).total == 1
    ingest.provider = StaticProvider(
        [replace(rows[0], trade_date=clock.now().date() - timedelta(days=1))]
    )
    assert (await ingest.execute()).rows_valid == 0
    assert hook.await_count == 2
    await repos.holidays.upsert([TradingHoliday(date=clock.now().date())])
    assert (await ingest.execute()).reason == "non_trading_day"


async def test_outside_window_reconciliation_and_retention() -> None:
    repos, clock = fake_market_repositories(), FixedClock()
    calendar = TradingCalendar(clock)
    ingest = IngestMarketData(
        FixtureProvider(FIXTURE),
        repos.industries,
        repos.security_types,
        repos.instruments,
        repos.snapshots,
        repos.closings,
        repos.holidays,
        clock,
        calendar,
    )
    await ingest.execute()
    assert (
        await ReconcileDailyClosing(
            repos.snapshots, repos.closings, repos.holidays, calendar
        ).execute()
        == 0
    )
    clock.instant = clock.instant.replace(hour=18, minute=10)
    assert (await ingest.execute()).reason == "outside_window"
    assert (
        await ReconcileDailyClosing(
            repos.snapshots, repos.closings, repos.holidays, calendar
        ).execute()
        == 2
    )
    clock.instant += timedelta(days=8)
    assert await PruneOldSnapshots(repos.snapshots, calendar, 7).execute() == 2


@pytest.mark.integration
async def test_redis_lock_owner_safe_release() -> None:
    async with Redis.from_url(settings.REDIS_URL) as client:
        key = "tests:market:lock"
        await client.delete(key)
        first, second = RedisLock(client, key), RedisLock(client, key)
        try:
            assert await first.acquire()
            assert not await second.acquire()
            assert not await second.release()
            assert await first.release()
            assert await second.acquire()
        finally:
            await second.release()
