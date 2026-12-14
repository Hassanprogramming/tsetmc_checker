from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from time import perf_counter

from core.domain.clock import Clock
from market.domain.calendar import TradingCalendar
from market.domain.entities import DailyClosingPrice, MarketSnapshot, MarketWatchBatch
from market.domain.protocols import (
    ClosingPriceRepository,
    HolidayRepository,
    IndustryRepository,
    InstrumentRepository,
    MarketDataProvider,
    SecurityTypeRepository,
    SnapshotRepository,
)


def closing_from_snapshot(row: MarketSnapshot) -> DailyClosingPrice:
    return DailyClosingPrice(
        instrument=row.instrument,
        trade_date=row.trade_date,
        open=row.open,
        high=row.high,
        low=row.low,
        last=row.last_price,
        close=row.close_price,
        volume=row.volume,
        value=row.value,
    )


@dataclass(frozen=True)
class IngestResult:
    rows_received: int
    rows_valid: int
    rows_skipped: int
    duration_ms: float
    reason: str = "completed"


class IngestMarketData:
    def __init__(
        self,
        provider: MarketDataProvider,
        industries: IndustryRepository,
        security_types: SecurityTypeRepository,
        instruments: InstrumentRepository,
        snapshots: SnapshotRepository,
        closings: ClosingPriceRepository,
        holidays: HolidayRepository,
        clock: Clock,
        calendar: TradingCalendar,
        after_ingest: Callable[[], Awaitable[object]] | None = None,
    ) -> None:
        self.provider, self.industries, self.security_types = provider, industries, security_types
        self.instruments, self.snapshots, self.closings = instruments, snapshots, closings
        self.holidays, self.clock, self.calendar, self.after_ingest = (
            holidays,
            clock,
            calendar,
            after_ingest,
        )

    async def execute(self) -> IngestResult:
        started = perf_counter()
        now = self.calendar.local_now()
        today = now.date()
        if not self.calendar.is_trading_day(today) or await self.holidays.is_holiday(today):
            return IngestResult(0, 0, 0, (perf_counter() - started) * 1000, "non_trading_day")
        if not self.calendar.is_within_ingest_window(now):
            return IngestResult(0, 0, 0, (perf_counter() - started) * 1000, "outside_window")
        rows = await self.provider.fetch_market_watch()
        valid = [row for row in rows if row.trade_date == today]
        if valid:
            instruments = [row.instrument() for row in valid]
            await self.industries.upsert([row.industry for row in instruments])
            await self.security_types.upsert([row.security_type for row in instruments])
            await self.instruments.upsert(instruments)
            snapshots = [row.snapshot(now) for row in valid]
            await self.snapshots.upsert(snapshots)
            await self.closings.upsert([closing_from_snapshot(row) for row in snapshots])
            if self.after_ingest is not None:
                await self.after_ingest()
        received = rows.received if isinstance(rows, MarketWatchBatch) else len(rows)
        return IngestResult(
            received, len(valid), received - len(valid), (perf_counter() - started) * 1000
        )


class ReconcileDailyClosing:
    def __init__(
        self,
        snapshots: SnapshotRepository,
        closings: ClosingPriceRepository,
        holidays: HolidayRepository,
        calendar: TradingCalendar,
    ) -> None:
        self.snapshots, self.closings, self.holidays, self.calendar = (
            snapshots,
            closings,
            holidays,
            calendar,
        )

    async def execute(self, day: date | None = None) -> int:
        local = self.calendar.local_now()
        day = day or local.date()
        if not self.calendar.is_trading_day(day) or await self.holidays.is_holiday(day):
            return 0
        rows = await self.snapshots.list_latest(day, active_only=False)
        rows = [
            row
            for row in rows
            if day < local.date()
            or self.calendar.is_session_closed(row.instrument.security_type.code, local)
        ]
        return await self.closings.upsert([closing_from_snapshot(row) for row in rows])


class PruneOldSnapshots:
    def __init__(
        self, snapshots: SnapshotRepository, calendar: TradingCalendar, retention_days: int
    ) -> None:
        self.snapshots, self.calendar, self.retention_days = snapshots, calendar, retention_days

    async def execute(self) -> int:
        return await self.snapshots.prune_before(
            self.calendar.local_now().date() - timedelta(days=self.retention_days)
        )
