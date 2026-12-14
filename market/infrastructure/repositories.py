"""Async Django adapters. All evaluated querysets cross the async ORM boundary."""

from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal

from django.db.models import Q, QuerySet

from core.domain.errors import EntityNotFound
from market import models
from market.domain import entities
from market.domain.values import DateRange, InstrumentFilters, Page, Pagination

BATCH_SIZE = 500
PRICE_FIELDS = ["open", "high", "low", "volume", "value"]
INSTRUMENT_RELATIONS = ("industry", "security_type")
SNAPSHOT_RELATIONS = ("instrument__industry", "instrument__security_type")


def unique_by[T, K](items: Sequence[T], key: Callable[[T], K]) -> list[T]:
    """Last value per key wins, preserving the first occurrence's key order."""
    return list({key(item): item for item in items}.values())


def to_industry(model: models.Industry) -> entities.Industry:
    return entities.Industry(id=model.pk, code=model.code, name=model.name)


def to_security_type(model: models.SecurityType) -> entities.SecurityType:
    return entities.SecurityType(id=model.pk, code=model.code, name=model.name)


def to_instrument(model: models.Instrument) -> entities.Instrument:
    return entities.Instrument(
        id=model.pk,
        ins_code=model.ins_code,
        isin=model.isin,
        symbol=model.symbol,
        name=model.name,
        industry=to_industry(model.industry),
        security_type=to_security_type(model.security_type),
        is_active=model.is_active,
    )


def to_snapshot(model: models.MarketSnapshot) -> entities.MarketSnapshot:
    return entities.MarketSnapshot(
        id=model.pk,
        instrument=to_instrument(model.instrument),
        trade_date=model.trade_date,
        fetched_at=model.fetched_at,
        open=model.open,
        high=model.high,
        low=model.low,
        last_price=model.last_price,
        close_price=model.close_price,
        yesterday_close=model.yesterday_close,
        volume=model.volume,
        value=model.value,
        trade_count=model.trade_count,
    )


def to_closing(model: models.DailyClosingPrice) -> entities.DailyClosingPrice:
    return entities.DailyClosingPrice(
        id=model.pk,
        instrument=to_instrument(model.instrument),
        trade_date=model.trade_date,
        open=model.open,
        high=model.high,
        low=model.low,
        last=model.last,
        close=model.close,
        volume=model.volume,
        value=model.value,
    )


def to_holiday(model: models.TradingHoliday) -> entities.TradingHoliday:
    return entities.TradingHoliday(id=model.pk, date=model.date, description=model.description)


def price_values(
    item: entities.MarketSnapshot | entities.DailyClosingPrice,
) -> dict[str, Decimal | int]:
    return {
        "open": item.open,
        "high": item.high,
        "low": item.low,
        "volume": item.volume,
        "value": item.value,
    }


class DjangoIndustryRepository:
    async def upsert(self, items: Sequence[entities.Industry]) -> list[entities.Industry]:
        rows = [
            models.Industry(code=item.code, name=item.name)
            for item in unique_by(items, lambda x: x.code)
        ]
        saved = await models.Industry.objects.abulk_create(
            rows,
            update_conflicts=True,
            update_fields=["name"],
            unique_fields=["code"],
            batch_size=BATCH_SIZE,
        )
        return [to_industry(row) for row in saved]

    async def list_all(self) -> list[entities.Industry]:
        return [to_industry(row) async for row in models.Industry.objects.order_by("code")]


class DjangoSecurityTypeRepository:
    async def upsert(self, items: Sequence[entities.SecurityType]) -> list[entities.SecurityType]:
        rows = [
            models.SecurityType(code=item.code, name=item.name)
            for item in unique_by(items, lambda x: x.code)
        ]
        saved = await models.SecurityType.objects.abulk_create(
            rows,
            update_conflicts=True,
            update_fields=["name"],
            unique_fields=["code"],
            batch_size=BATCH_SIZE,
        )
        return [to_security_type(row) for row in saved]

    async def list_all(self) -> list[entities.SecurityType]:
        return [to_security_type(row) async for row in models.SecurityType.objects.order_by("code")]


