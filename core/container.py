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
    RankingCache,
    RankingStrategy,
    SecurityTypeRepository,
    SnapshotRepository,
)

if TYPE_CHECKING:
    from identity.application.auth import Authentication
    from market.application.ingest import IngestMarketData, PruneOldSnapshots, ReconcileDailyClosing
    from market.application.queries import MarketQueries
    from market.application.rankings import ComputeRankings, GetRankings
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
        build_compute_rankings().execute,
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


def ranking_dependencies() -> tuple[list["RankingStrategy"], "RankingCache"]:
    from market.infrastructure.cache import RedisRankingCache
    from market.infrastructure.rankings import TopValueIndustries, TopValueSymbols, TopVolatility

    return [TopValueSymbols(), TopValueIndustries(), TopVolatility()], RedisRankingCache(
        settings.REDIS_URL, ttl=settings.RANKING_CACHE_TTL
    )


def build_compute_rankings() -> "ComputeRankings":
    from market.application.rankings import ComputeRankings

    return ComputeRankings(*ranking_dependencies())


def build_get_rankings() -> "GetRankings":
    from market.application.rankings import GetRankings

    return GetRankings(*ranking_dependencies())


def build_authentication() -> "Authentication":
    from core.infrastructure.clock import SystemClock
    from identity.application.auth import Authentication
    from identity.infrastructure.passwords import DjangoPasswordVerifier
    from identity.infrastructure.sessions import RedisSessionStore
    from identity.infrastructure.tokens import JWTCodec

    clock = SystemClock()
    return Authentication(
        build_user_repository(),
        DjangoPasswordVerifier(),
        JWTCodec(settings.JWT_SECRET_KEY or settings.SECRET_KEY, clock),
        RedisSessionStore(settings.REDIS_URL),
        clock,
        settings.JWT_ACCESS_TTL_SECONDS,
        settings.JWT_REFRESH_TTL_SECONDS,
    )


def build_market_queries() -> "MarketQueries":
    from market.application.queries import MarketQueries

    repos = build_market_repositories()
    return MarketQueries(
        repos.instruments, repos.snapshots, repos.closings, repos.industries, repos.security_types
    )
