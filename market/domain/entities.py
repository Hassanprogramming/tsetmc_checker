"""Immutable market data. Monetary values never pass through floats."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from core.domain.errors import DomainValidationError
from market.domain.values import (
    snapshot_bucket,
    validate_count,
    validate_date,
    validate_decimal,
    validate_id,
    validate_prices,
    validate_text,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Industry:
    code: str
    name: str
    id: int | None = None

    def __post_init__(self) -> None:
        validate_id(self.id)
        validate_text(self.code, "industry code", 32)
        validate_text(self.name, "industry name", 255)


@dataclass(frozen=True, slots=True, kw_only=True)
class SecurityType:
    code: str
    name: str
    id: int | None = None

    def __post_init__(self) -> None:
        validate_id(self.id)
        validate_text(self.code, "security type code", 32)
        validate_text(self.name, "security type name", 255)


@dataclass(frozen=True, slots=True, kw_only=True)
class Instrument:
    ins_code: str
    symbol: str
    name: str
    industry: Industry
    security_type: SecurityType
    isin: str = ""
    is_active: bool = True
    id: int | None = None

    def __post_init__(self) -> None:
        validate_id(self.id)
        validate_text(self.ins_code, "ins_code", 20)
        if not self.ins_code.isascii() or not self.ins_code.isdecimal():
            raise DomainValidationError("ins_code must contain ASCII digits only")
        validate_text(self.isin, "isin", 12, blank=True)
        validate_text(self.symbol, "symbol", 128)
        validate_text(self.name, "instrument name", 512)
        if type(self.is_active) is not bool:
            raise DomainValidationError("is_active must be a bool")


@dataclass(frozen=True, slots=True, kw_only=True)
class MarketSnapshot:
    instrument: Instrument
    trade_date: date
    fetched_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    last_price: Decimal
    close_price: Decimal
    yesterday_close: Decimal
    volume: int
    value: Decimal
    trade_count: int
    id: int | None = None

    def __post_init__(self) -> None:
        validate_id(self.id)
        validate_date(self.trade_date)
        snapshot_bucket(self.fetched_at)
        validate_prices(
            self.open,
            self.high,
            self.low,
            last_price=self.last_price,
            close_price=self.close_price,
            yesterday_close=self.yesterday_close,
        )
        validate_count(self.volume, "volume")
        validate_count(self.trade_count, "trade_count")
        validate_decimal(self.value, "value", 30, 0)

    @property
    def bucket_at(self) -> datetime:
        return snapshot_bucket(self.fetched_at)


@dataclass(frozen=True, slots=True, kw_only=True)
class DailyClosingPrice:
    instrument: Instrument
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    last: Decimal
    close: Decimal
    volume: int
    value: Decimal
    id: int | None = None

    def __post_init__(self) -> None:
        validate_id(self.id)
        validate_date(self.trade_date)
        validate_prices(self.open, self.high, self.low, last=self.last, close=self.close)
        validate_count(self.volume, "volume")
        validate_decimal(self.value, "value", 30, 0)


@dataclass(frozen=True, slots=True, kw_only=True)
class TradingHoliday:
    date: date
    description: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        validate_id(self.id)
        validate_date(self.date)
        validate_text(self.description, "holiday description", 512, blank=True)


# A provider observation contains its instrument and reference data. IDs may be
# absent before persistence; adapters must not expose ORM objects to providers.
type MarketWatchRow = MarketSnapshot


@dataclass(frozen=True, slots=True, kw_only=True)
class RankingEntry:
    subject: Instrument | Industry
    score: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.score, Decimal) or not self.score.is_finite() or self.score < 0:
            raise DomainValidationError("ranking score must be a finite nonnegative Decimal")
