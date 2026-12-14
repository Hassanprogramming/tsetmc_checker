"""Composition root; use cases receive explicit dependencies."""

from dataclasses import dataclass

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
