from datetime import timedelta
from decimal import Decimal
from typing import Any, cast
from zoneinfo import ZoneInfo

import pytest
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection
from django.db.models.deletion import ProtectedError
from django.db.models.expressions import RawSQL

from core.container import build_market_repositories
from identity.models import User
from market import models
from tests.market_data import DAY, INSTANT
from tests.test_repository_contracts import seed

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


@pytest.fixture
async def instrument_id() -> int:
    return await seed(build_market_repositories())


def observation_fields(instrument_id: int) -> dict[str, Any]:
    return {
        "instrument_id": instrument_id,
        "trade_date": DAY,
        "fetched_at": INSTANT,
        "open": Decimal("10"),
        "high": Decimal("12"),
        "low": Decimal("8"),
        "last_price": Decimal("11"),
        "close_price": Decimal("10"),
        "yesterday_close": Decimal("9"),
        "volume": 100,
        "value": Decimal("1000"),
        "trade_count": 5,
    }


@pytest.mark.parametrize(
    "invalid",
    [
        {"open": Decimal("-1")},
        {"low": Decimal("13")},
        {"last_price": Decimal("-1")},
        {"close_price": Decimal("-1")},
        {"yesterday_close": Decimal("-1")},
        {"value": Decimal("-1")},
        {"volume": -1},
        {"trade_count": -1},
    ],
)
async def test_database_enforces_snapshot_constraints(
    instrument_id: int, invalid: dict[str, Any]
) -> None:
    with pytest.raises(IntegrityError):
        await models.MarketSnapshot.objects.acreate(**(observation_fields(instrument_id) | invalid))
    assert await models.MarketSnapshot.objects.acount() == 0


@pytest.mark.parametrize(
    "field", ["open", "high", "low", "last_price", "close_price", "yesterday_close", "value"]
)
async def test_database_rejects_nonfinite_prices(instrument_id: int, field: str) -> None:
    # DecimalField itself rejects Decimal NaN before SQL. A SQL expression bypasses
    # that layer to verify constraints protect writes by non-Django clients too.
    fields = observation_fields(instrument_id) | {field: RawSQL("CAST(%s AS numeric)", ["NaN"])}
    with pytest.raises(IntegrityError):
        await models.MarketSnapshot.objects.acreate(**fields)
    assert await models.MarketSnapshot.objects.acount() == 0


async def test_database_generates_bucket_and_rejects_duplicates(instrument_id: int) -> None:
    fields = observation_fields(instrument_id)
    first = await models.MarketSnapshot.objects.acreate(**fields)
    assert first.bucket_at == INSTANT.replace(second=0)
    with pytest.raises(IntegrityError):
        await models.MarketSnapshot.objects.acreate(
            **(
                fields
                | {
                    "fetched_at": (INSTANT + timedelta(seconds=10)).astimezone(
                        ZoneInfo("Asia/Tehran")
                    )
                }
            )
        )
    await models.MarketSnapshot.objects.acreate(
        **(fields | {"fetched_at": INSTANT.replace(second=30)})
    )
    assert await models.MarketSnapshot.objects.acount() == 2


async def test_unique_natural_keys_and_referential_protection(instrument_id: int) -> None:
    model = await models.Instrument.objects.aget(pk=instrument_id)
    with pytest.raises(IntegrityError):
        await models.Industry.objects.acreate(code="01", name="Duplicate")
    with pytest.raises(IntegrityError):
        await models.SecurityType.objects.acreate(code="300", name="Duplicate")
    fields = {
        "ins_code": model.ins_code,
        "symbol": "Duplicate",
        "name": "Duplicate",
        "industry_id": model.industry_id,
        "security_type_id": model.security_type_id,
    }
    with pytest.raises(IntegrityError):
        await models.Instrument.objects.acreate(**fields)
    with pytest.raises(IntegrityError):
        await models.Instrument.objects.acreate(**(fields | {"ins_code": "not-digits"}))
    with pytest.raises(ProtectedError):
        await models.Industry.objects.filter(pk=model.industry_id).adelete()
    with pytest.raises(ProtectedError):
        await models.SecurityType.objects.filter(pk=model.security_type_id).adelete()
    await models.MarketSnapshot.objects.acreate(**observation_fields(instrument_id))
    with pytest.raises(ProtectedError):
        await models.Instrument.objects.filter(pk=instrument_id).adelete()


async def test_closing_and_holiday_unique_keys_and_price_constraints(instrument_id: int) -> None:
    fields = observation_fields(instrument_id)
    for key in ("fetched_at", "last_price", "close_price", "yesterday_close", "trade_count"):
        fields.pop(key)
    fields |= {"last": Decimal("11"), "close": Decimal("10")}
    await models.DailyClosingPrice.objects.acreate(**fields)
    with pytest.raises(IntegrityError):
        await models.DailyClosingPrice.objects.acreate(**fields)
    with pytest.raises(IntegrityError):
        await models.DailyClosingPrice.objects.acreate(
            **(fields | {"trade_date": DAY + timedelta(days=1), "close": Decimal("-1")})
        )
    await models.TradingHoliday.objects.acreate(date=DAY)
    with pytest.raises(IntegrityError):
        await models.TradingHoliday.objects.acreate(date=DAY)


def snapshot_constraints() -> dict[str, Any]:
    with connection.cursor() as cursor:
        return cast(
            dict[str, Any],
            connection.introspection.get_constraints(cursor, models.MarketSnapshot._meta.db_table),
        )


async def test_required_indexes_exist() -> None:
    constraints = await sync_to_async(snapshot_constraints, thread_sensitive=True)()
    assert constraints["snap_inst_fetched_idx"]["columns"] == ["instrument_id", "fetched_at"]
    assert constraints["snap_inst_fetched_idx"]["orders"] == ["ASC", "DESC"]
    assert constraints["snap_fetched_idx"]["columns"] == ["fetched_at"]
    assert constraints["snap_instrument_bucket_uniq"]["unique"]


def test_identity_owns_the_configured_user_model() -> None:
    assert get_user_model() is User
