"""One PostgreSQL query per ranking, including latest-per-instrument selection."""

from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, QuerySet, Subquery, Sum, Value
from django.db.models.functions import NullIf

from market import models
from market.domain.rankings import (
    IndustryValueRanking,
    RankingItem,
    RankingName,
    SymbolValueRanking,
    VolatilityRanking,
)
from market.infrastructure.repositories import to_industry, to_security_type


def latest_snapshots() -> QuerySet[models.MarketSnapshot]:
    latest = (
        models.MarketSnapshot.objects.filter(instrument__is_active=True)
        .order_by("instrument_id", "-fetched_at", "-id")
        .distinct("instrument_id")
        .values("pk")
    )
    return models.MarketSnapshot.objects.filter(pk__in=Subquery(latest))


class TopValueSymbols:
    name: RankingName = "top-value-symbols"

    async def compute(self, limit: int = 100) -> list[RankingItem]:
        rows = (
            latest_snapshots()
            .select_related("instrument__industry", "instrument__security_type")
            .order_by("-value", "instrument_id")[:limit]
        )
        return [
            SymbolValueRanking(
                id=row.instrument_id,
                symbol=row.instrument.symbol,
                name=row.instrument.name,
                industry=to_industry(row.instrument.industry),
                security_type=to_security_type(row.instrument.security_type),
                value=row.value,
            )
            async for row in rows
        ]


class TopValueIndustries:
    name: RankingName = "top-value-industries"

    async def compute(self, limit: int = 100) -> list[RankingItem]:
        rows = (
            latest_snapshots()
            .order_by()
            .values("instrument__industry__code", "instrument__industry__name")
            .annotate(total=Sum("value"))
            .order_by("-total", "instrument__industry__code")[:limit]
        )
        return [
            IndustryValueRanking(
                code=row["instrument__industry__code"],
                name=row["instrument__industry__name"],
                value=row["total"],
            )
            async for row in rows
        ]


class TopVolatility:
    name: RankingName = "top-volatility"

    async def compute(self, limit: int = 100) -> list[RankingItem]:
        expression = ExpressionWrapper(
            (F("high") - F("low"))
            * Value(Decimal("100"))
            / NullIf(F("yesterday_close"), Value(Decimal("0"))),
            output_field=DecimalField(max_digits=50, decimal_places=16),
        )
        rows = (
            latest_snapshots()
            .filter(yesterday_close__gt=0)
            .select_related("instrument")
            .annotate(volatility=expression)
            .order_by("-volatility", "instrument_id")[:limit]
        )
        return [
            VolatilityRanking(
                id=row.instrument_id,
                symbol=row.instrument.symbol,
                name=row.instrument.name,
                volatility=row.volatility,
            )
            async for row in rows
        ]
