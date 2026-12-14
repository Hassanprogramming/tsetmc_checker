import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from datetime import datetime
from decimal import Decimal, localcontext
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from core.domain.errors import DomainValidationError
from identity.domain.entities import User
from market.domain.entities import Industry, RankingEntry
from market.domain.values import DateRange, Pagination, snapshot_bucket, validate_decimal
from tests.market_data import DAY, INSTANT, closing, instrument, snapshot


@pytest.mark.parametrize(
    "value",
    [Decimal("-1"), Decimal("NaN"), Decimal("Infinity"), Decimal("1.00001"), Decimal("1e20"), 1.25],
)
def test_prices_reject_invalid_or_inexact_values(value: Decimal | float) -> None:
    with pytest.raises(DomainValidationError):
        replace(snapshot(instrument()), close_price=cast(Decimal, value))


def test_prices_preserve_exact_precision_and_do_not_round() -> None:
    original = snapshot(instrument())
    maximum = Decimal("99999999999999999999.9999")
    assert replace(original, close_price=maximum).close_price == maximum
    assert replace(original, close_price=Decimal("1.250000")).close_price == Decimal("1.25")
    with localcontext() as context:
        context.prec = 6
        validate_decimal(maximum, "price", 20, 4)


@pytest.mark.parametrize("value", [Decimal("-1"), Decimal("0.1"), Decimal("1e30")])
def test_traded_value_must_be_nonnegative_whole_rials(value: Decimal) -> None:
    with pytest.raises(DomainValidationError):
        replace(closing(instrument()), value=value)


@pytest.mark.parametrize("value", [-1, 2**63, True])
def test_counts_fit_nonnegative_bigints(value: int) -> None:
    with pytest.raises(DomainValidationError):
        replace(snapshot(instrument()), volume=value)


def test_invalid_ranges_and_dates_are_rejected() -> None:
    with pytest.raises(DomainValidationError):
        replace(snapshot(instrument()), low=Decimal("121"))
    with pytest.raises(DomainValidationError):
        DateRange(start=DAY, end=DAY.replace(day=13))
    with pytest.raises(DomainValidationError):
        replace(snapshot(instrument()), trade_date=INSTANT)


@pytest.mark.parametrize("page", [(-1, 0), (0, 0), (1001, 0), (1, -1), (True, 0)])
def test_invalid_pagination_is_rejected(page: tuple[int, int]) -> None:
    with pytest.raises(DomainValidationError):
        Pagination(*page)


def test_bucket_uses_utc_and_rejects_naive_timestamps() -> None:
    expected = INSTANT.replace(second=0)
    assert snapshot_bucket(INSTANT) == expected
    assert snapshot_bucket(INSTANT.astimezone(ZoneInfo("Asia/Tehran"))) == expected
    assert snapshot_bucket(INSTANT.replace(second=29, microsecond=999999)) == expected
    assert snapshot_bucket(INSTANT.replace(second=30)) == expected.replace(second=30)
    with pytest.raises(DomainValidationError):
        snapshot_bucket(datetime(2026, 12, 14))


def test_entities_are_immutable_and_codes_preserve_leading_zeroes() -> None:
    industry = Industry(code="01", name="Metals")
    assert industry.code == "01"
    attribute = "name"
    with pytest.raises(FrozenInstanceError):
        setattr(industry, attribute, "Other")


@pytest.mark.parametrize("code", ["abc", "۱۲۳", "", "1" * 21])
def test_invalid_instrument_codes_are_rejected(code: str) -> None:
    with pytest.raises(DomainValidationError):
        replace(instrument(), ins_code=code)


@pytest.mark.parametrize("score", [Decimal("-1"), Decimal("NaN")])
def test_ranking_score_is_finite_and_nonnegative(score: Decimal) -> None:
    with pytest.raises(DomainValidationError):
        RankingEntry(subject=instrument(), score=score)


def test_identity_values_reject_invalid_usernames_and_hide_hashes() -> None:
    with pytest.raises(DomainValidationError):
        User(username="invalid username", password_hash="!disabled")
    assert "!disabled" not in repr(User(username="investor", password_hash="!disabled"))


def test_domain_can_import_without_django() -> None:
    program = """
import sys
import core.domain.clock
import identity.domain.protocols
import market.domain.protocols
assert not any(name == 'django' or name.startswith('django.') for name in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, timeout=10, check=False
    )
    assert result.returncode == 0, result.stderr.decode()
