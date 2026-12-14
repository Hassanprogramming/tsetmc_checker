from typing import Annotated

from django.http import HttpRequest
from ninja import Query, Router
from pydantic import Field

from core.container import build_get_rankings, build_market_queries
from market.api.schemas import (
    Classification,
    ClosingPage,
    ClosingSchema,
    HistoryQuery,
    IndustryValueSchema,
    InstrumentPage,
    InstrumentQuery,
    InstrumentSchema,
    SymbolValueSchema,
    VolatilitySchema,
)
from market.domain.rankings import IndustryValueRanking, SymbolValueRanking, VolatilityRanking
from market.domain.values import DateRange, InstrumentFilters, Pagination

router = Router(tags=["market"])
type Limit = Annotated[int, Field(ge=1, le=100)]


@router.get("/instruments", response=InstrumentPage)
async def instruments(request: HttpRequest, query: Query[InstrumentQuery]) -> InstrumentPage:
    page = await build_market_queries().list_instruments(
        InstrumentFilters(
            industry_code=query.industry,
            security_type_code=query.security_type,
            search=query.search,
        ),
        Pagination(query.page_size, (query.page - 1) * query.page_size),
    )
    return InstrumentPage(
        items=[InstrumentSchema.from_view(item) for item in page.items],
        total=page.total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get("/instruments/{instrument_id}/latest", response=InstrumentSchema)
async def latest(request: HttpRequest, instrument_id: int) -> InstrumentSchema:
    return InstrumentSchema.from_view(await build_market_queries().latest(instrument_id))


@router.get("/instruments/{instrument_id}/history", response=ClosingPage)
async def history(
    request: HttpRequest, instrument_id: int, query: Query[HistoryQuery]
) -> ClosingPage:
    page = await build_market_queries().history(
        instrument_id,
        DateRange(query.date_from, query.date_to),
        Pagination(query.page_size, (query.page - 1) * query.page_size),
    )
    return ClosingPage(
        items=[ClosingSchema.model_validate(item, from_attributes=True) for item in page.items],
        total=page.total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get("/industries", response=list[Classification])
async def industries(request: HttpRequest) -> list[Classification]:
    return [
        Classification.from_entity(item) for item in await build_market_queries().list_industries()
    ]


@router.get("/security-types", response=list[Classification])
async def security_types(request: HttpRequest) -> list[Classification]:
    return [
        Classification.from_entity(item)
        for item in await build_market_queries().list_security_types()
    ]


@router.get("/rankings/top-value-symbols", response=list[SymbolValueSchema])
async def value_symbols(request: HttpRequest, limit: Limit = 10) -> list[SymbolValueSchema]:
    rows = await build_get_rankings().execute("top-value-symbols", limit)
    return [
        SymbolValueSchema.model_validate(row, from_attributes=True)
        for row in rows
        if isinstance(row, SymbolValueRanking)
    ]


@router.get("/rankings/top-value-industries", response=list[IndustryValueSchema])
async def value_industries(request: HttpRequest, limit: Limit = 10) -> list[IndustryValueSchema]:
    rows = await build_get_rankings().execute("top-value-industries", limit)
    return [
        IndustryValueSchema.model_validate(row, from_attributes=True)
        for row in rows
        if isinstance(row, IndustryValueRanking)
    ]


@router.get("/rankings/top-volatility", response=list[VolatilitySchema])
async def volatility(request: HttpRequest, limit: Limit = 10) -> list[VolatilitySchema]:
    rows = await build_get_rankings().execute("top-volatility", limit)
    return [
        VolatilitySchema.model_validate(row, from_attributes=True)
        for row in rows
        if isinstance(row, VolatilityRanking)
    ]
