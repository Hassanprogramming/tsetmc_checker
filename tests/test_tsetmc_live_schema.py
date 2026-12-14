import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from core.domain.errors import ProviderError
from market.infrastructure.providers.tsetmc import (
    parse_market_watch,
)


@pytest.fixture
def market_row() -> dict[str, Any]:
    return {
        "insCode": "123456789",
        "insID": "IRO1SKER0001",
        "lva": "سكرما",
        "lvc": "سيمان كرمان",
        "csv": "53 ",
        "yVal": 300,
        "flow": 1,
        "pf": 176000.0,
        "pmx": 178000.0,
        "pmn": 175000.0,
        "pdv": 177100.0,
        "pcl": 177000.0,
        "py": 175000.0,
        "qtj": 1000.0,
        "qtc": 177100000.0,
        "ztt": 10.0,
        "dEven": 0,
        "pClosing": 0.0,
        "pDrCotVal": 0.0,
        "qTotTran5J": 0.0,
        "qTotCap": 0.0,
        "zTotTran": 0.0,
    }


@pytest.fixture
def metadata() -> dict[str, Any]:
    return {
        "trade_dates": {
            "1": 20261214,
            "2": 20261214,
        },
        "staticData": [
            {
                "type": "IndustrialGroup",
                "code": 53,
                "name": "سيمان ",
            }
        ],
    }


def test_real_schema_mapping(
    market_row: dict[str, Any],
    metadata: dict[str, Any],
) -> None:
    payload = json.dumps(
        {
            "marketwatch": [market_row],
        }
    )

    rows = parse_market_watch(
        payload,
        metadata=metadata,
    )

    assert len(rows) == 1

    row = rows[0]

    assert row.ins_code == "123456789"
    assert row.isin == "IRO1SKER0001"

    assert row.last_price == Decimal("177100")
    assert row.close_price == Decimal("177000")

    assert row.volume == 1000
    assert row.value == Decimal("177100000")
    assert row.trade_count == 10

    assert row.trade_date == date(2026, 12, 14)

    assert row.industry_code == "53"
    assert row.industry_name == "سيمان"


def test_unsupported_security_is_filtered(
    market_row: dict[str, Any],
    metadata: dict[str, Any],
) -> None:
    unsupported = {
        **market_row,
        "insCode": "987654321",
        "yVal": 311,
        "flow": 3,
    }

    payload = json.dumps(
        {
            "marketwatch": [
                market_row,
                unsupported,
            ],
        }
    )

    rows = parse_market_watch(
        payload,
        metadata=metadata,
    )

    assert len(rows) == 1
    assert rows[0].security_type_code == "300"


def test_zero_volume_is_valid(
    market_row: dict[str, Any],
    metadata: dict[str, Any],
) -> None:
    market_row["qtj"] = 0
    market_row["qtc"] = 0
    market_row["ztt"] = 0

    payload = json.dumps(
        {
            "marketwatch": [market_row],
        }
    )

    rows = parse_market_watch(
        payload,
        metadata=metadata,
    )

    assert len(rows) == 1
    assert rows[0].volume == 0
    assert rows[0].trade_count == 0


def test_missing_trade_date_is_rejected(
    market_row: dict[str, Any],
) -> None:
    payload = json.dumps(
        {
            "marketwatch": [market_row],
        }
    )

    with pytest.raises(ProviderError):
        parse_market_watch(
            payload,
            metadata={},
        )


def test_empty_response_is_rejected() -> None:
    payload = json.dumps(
        {
            "marketwatch": [],
        }
    )

    with pytest.raises(ProviderError):
        parse_market_watch(payload)


def test_invalid_json_is_rejected() -> None:
    with pytest.raises(ProviderError):
        parse_market_watch("invalid-json")


def test_fractional_volume_is_rejected(
    market_row: dict[str, Any],
    metadata: dict[str, Any],
) -> None:
    market_row["qtj"] = 100.5

    payload = json.dumps(
        {
            "marketwatch": [market_row],
        }
    )

    with pytest.raises(ProviderError):
        parse_market_watch(
            payload,
            metadata=metadata,
        )


def test_negative_volume_is_rejected(
    market_row: dict[str, Any],
    metadata: dict[str, Any],
) -> None:
    market_row["qtj"] = -1

    payload = json.dumps(
        {
            "marketwatch": [market_row],
        }
    )

    with pytest.raises(ProviderError):
        parse_market_watch(
            payload,
            metadata=metadata,
        )
