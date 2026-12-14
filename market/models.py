"""PostgreSQL persistence schema; domain values live in market.domain."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import ClassVar

from django.db import models


class Industry(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=255)

    class Meta:
        ordering: ClassVar[list[str]] = ["code"]

    def __str__(self) -> str:
        return self.name


class SecurityType(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=255)

    class Meta:
        ordering: ClassVar[list[str]] = ["code"]

    def __str__(self) -> str:
        return self.name


class Instrument(models.Model):
    ins_code = models.CharField(max_length=20, unique=True)
    isin = models.CharField(max_length=12, blank=True, default="")
    symbol = models.CharField(max_length=128, db_index=True)
    name = models.CharField(max_length=512)
    industry = models.ForeignKey(Industry, on_delete=models.PROTECT, related_name="instruments")
    security_type = models.ForeignKey(
        SecurityType, on_delete=models.PROTECT, related_name="instruments"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering: ClassVar[list[str]] = ["symbol", "id"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=models.Q(ins_code__regex=r"^[0-9]{1,20}$"),
                name="instrument_ins_code_digits",
            )
        ]

    def __str__(self) -> str:
        return self.symbol


class PriceRange(models.Model):
    open = models.DecimalField(max_digits=24, decimal_places=4)
    high = models.DecimalField(max_digits=24, decimal_places=4)
    low = models.DecimalField(max_digits=24, decimal_places=4)
    volume = models.PositiveBigIntegerField()
    value = models.DecimalField(max_digits=30, decimal_places=0)

    class Meta:
        abstract = True
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=(
                    models.Q(open__gte=0, high__gte=0, low__gte=0, value__gte=0)
                    & models.Q(high__gte=models.F("low"))
                ),
                name="%(class)s_valid_prices",
            ),
            models.CheckConstraint(
                # PostgreSQL numeric NaN compares greater than finite values;
                # upper bounds exclude NaN as well as out-of-range values.
                condition=models.Q(
                    open__lt=Decimal("1e20"),
                    high__lt=Decimal("1e20"),
                    low__lt=Decimal("1e20"),
                    value__lt=Decimal("1e30"),
                ),
                name="%(class)s_finite_prices",
            ),
        ]


class MarketSnapshot(PriceRange):
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, related_name="snapshots")
    trade_date = models.DateField(db_index=True)
    fetched_at = models.DateTimeField()
    # PostgreSQL computes this for every write, including raw ORM/bulk inserts.
    # No caller can persist a bucket inconsistent with fetched_at.
    bucket_at = models.GeneratedField(
        expression=models.Func(
            models.Value(timedelta(seconds=30)),
            models.F("fetched_at"),
            models.Value(datetime(1970, 1, 1, tzinfo=UTC)),
            function="date_bin",
            output_field=models.DateTimeField(),
        ),
        output_field=models.DateTimeField(),
        db_persist=True,
    )
    last_price = models.DecimalField(max_digits=24, decimal_places=4)
    close_price = models.DecimalField(max_digits=24, decimal_places=4)
    yesterday_close = models.DecimalField(max_digits=24, decimal_places=4)
    trade_count = models.PositiveBigIntegerField()

    class Meta(PriceRange.Meta):
        abstract = False
        ordering: ClassVar[list[str]] = ["-fetched_at", "-id"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            *PriceRange.Meta.constraints,
            models.UniqueConstraint(
                fields=["instrument", "bucket_at"], name="snap_instrument_bucket_uniq"
            ),
            models.CheckConstraint(
                condition=models.Q(last_price__gte=0, close_price__gte=0, yesterday_close__gte=0),
                name="snapshot_close_prices_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    last_price__lt=Decimal("1e20"),
                    close_price__lt=Decimal("1e20"),
                    yesterday_close__lt=Decimal("1e20"),
                ),
                name="snapshot_close_prices_finite",
            ),
        ]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["instrument", "-fetched_at"], name="snap_inst_fetched_idx"),
            models.Index(fields=["fetched_at"], name="snap_fetched_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.instrument_id} at {self.fetched_at.isoformat()}"


class DailyClosingPrice(PriceRange):
    instrument = models.ForeignKey(
        Instrument, on_delete=models.PROTECT, related_name="closing_prices"
    )
    trade_date = models.DateField()
    last = models.DecimalField(max_digits=24, decimal_places=4)
    close = models.DecimalField(max_digits=24, decimal_places=4)

    class Meta(PriceRange.Meta):
        abstract = False
        ordering: ClassVar[list[str]] = ["-trade_date", "-id"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            *PriceRange.Meta.constraints,
            models.UniqueConstraint(
                fields=["instrument", "trade_date"], name="closing_instrument_date_uniq"
            ),
            models.CheckConstraint(
                condition=models.Q(last__gte=0, close__gte=0), name="closing_close_prices_valid"
            ),
            models.CheckConstraint(
                condition=models.Q(last__lt=Decimal("1e20"), close__lt=Decimal("1e20")),
                name="closing_close_prices_finite",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.instrument_id} on {self.trade_date.isoformat()}"


class TradingHoliday(models.Model):
    date = models.DateField(unique=True)
    description = models.CharField(max_length=512, blank=True, default="")

    class Meta:
        ordering: ClassVar[list[str]] = ["date"]

    def __str__(self) -> str:
        return self.date.isoformat()
