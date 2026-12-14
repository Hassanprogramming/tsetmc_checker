"""In-memory repository implementations for contract and future use-case tests."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime

from core.container import MarketRepositories
from core.domain.errors import EntityConflict, EntityNotFound
from identity.domain.entities import User
from market.domain.entities import (
    DailyClosingPrice,
    Industry,
    Instrument,
    MarketSnapshot,
    SecurityType,
    TradingHoliday,
)
from market.domain.values import DateRange, InstrumentFilters, Page, Pagination


def in_range(day: date, dates: DateRange) -> bool:
    return (dates.start is None or day >= dates.start) and (dates.end is None or day <= dates.end)


@dataclass
class FakeMarketStore:
    industries: dict[str, Industry] = field(default_factory=dict)
    security_types: dict[str, SecurityType] = field(default_factory=dict)
    instruments: dict[str, Instrument] = field(default_factory=dict)
    snapshots: dict[tuple[str, datetime], MarketSnapshot] = field(default_factory=dict)
    closings: dict[tuple[str, date], DailyClosingPrice] = field(default_factory=dict)
    holidays: dict[date, TradingHoliday] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)

    def next_id(self, table: str) -> int:
        value = self.counters.get(table, 0) + 1
        self.counters[table] = value
        return value

    def instrument(self, code: str) -> Instrument:
        try:
            stored = self.instruments[code]
            return replace(
                stored,
                industry=self.industries[stored.industry.code],
                security_type=self.security_types[stored.security_type.code],
            )
        except KeyError as exc:
            raise EntityNotFound("Instrument does not exist") from exc


@dataclass
class FakeIndustryRepository:
    store: FakeMarketStore

    async def upsert(self, items: Sequence[Industry]) -> list[Industry]:
        entries = {item.code: item for item in items}
        for code, item in entries.items():
            old = self.store.industries.get(code)
            self.store.industries[code] = replace(
                item, id=old.id if old else self.store.next_id("industries")
            )
        return [self.store.industries[code] for code in entries]

    async def list_all(self) -> list[Industry]:
        return [self.store.industries[code] for code in sorted(self.store.industries)]


@dataclass
class FakeSecurityTypeRepository:
    store: FakeMarketStore

    async def upsert(self, items: Sequence[SecurityType]) -> list[SecurityType]:
        entries = {item.code: item for item in items}
        for code, item in entries.items():
            old = self.store.security_types.get(code)
            self.store.security_types[code] = replace(
                item, id=old.id if old else self.store.next_id("security_types")
            )
        return [self.store.security_types[code] for code in entries]

    async def list_all(self) -> list[SecurityType]:
        return [self.store.security_types[code] for code in sorted(self.store.security_types)]


@dataclass
class FakeInstrumentRepository:
    store: FakeMarketStore

    async def upsert(self, items: Sequence[Instrument]) -> list[Instrument]:
        entries = {item.ins_code: item for item in items}
        for item in entries.values():
            if item.industry.code not in self.store.industries:
                raise EntityNotFound("Instrument industry does not exist")
            if item.security_type.code not in self.store.security_types:
                raise EntityNotFound("Instrument security type does not exist")
        for code, item in entries.items():
            old = self.store.instruments.get(code)
            self.store.instruments[code] = replace(
                item, id=old.id if old else self.store.next_id("instruments")
            )
        return [self.store.instrument(code) for code in entries]

    async def get(self, instrument_id: int) -> Instrument:
        for code, item in self.store.instruments.items():
            if item.id == instrument_id:
                return self.store.instrument(code)
        raise EntityNotFound("Instrument does not exist")

    async def get_by_ins_code(self, ins_code: str) -> Instrument:
        return self.store.instrument(ins_code)

    async def list_page(self, filters: InstrumentFilters, page: Pagination) -> Page[Instrument]:
        found = [
            item
            for code in self.store.instruments
            if (
                (item := self.store.instrument(code))
                and (filters.industry_code is None or item.industry.code == filters.industry_code)
                and (
                    filters.security_type_code is None
                    or item.security_type.code == filters.security_type_code
                )
                and (filters.is_active is None or item.is_active == filters.is_active)
                and (
                    not filters.search
                    or any(
                        filters.search.lower() in text.lower()
                        for text in (item.symbol, item.name, item.ins_code, item.isin)
                    )
                )
            )
        ]
        found.sort(key=lambda item: (item.symbol, item.id or 0))
        return Page(tuple(found[page.offset : page.offset + page.limit]), len(found))


@dataclass
class FakeSnapshotRepository:
    store: FakeMarketStore

    async def latest_for(self, instrument_ids: Sequence[int]) -> dict[int, MarketSnapshot]:
        found: dict[int, MarketSnapshot] = {}
        for pk in instrument_ids:
            snapshot = await self.latest(pk)
            if snapshot is not None:
                found[pk] = snapshot
        return found

    def refreshed(self, item: MarketSnapshot) -> MarketSnapshot:
        return replace(item, instrument=self.store.instrument(item.instrument.ins_code))

    async def upsert(self, items: Sequence[MarketSnapshot]) -> int:
        entries = {(item.instrument.ins_code, item.bucket_at): item for item in items}
        for code, _ in entries:
            self.store.instrument(code)
        for key, item in entries.items():
            old = self.store.snapshots.get(key)
            self.store.snapshots[key] = replace(
                item, id=old.id if old else self.store.next_id("snapshots")
            )
        return len(entries)

    async def latest(self, instrument_id: int) -> MarketSnapshot | None:
        matches = [
            self.refreshed(item)
            for item in self.store.snapshots.values()
            if self.store.instrument(item.instrument.ins_code).id == instrument_id
        ]
        return max(matches, key=lambda x: (x.fetched_at, x.id or 0)) if matches else None

    async def list_latest(
        self, trade_date: date | None = None, *, active_only: bool = True
    ) -> list[MarketSnapshot]:
        latest: dict[int, MarketSnapshot] = {}
        for stored in self.store.snapshots.values():
            item = self.refreshed(stored)
            if (trade_date is not None and item.trade_date != trade_date) or (
                active_only and not item.instrument.is_active
            ):
                continue
            assert item.instrument.id is not None
            previous = latest.get(item.instrument.id)
            if previous is None or (item.fetched_at, item.id or 0) > (
                previous.fetched_at,
                previous.id or 0,
            ):
                latest[item.instrument.id] = item
        return [latest[key] for key in sorted(latest)]

    async def history(
        self, instrument_id: int, dates: DateRange, page: Pagination
    ) -> Page[MarketSnapshot]:
        matches = [
            self.refreshed(item)
            for item in self.store.snapshots.values()
            if self.store.instrument(item.instrument.ins_code).id == instrument_id
            and in_range(item.trade_date, dates)
        ]
        matches.sort(key=lambda x: (x.fetched_at, x.id or 0), reverse=True)
        return Page(tuple(matches[page.offset : page.offset + page.limit]), len(matches))

    async def prune_before(self, trade_date: date) -> int:
        keys = [key for key, item in self.store.snapshots.items() if item.trade_date < trade_date]
        for key in keys:
            del self.store.snapshots[key]
        return len(keys)


@dataclass
class FakeClosingPriceRepository:
    store: FakeMarketStore

    async def upsert(self, items: Sequence[DailyClosingPrice]) -> int:
        entries = {(item.instrument.ins_code, item.trade_date): item for item in items}
        for code, _ in entries:
            self.store.instrument(code)
        for key, item in entries.items():
            old = self.store.closings.get(key)
            self.store.closings[key] = replace(
                item, id=old.id if old else self.store.next_id("closings")
            )
        return len(entries)

    async def history(
        self, instrument_id: int, dates: DateRange, page: Pagination
    ) -> Page[DailyClosingPrice]:
        matches = [
            replace(item, instrument=self.store.instrument(item.instrument.ins_code))
            for item in self.store.closings.values()
            if self.store.instrument(item.instrument.ins_code).id == instrument_id
            and in_range(item.trade_date, dates)
        ]
        matches.sort(key=lambda x: x.trade_date, reverse=True)
        return Page(tuple(matches[page.offset : page.offset + page.limit]), len(matches))


@dataclass
class FakeHolidayRepository:
    store: FakeMarketStore

    async def upsert(self, items: Sequence[TradingHoliday]) -> list[TradingHoliday]:
        entries = {item.date: item for item in items}
        for day, item in entries.items():
            old = self.store.holidays.get(day)
            self.store.holidays[day] = replace(
                item, id=old.id if old else self.store.next_id("holidays")
            )
        return [self.store.holidays[day] for day in entries]

    async def list_between(self, dates: DateRange) -> list[TradingHoliday]:
        return [
            self.store.holidays[day] for day in sorted(self.store.holidays) if in_range(day, dates)
        ]

    async def is_holiday(self, day: date) -> bool:
        return day in self.store.holidays


def fake_market_repositories() -> MarketRepositories:
    store = FakeMarketStore()
    return MarketRepositories(
        industries=FakeIndustryRepository(store),
        security_types=FakeSecurityTypeRepository(store),
        instruments=FakeInstrumentRepository(store),
        snapshots=FakeSnapshotRepository(store),
        closings=FakeClosingPriceRepository(store),
        holidays=FakeHolidayRepository(store),
    )


@dataclass
class FakeUserRepository:
    users: dict[int, User] = field(default_factory=dict)

    async def create(self, user: User) -> User:
        if any(stored.username == user.username for stored in self.users.values()):
            raise EntityConflict("User username already exists")
        saved = replace(user, id=len(self.users) + 1)
        assert saved.id is not None
        self.users[saved.id] = saved
        return saved

    async def get(self, user_id: int) -> User:
        try:
            return self.users[user_id]
        except KeyError as exc:
            raise EntityNotFound("User does not exist") from exc

    async def get_by_username(self, username: str) -> User:
        for user in self.users.values():
            if user.username == username:
                return user
        raise EntityNotFound("User does not exist")
