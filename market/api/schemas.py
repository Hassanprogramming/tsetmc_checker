from datetime import date
from decimal import Decimal

from ninja import Schema
from pydantic import Field

from market.application.queries import InstrumentView
from market.domain.entities import Industry, SecurityType


class Classification(Schema):
    code: str
    name: str

    @classmethod
    def from_entity(cls, item: Industry | SecurityType) -> "Classification":
        return cls(code=item.code, name=item.name)


class InstrumentSchema(Schema):
    id: int
    symbol: str
    name: str
    industry: Classification
    security_type: Classification
    yesterday_close: Decimal | None
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    last_price: Decimal | None
    close_price: Decimal | None
    volume: int | None
    value: Decimal | None
    trade_count: int | None

    @classmethod
    def from_view(cls, view: InstrumentView) -> "InstrumentSchema":
        item, quote = view.instrument, view.snapshot
        assert item.id is not None
        return cls(
            id=item.id,
            symbol=item.symbol,
            name=item.name,
            industry=Classification.from_entity(item.industry),
            security_type=Classification.from_entity(item.security_type),
            yesterday_close=quote.yesterday_close if quote else None,
            open=quote.open if quote else None,
            high=quote.high if quote else None,
            low=quote.low if quote else None,
            last_price=quote.last_price if quote else None,
            close_price=quote.close_price if quote else None,
            volume=quote.volume if quote else None,
            value=quote.value if quote else None,
            trade_count=quote.trade_count if quote else None,
        )


class InstrumentPage(Schema):
    items: list[InstrumentSchema]
    total: int
    page: int
    page_size: int


class PageQuery(Schema):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=100)


class InstrumentQuery(PageQuery):
    industry: str | None = Field(default=None, max_length=32)
    security_type: str | None = Field(default=None, max_length=32)
    search: str = Field(default="", max_length=512)


class HistoryQuery(PageQuery):
    date_from: date | None = None
    date_to: date | None = None


class ClosingSchema(Schema):
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    last: Decimal
    close: Decimal
    volume: int
    value: Decimal


class ClosingPage(Schema):
    items: list[ClosingSchema]
    total: int
    page: int
    page_size: int


class SymbolValueSchema(Schema):
    id: int
    symbol: str
    name: str
    industry: Classification
    security_type: Classification
    value: Decimal


class IndustryValueSchema(Schema):
    name: str
    value: Decimal


class VolatilitySchema(Schema):
    id: int
    symbol: str
    name: str
    volatility: Decimal
