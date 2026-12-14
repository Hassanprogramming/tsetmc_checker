from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest
from asgiref.sync import async_to_sync
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.container import build_market_repositories
from market.domain.entities import Industry
from market.domain.protocols import RankingStrategy
from market.domain.rankings import IndustryValueRanking, SymbolValueRanking, VolatilityRanking
from market.infrastructure.rankings import TopValueIndustries, TopValueSymbols, TopVolatility
from tests.market_data import INDUSTRY, INSTANT, SECURITY_TYPE, instrument, snapshot

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


async def seed_rankings() -> None:
    repos = build_market_repositories()
    oil = Industry(code="02", name="Oil")
    await repos.industries.upsert([INDUSTRY, oil])
    await repos.security_types.upsert([SECURITY_TYPE])
    instruments = await repos.instruments.upsert(
        [
            instrument("1001", symbol="Alpha"),
            instrument("1002", symbol="Beta"),
            replace(instrument("1003", symbol="Gamma"), industry=oil),
            replace(instrument("1004", symbol="Hidden"), is_active=False),
        ]
    )
    old = [
        replace(snapshot(item, INSTANT - timedelta(minutes=1)), value=Decimal("999999"))
        for item in instruments
    ]
    recent = [
        replace(snapshot(instruments[0]), value=Decimal("200")),
        replace(snapshot(instruments[1]), value=Decimal("100")),
        replace(snapshot(instruments[2]), value=Decimal("300"), yesterday_close=Decimal("0")),
        replace(snapshot(instruments[3]), value=Decimal("99999")),
    ]
    await repos.snapshots.upsert([*old, *recent])


@pytest.mark.parametrize("strategy", [TopValueSymbols(), TopValueIndustries(), TopVolatility()])
def test_ranking_sql_latest_rows_ties_zero_denominator_and_query_count(
    strategy: RankingStrategy,
) -> None:
    async_to_sync(seed_rankings)()
    with CaptureQueriesContext(connection) as captured:
        rows = async_to_sync(strategy.compute)()
    assert len(captured) == 1
    if strategy.name == "top-value-symbols":
        assert all(isinstance(row, SymbolValueRanking) for row in rows)
        assert [row.symbol for row in rows if isinstance(row, SymbolValueRanking)] == [
            "Gamma",
            "Alpha",
            "Beta",
        ]
        assert [row.value for row in rows if isinstance(row, SymbolValueRanking)] == [
            Decimal(300),
            Decimal(200),
            Decimal(100),
        ]
    elif strategy.name == "top-value-industries":
        assert [row.code for row in rows if isinstance(row, IndustryValueRanking)] == ["01", "02"]
        assert [row.value for row in rows if isinstance(row, IndustryValueRanking)] == [
            Decimal(300),
            Decimal(300),
        ]
    else:
        assert [row.symbol for row in rows if isinstance(row, VolatilityRanking)] == [
            "Alpha",
            "Beta",
        ]
        assert all(
            row.volatility == Decimal("30.25") for row in rows if isinstance(row, VolatilityRanking)
        )
    assert len(async_to_sync(strategy.compute)(1)) == 1
