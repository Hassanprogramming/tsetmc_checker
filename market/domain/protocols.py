"""Async persistence contracts; inputs and outputs are domain values only."""

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Protocol

from market.domain.entities import (
    DailyClosingPrice,
    Industry,
    Instrument,
    MarketSnapshot,
    MarketWatchRow,
    SecurityType,
    TradingHoliday,
)
from market.domain.rankings import RankingItem, RankingName
from market.domain.values import DateRange, InstrumentFilters, Page, Pagination


class IndustryRepository(Protocol):
    async def upsert(self, items: Sequence[Industry]) -> list[Industry]:
        """Upsert by code, returning persisted entities in input-key order."""

    async def list_all(self) -> list[Industry]:
        """Order by code."""


class SecurityTypeRepository(Protocol):
    async def upsert(self, items: Sequence[SecurityType]) -> list[SecurityType]:
        """Upsert by code, returning persisted entities in input-key order."""

    async def list_all(self) -> list[SecurityType]:
        """Order by code."""


class InstrumentRepository(Protocol):
    async def upsert(self, items: Sequence[Instrument]) -> list[Instrument]:
        """Upsert by ins_code; reference codes must already exist."""

    async def get(self, instrument_id: int) -> Instrument:
        """Raise EntityNotFound for missing IDs."""

    async def get_by_ins_code(self, ins_code: str) -> Instrument:
        """Raise EntityNotFound for missing codes."""

    async def list_page(self, filters: InstrumentFilters, page: Pagination) -> Page[Instrument]:
        """Order by symbol then id; search symbol, name, ins_code and ISIN."""


class SnapshotRepository(Protocol):
    async def latest_for(self, instrument_ids: Sequence[int]) -> dict[int, MarketSnapshot]:
        """Fetch latest quotes for a page of instruments in one query."""

    async def upsert(self, items: Sequence[MarketSnapshot]) -> int:
        """Upsert by (instrument, UTC 30s bucket); return unique keys written.

        Duplicate keys in a batch use their final occurrence. Across calls the
        last write wins. A future ingestion use case serializes its writes.
        """

    async def latest(self, instrument_id: int) -> MarketSnapshot | None:
        """Return the latest observation, or None if no snapshot exists."""

    async def list_latest(
        self, trade_date: date | None = None, *, active_only: bool = True
    ) -> list[MarketSnapshot]:
        """One latest observation per instrument, ordered by instrument ID."""

    async def history(
        self, instrument_id: int, dates: DateRange, page: Pagination
    ) -> Page[MarketSnapshot]:
        """Inclusive trade-date bounds, descending fetched_at and id."""

    async def prune_before(self, trade_date: date) -> int:
        """Delete snapshots with an earlier trade date; return deleted count."""


class ClosingPriceRepository(Protocol):
    async def upsert(self, items: Sequence[DailyClosingPrice]) -> int:
        """Upsert by (instrument, trade_date); return unique keys written."""

    async def history(
        self, instrument_id: int, dates: DateRange, page: Pagination
    ) -> Page[DailyClosingPrice]:
        """Inclusive trade-date bounds, descending trade_date."""


class HolidayRepository(Protocol):
    async def upsert(self, items: Sequence[TradingHoliday]) -> list[TradingHoliday]:
        """Upsert by date; duplicate keys use their final occurrence."""

    async def list_between(self, dates: DateRange) -> list[TradingHoliday]:
        """Inclusive date bounds, ascending date."""

    async def is_holiday(self, day: date) -> bool:
        """Whether the supplied date is a stored holiday."""


class MarketDataProvider(Protocol):
    async def fetch_market_watch(self) -> list[MarketWatchRow]:
        """Fetch validated observations, including instrument classifications."""


class RankingStrategy(Protocol):
    name: RankingName

    async def compute(self, limit: int = 100) -> list[RankingItem]:
        """Query deterministic rankings using one latest snapshot per active instrument."""


class RankingCache(Protocol):
    async def get(self, name: RankingName) -> list[RankingItem] | None:
        """Return a published ranking or None on a miss."""

    async def replace(self, rankings: Mapping[RankingName, Sequence[RankingItem]]) -> None:
        """Atomically publish a complete version of all three rankings."""
