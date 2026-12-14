"""Composition root; use cases receive explicit dependencies."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.conf import settings

from core.application.health import CheckHealth
from core.infrastructure.health import PostgresHealthProbe, RedisHealthProbe
from identity.domain.protocols import UserRepository
from market.domain.protocols import (
    ClosingPriceRepository,
    HolidayRepository,
    IndustryRepository,
    InstrumentRepository,
    SecurityTypeRepository,
    SnapshotRepository,
)

if TYPE_CHECKING:
    from market.application.ingest import IngestMarketData, PruneOldSnapshots, ReconcileDailyClosing
    from market.domain.calendar import TradingCalendar


def build_health_check() -> CheckHealth:
    database = settings.DATABASES["default"]
    return CheckHealth(
        database=PostgresHealthProbe(
            host=database["HOST"],
            port=int(database["PORT"]),
            dbname=database["NAME"],
            user=database["USER"],
            password=database["PASSWORD"],
        ),
        redis=RedisHealthProbe(settings.REDIS_URL),
        timeout_seconds=settings.HEALTH_TIMEOUT_SECONDS,
    )


@dataclass(frozen=True, slots=True)
class MarketRepositories:
    industries: IndustryRepository
    security_types: SecurityTypeRepository
    instruments: InstrumentRepository
    snapshots: SnapshotRepository
    closings: ClosingPriceRepository
    holidays: HolidayRepository


def build_market_repositories() -> MarketRepositories:
    # ORM imports stay inside composition functions so domain contracts can be
    # imported independently of Django application initialization.
    from market.infrastructure.repositories import (
        DjangoClosingPriceRepository,
        DjangoHolidayRepository,
        DjangoIndustryRepository,
        DjangoInstrumentRepository,
        DjangoSecurityTypeRepository,
        DjangoSnapshotRepository,
    )

    return MarketRepositories(
        industries=DjangoIndustryRepository(),
        security_types=DjangoSecurityTypeRepository(),
        instruments=DjangoInstrumentRepository(),
        snapshots=DjangoSnapshotRepository(),
        closings=DjangoClosingPriceRepository(),
        holidays=DjangoHolidayRepository(),
    )


def build_user_repository() -> UserRepository:
    from identity.infrastructure.repositories import DjangoUserRepository

    return DjangoUserRepository()


def build_calendar() -> "TradingCalendar":
    from datetime import time

    from core.infrastructure.clock import SystemClock
    from market.domain.calendar import TradingCalendar

    return TradingCalendar(
        SystemClock(),
        weekend=settings.TRADING_WEEKEND,
        session_ends={
            code: time.fromisoformat(end) for code, end in settings.TRADING_SESSION_ENDS.items()
        },
    )


def build_ingest() -> "IngestMarketData":
    from pathlib import Path

    from core.infrastructure.clock import SystemClock
    from market.application.ingest import IngestMarketData
    from market.infrastructure.providers.tsetmc import FixtureProvider, TSETMCProvider

    repos = build_market_repositories()
    provider = (
        FixtureProvider(Path(settings.MARKET_FIXTURE_PATH))
        if settings.MARKET_PROVIDER == "fixture"
        else TSETMCProvider(settings.TSETMC_BASE_URL)
    )
    return IngestMarketData(
        provider,
        repos.industries,
        repos.security_types,
        repos.instruments,
        repos.snapshots,
        repos.closings,
        repos.holidays,
        SystemClock(),
        build_calendar(),
    )


def build_reconcile() -> "ReconcileDailyClosing":
    from market.application.ingest import ReconcileDailyClosing

    repos = build_market_repositories()
    return ReconcileDailyClosing(repos.snapshots, repos.closings, repos.holidays, build_calendar())


def build_prune() -> "PruneOldSnapshots":
    from market.application.ingest import PruneOldSnapshots

    return PruneOldSnapshots(
        build_market_repositories().snapshots, build_calendar(), settings.SNAPSHOT_RETENTION_DAYS
    )