class DjangoInstrumentRepository:
    @staticmethod
    def _queryset() -> QuerySet[models.Instrument]:
        return models.Instrument.objects.select_related(*INSTRUMENT_RELATIONS)

    async def upsert(self, items: Sequence[entities.Instrument]) -> list[entities.Instrument]:
        entries = unique_by(items, lambda x: x.ins_code)
        if not entries:
            return []
        industries = {
            code: pk
            async for code, pk in models.Industry.objects.filter(
                code__in={item.industry.code for item in entries}
            ).values_list("code", "pk")
        }
        security_types = {
            code: pk
            async for code, pk in models.SecurityType.objects.filter(
                code__in={item.security_type.code for item in entries}
            ).values_list("code", "pk")
        }
        if any(item.industry.code not in industries for item in entries):
            raise EntityNotFound("Instrument industry does not exist")
        if any(item.security_type.code not in security_types for item in entries):
            raise EntityNotFound("Instrument security type does not exist")
        await models.Instrument.objects.abulk_create(
            [
                models.Instrument(
                    ins_code=item.ins_code,
                    isin=item.isin,
                    symbol=item.symbol,
                    name=item.name,
                    industry_id=industries[item.industry.code],
                    security_type_id=security_types[item.security_type.code],
                    is_active=item.is_active,
                )
                for item in entries
            ],
            update_conflicts=True,
            update_fields=["isin", "symbol", "name", "industry", "security_type", "is_active"],
            unique_fields=["ins_code"],
            batch_size=BATCH_SIZE,
        )
        persisted = {
            row.ins_code: to_instrument(row)
            async for row in self._queryset().filter(
                ins_code__in=[item.ins_code for item in entries]
            )
        }
        return [persisted[item.ins_code] for item in entries]

    async def get(self, instrument_id: int) -> entities.Instrument:
        try:
            return to_instrument(await self._queryset().aget(pk=instrument_id))
        except models.Instrument.DoesNotExist as exc:
            raise EntityNotFound("Instrument does not exist") from exc

    async def get_by_ins_code(self, ins_code: str) -> entities.Instrument:
        try:
            return to_instrument(await self._queryset().aget(ins_code=ins_code))
        except models.Instrument.DoesNotExist as exc:
            raise EntityNotFound("Instrument does not exist") from exc

    async def list_page(
        self, filters: InstrumentFilters, page: Pagination
    ) -> Page[entities.Instrument]:
        query = self._queryset()
        if filters.industry_code is not None:
            query = query.filter(industry__code=filters.industry_code)
        if filters.security_type_code is not None:
            query = query.filter(security_type__code=filters.security_type_code)
        if filters.is_active is not None:
            query = query.filter(is_active=filters.is_active)
        if filters.search:
            query = query.filter(
                Q(symbol__icontains=filters.search)
                | Q(name__icontains=filters.search)
                | Q(ins_code__icontains=filters.search)
                | Q(isin__icontains=filters.search)
            )
        total = await query.acount()
        rows = query.order_by("symbol", "id")[page.offset : page.offset + page.limit]
        return Page(items=tuple([to_instrument(row) async for row in rows]), total=total)


async def instrument_ids(instruments: Sequence[entities.Instrument]) -> dict[str, int]:
    codes = {instrument.ins_code for instrument in instruments}
    found = {
        code: pk
        async for code, pk in models.Instrument.objects.filter(ins_code__in=codes).values_list(
            "ins_code", "pk"
        )
    }
    if codes - found.keys():
        raise EntityNotFound("Observation instrument does not exist")
    return found


def snapshot_dates(
    query: QuerySet[models.MarketSnapshot], dates: DateRange
) -> QuerySet[models.MarketSnapshot]:
    if dates.start is not None:
        query = query.filter(trade_date__gte=dates.start)
    if dates.end is not None:
        query = query.filter(trade_date__lte=dates.end)
    return query


