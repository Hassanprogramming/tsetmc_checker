"""Valid immutable samples; no Django dependency."""

from datetime import UTC, date, datetime
from decimal import Decimal

from market.domain.entities import (
    DailyClosingPrice,
    Industry,
    Instrument,
    MarketSnapshot,
    SecurityType,
)

DAY = date(2026, 12, 14)
INSTANT = datetime(2026, 12, 14, 8, 0, 1, tzinfo=UTC)
INDUSTRY = Industry(code="01", name="Basic metals")
SECURITY_TYPE = SecurityType(code="300", name="Equity")


def instrument(code: str = "1001", *, symbol: str = "فولاد") -> Instrument:
    return Instrument(
        ins_code=code,
        isin="IRO1FOLD0009",
        symbol=symbol,
        name="Steel Company",
        industry=INDUSTRY,
        security_type=SECURITY_TYPE,
    )


def snapshot(item: Instrument, fetched_at: datetime = INSTANT) -> MarketSnapshot:
    return MarketSnapshot(
        instrument=item,
        trade_date=fetched_at.date(),
        fetched_at=fetched_at,
        open=Decimal("100.1250"),
        high=Decimal("120.75"),
        low=Decimal("90.5"),
        last_price=Decimal("115.25"),
        close_price=Decimal("110.5"),
        yesterday_close=Decimal("100"),
        volume=1_000_000_000,
        value=Decimal("110500000000"),
        trade_count=1000,
    )


def closing(item: Instrument, day: date = DAY) -> DailyClosingPrice:
    return DailyClosingPrice(
        instrument=item,
        trade_date=day,
        open=Decimal("100.1250"),
        high=Decimal("120.75"),
        low=Decimal("90.5"),
        last=Decimal("115.25"),
        close=Decimal("110.5"),
        volume=1_000_000_000,
        value=Decimal("110500000000"),
    )
