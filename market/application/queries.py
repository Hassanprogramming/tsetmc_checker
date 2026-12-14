from dataclasses import dataclass

from core.domain.errors import EntityNotFound
from market.domain.entities import (
    DailyClosingPrice,
    Industry,
    Instrument,
    MarketSnapshot,
    SecurityType,
)
from market.domain.protocols import (
    ClosingPriceRepository,
    IndustryRepository,
    InstrumentRepository,
    SecurityTypeRepository,
    SnapshotRepository,
)
from market.domain.values import DateRange, InstrumentFilters, Page, Pagination


@dataclass(frozen=True, slots=True)
class InstrumentView:
    instrument: Instrument
    snapshot: MarketSnapshot | None


class MarketQueries:
    def __init__(
        self,
        instruments: InstrumentRepository,
        snapshots: SnapshotRepository,
        closings: ClosingPriceRepository,
        industries: IndustryRepository,
        security_types: SecurityTypeRepository,
    ) -> None:
        self.instruments, self.snapshots, self.closings = instruments, snapshots, closings
        self.industries, self.security_types = industries, security_types

    async def list_instruments(
        self, filters: InstrumentFilters, page: Pagination
    ) -> Page[InstrumentView]:
        instruments = await self.instruments.list_page(filters, page)
        ids = [item.id for item in instruments.items if item.id is not None]
        quotes = await self.snapshots.latest_for(ids)
        return Page(
            tuple(InstrumentView(item, quotes.get(item.id or 0)) for item in instruments.items),
            instruments.total,
        )

    async def latest(self, instrument_id: int) -> InstrumentView:
        instrument = await self.instruments.get(instrument_id)
        snapshot = await self.snapshots.latest(instrument_id)
        if snapshot is None:
            raise EntityNotFound("No market observation exists for this instrument")
        return InstrumentView(instrument, snapshot)

    async def history(
        self, instrument_id: int, dates: DateRange, page: Pagination
    ) -> Page[DailyClosingPrice]:
        await self.instruments.get(instrument_id)
        return await self.closings.history(instrument_id, dates, page)

    async def list_industries(self) -> list[Industry]:
        return await self.industries.list_all()

    async def list_security_types(self) -> list[SecurityType]:
        return await self.security_types.list_all()