class DjangoSnapshotRepository:
    async def latest_for(self, instrument_ids: Sequence[int]) -> dict[int, entities.MarketSnapshot]:
        rows = (
            self._queryset()
            .filter(instrument_id__in=instrument_ids)
            .order_by("instrument_id", "-fetched_at", "-id")
            .distinct("instrument_id")
        )
        return {row.instrument_id: to_snapshot(row) async for row in rows}

    @staticmethod
    def _queryset() -> QuerySet[models.MarketSnapshot]:
        return models.MarketSnapshot.objects.select_related(*SNAPSHOT_RELATIONS)

    async def upsert(self, items: Sequence[entities.MarketSnapshot]) -> int:
        entries = unique_by(items, lambda x: (x.instrument.ins_code, x.bucket_at))
        if not entries:
            return 0
        ids = await instrument_ids([item.instrument for item in entries])
        await models.MarketSnapshot.objects.abulk_create(
            [
                models.MarketSnapshot(
                    instrument_id=ids[item.instrument.ins_code],
                    trade_date=item.trade_date,
                    fetched_at=item.fetched_at,
                    last_price=item.last_price,
                    close_price=item.close_price,
                    yesterday_close=item.yesterday_close,
                    trade_count=item.trade_count,
                    **price_values(item),
                )
                for item in entries
            ],
            update_conflicts=True,
            update_fields=[
                *PRICE_FIELDS,
                "trade_date",
                "fetched_at",
                "last_price",
                "close_price",
                "yesterday_close",
                "trade_count",
            ],
            unique_fields=["instrument", "bucket_at"],
            batch_size=BATCH_SIZE,
        )
        return len(entries)

    async def latest(self, instrument_id: int) -> entities.MarketSnapshot | None:
        row = (
            await self._queryset()
            .filter(instrument_id=instrument_id)
            .order_by("-fetched_at", "-id")
            .afirst()
        )
        return to_snapshot(row) if row is not None else None

    async def list_latest(
        self, trade_date: date | None = None, *, active_only: bool = True
    ) -> list[entities.MarketSnapshot]:
        query = self._queryset()
        if trade_date is not None:
            query = query.filter(trade_date=trade_date)
        if active_only:
            query = query.filter(instrument__is_active=True)
        query = query.order_by("instrument_id", "-fetched_at", "-id").distinct("instrument_id")
        return [to_snapshot(row) async for row in query]

    async def history(
        self, instrument_id: int, dates: DateRange, page: Pagination
    ) -> Page[entities.MarketSnapshot]:
        query = snapshot_dates(self._queryset().filter(instrument_id=instrument_id), dates)
        total = await query.acount()
        rows = query.order_by("-fetched_at", "-id")[page.offset : page.offset + page.limit]
        return Page(items=tuple([to_snapshot(row) async for row in rows]), total=total)

    async def prune_before(self, trade_date: date) -> int:
        deleted, _ = await models.MarketSnapshot.objects.filter(trade_date__lt=trade_date).adelete()
        return deleted


class DjangoClosingPriceRepository:
    async def upsert(self, items: Sequence[entities.DailyClosingPrice]) -> int:
        entries = unique_by(items, lambda x: (x.instrument.ins_code, x.trade_date))
        if not entries:
            return 0
        ids = await instrument_ids([item.instrument for item in entries])
        await models.DailyClosingPrice.objects.abulk_create(
            [
                models.DailyClosingPrice(
                    instrument_id=ids[item.instrument.ins_code],
                    trade_date=item.trade_date,
                    last=item.last,
                    close=item.close,
                    **price_values(item),
                )
                for item in entries
            ],
            update_conflicts=True,
            update_fields=[*PRICE_FIELDS, "last", "close"],
            unique_fields=["instrument", "trade_date"],
            batch_size=BATCH_SIZE,
        )
        return len(entries)

    async def history(
        self, instrument_id: int, dates: DateRange, page: Pagination
    ) -> Page[entities.DailyClosingPrice]:
        query = models.DailyClosingPrice.objects.select_related(*SNAPSHOT_RELATIONS).filter(
            instrument_id=instrument_id
        )
        if dates.start is not None:
            query = query.filter(trade_date__gte=dates.start)
        if dates.end is not None:
            query = query.filter(trade_date__lte=dates.end)
        total = await query.acount()
        rows = query.order_by("-trade_date", "-id")[page.offset : page.offset + page.limit]
        return Page(items=tuple([to_closing(row) async for row in rows]), total=total)


class DjangoHolidayRepository:
    async def upsert(
        self, items: Sequence[entities.TradingHoliday]
    ) -> list[entities.TradingHoliday]:
        saved = await models.TradingHoliday.objects.abulk_create(
            [
                models.TradingHoliday(date=item.date, description=item.description)
                for item in unique_by(items, lambda x: x.date)
            ],
            update_conflicts=True,
            update_fields=["description"],
            unique_fields=["date"],
            batch_size=BATCH_SIZE,
        )
        return [to_holiday(row) for row in saved]

    async def list_between(self, dates: DateRange) -> list[entities.TradingHoliday]:
        query = models.TradingHoliday.objects.all()
        if dates.start is not None:
            query = query.filter(date__gte=dates.start)
        if dates.end is not None:
            query = query.filter(date__lte=dates.end)
        return [to_holiday(row) async for row in query.order_by("date")]

    async def is_holiday(self, day: date) -> bool:
        return await models.TradingHoliday.objects.filter(date=day).aexists()
