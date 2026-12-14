"""Validated query values and exact numeric storage boundaries."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

from core.domain.errors import DomainValidationError

SNAPSHOT_BUCKET_SECONDS = 30
MAX_BIGINT = 2**63 - 1


def validate_text(value: str, name: str, max_length: int, *, blank: bool = False) -> None:
    if not isinstance(value, str) or len(value) > max_length or (not blank and not value.strip()):
        raise DomainValidationError(
            f"{name} must be a nonblank string of at most {max_length} characters"
        )


def validate_id(value: int | None) -> None:
    if value is not None and (type(value) is not int or not 1 <= value <= MAX_BIGINT):
        raise DomainValidationError("id must be a positive bigint or None")


def validate_count(value: int, name: str) -> None:
    if type(value) is not int or not 0 <= value <= MAX_BIGINT:
        raise DomainValidationError(f"{name} must be a nonnegative bigint")


def validate_decimal(value: Decimal, name: str, integer_digits: int, scale: int) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise DomainValidationError(f"{name} must be a finite nonnegative Decimal")
    # Compare without quantizing: rounding or the current decimal context must not
    # silently change a price. Extra trailing zeroes are representable exactly.
    if value >= Decimal(f"1e{integer_digits}"):
        raise DomainValidationError(f"{name} exceeds numeric storage precision")
    _, digits, exponent = value.as_tuple()
    assert isinstance(exponent, int)
    fractional_digits = max(0, -exponent)
    trailing_zeroes = 0
    for digit in reversed(digits):
        if digit != 0:
            break
        trailing_zeroes += 1
    if value != 0 and fractional_digits - trailing_zeroes > scale:
        raise DomainValidationError(f"{name} permits at most {scale} decimal places")


def validate_prices(open: Decimal, high: Decimal, low: Decimal, **prices: Decimal) -> None:
    for name, value in {"open": open, "high": high, "low": low, **prices}.items():
        validate_decimal(value, name, 20, 4)
    if high < low:
        raise DomainValidationError("high must be greater than or equal to low")


def validate_date(value: date) -> None:
    if type(value) is not date:
        raise DomainValidationError("trade date must be a date without a time component")


def snapshot_bucket(instant: datetime) -> datetime:
    if not isinstance(instant, datetime) or instant.tzinfo is None or instant.utcoffset() is None:
        raise DomainValidationError("fetched_at must be timezone aware")
    utc = instant.astimezone(UTC)
    return utc.replace(second=utc.second - utc.second % SNAPSHOT_BUCKET_SECONDS, microsecond=0)


@dataclass(frozen=True, slots=True)
class Pagination:
    limit: int = 50
    offset: int = 0

    def __post_init__(self) -> None:
        if type(self.limit) is not int or not 1 <= self.limit <= 1000:
            raise DomainValidationError("limit must be between 1 and 1000")
        if type(self.offset) is not int or self.offset < 0:
            raise DomainValidationError("offset must be nonnegative")


@dataclass(frozen=True, slots=True)
class Page[T]:
    items: tuple[T, ...]
    total: int


@dataclass(frozen=True, slots=True)
class DateRange:
    start: date | None = None
    end: date | None = None

    def __post_init__(self) -> None:
        for value in (self.start, self.end):
            if value is not None:
                validate_date(value)
        if self.start is not None and self.end is not None and self.start > self.end:
            raise DomainValidationError("start must not be after end")


@dataclass(frozen=True, slots=True)
class InstrumentFilters:
    industry_code: str | None = None
    security_type_code: str | None = None
    search: str = ""
    is_active: bool | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("industry_code", self.industry_code),
            ("security_type_code", self.security_type_code),
        ):
            if value is not None:
                validate_text(value, name, 32)
        validate_text(self.search, "search", 512, blank=True)
        if self.is_active is not None and type(self.is_active) is not bool:
            raise DomainValidationError("is_active must be a bool or None")
