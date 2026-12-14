"""Run the same behavioral contract against in-memory and PostgreSQL adapters."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from core.container import MarketRepositories
from core.domain.errors import EntityConflict, EntityNotFound
from identity.domain.entities import User
from identity.domain.protocols import UserRepository
from market.domain.entities import Industry, SecurityType, TradingHoliday
from market.domain.values import DateRange, InstrumentFilters, Pagination
from tests.market_data import DAY, INDUSTRY, INSTANT, SECURITY_TYPE, closing, instrument, snapshot


async def seed(repositories: MarketRepositories) -> int:
    await repositories.industries.upsert([INDUSTRY])
    await repositories.security_types.upsert([SECURITY_TYPE])
    saved = (await repositories.instruments.upsert([instrument()]))[0]
    assert saved.id is not None
    return saved.id


async def test_empty_batches_and_empty_reads(repositories: MarketRepositories) -> None:
    assert await repositories.industries.upsert([]) == []
    assert await repositories.security_types.upsert([]) == []
    assert await repositories.instruments.upsert([]) == []
    assert await repositories.snapshots.upsert([]) == 0
    assert await repositories.closings.upsert([]) == 0
    assert await repositories.holidays.upsert([]) == []
    assert await repositories.industries.list_all() == []
    assert await repositories.security_types.list_all() == []
    assert (await repositories.instruments.list_page(InstrumentFilters(), Pagination())).total == 0
    assert await repositories.snapshots.latest(999) is None
    assert await repositories.snapshots.list_latest() == []
    assert (await repositories.snapshots.history(999, DateRange(), Pagination())).items == ()
    assert (await repositories.closings.history(999, DateRange(), Pagination())).items == ()
    assert await repositories.holidays.list_between(DateRange()) == []
    assert not await repositories.holidays.is_holiday(DAY)
    assert await repositories.snapshots.prune_before(DAY) == 0


async def test_reference_upserts_preserve_ids_and_last_duplicate(
    repositories: MarketRepositories,
) -> None:
    saved = await repositories.industries.upsert(
        [Industry(code="02", name="Oil"), INDUSTRY, replace(INDUSTRY, name="Metals")]
    )
    assert [item.code for item in saved] == ["02", "01"]
    assert saved[1].name == "Metals"
    updated = (await repositories.industries.upsert([replace(INDUSTRY, name="Renamed")]))[0]
    assert updated.id == saved[1].id
    assert [item.code for item in await repositories.industries.list_all()] == ["01", "02"]
    types = await repositories.security_types.upsert(
        [
            SECURITY_TYPE,
            replace(SECURITY_TYPE, name="Shares"),
            SecurityType(code="400", name="Fund"),
        ]
    )
    assert len(types) == 2
    assert types[0].name == "Shares"
    renamed = (await repositories.security_types.upsert([replace(SECURITY_TYPE, name="Equity")]))[0]
    assert renamed.id == types[0].id
    assert [item.code for item in await repositories.security_types.list_all()] == ["300", "400"]


async def test_instrument_upserts_resolve_codes_and_return_current_relations(
    repositories: MarketRepositories,
) -> None:
    pk = await seed(repositories)
    await repositories.industries.upsert([replace(INDUSTRY, name="Renamed metals")])
    updated = (
        await repositories.instruments.upsert(
            [
                replace(instrument(), id=9999, name="Old"),
                replace(instrument(), id=8888, name="New", symbol="Updated", is_active=False),
            ]
        )
    )[0]
    assert updated.id == pk
    assert updated.name == "New"
    assert updated.industry.name == "Renamed metals"
    assert updated.industry.id is not None
    assert updated.security_type.id is not None
    assert not updated.is_active
    assert await repositories.instruments.get(pk) == updated
    assert await repositories.instruments.get_by_ins_code("1001") == updated
    assert (await repositories.instruments.list_page(InstrumentFilters(), Pagination())).total == 1


async def test_instrument_classification_can_change(repositories: MarketRepositories) -> None:
    pk = await seed(repositories)
    industry = Industry(code="99", name="Other industry")
    security = SecurityType(code="400", name="Fund")
    await repositories.industries.upsert([industry])
    await repositories.security_types.upsert([security])
    await repositories.instruments.upsert(
        [replace(instrument(), industry=industry, security_type=security)]
    )
    updated = await repositories.instruments.get(pk)
    assert updated.industry.code == "99"
    assert updated.security_type.code == "400"


async def test_instrument_missing_raises_domain_error(repositories: MarketRepositories) -> None:
    with pytest.raises(EntityNotFound):
        await repositories.instruments.get(999)
    with pytest.raises(EntityNotFound):
        await repositories.instruments.get_by_ins_code("999")


@pytest.mark.parametrize("missing", ["industry", "security_type"])
async def test_unknown_reference_rejects_entire_instrument_batch(
    repositories: MarketRepositories, missing: str
) -> None:
    await repositories.industries.upsert([INDUSTRY])
    await repositories.security_types.upsert([SECURITY_TYPE])
    bad = (
        replace(instrument("1002"), industry=Industry(code="missing", name="Unknown"))
        if missing == "industry"
        else replace(instrument("1002"), security_type=SecurityType(code="missing", name="Unknown"))
    )
    with pytest.raises(EntityNotFound):
        await repositories.instruments.upsert([instrument(), bad])
    assert (await repositories.instruments.list_page(InstrumentFilters(), Pagination())).total == 0


async def test_instrument_filters_search_and_pagination(repositories: MarketRepositories) -> None:
    await seed(repositories)
    other_industry = Industry(code="02", name="Oil")
    other_type = SecurityType(code="400", name="Fund")
    await repositories.industries.upsert([other_industry])
    await repositories.security_types.upsert([other_type])
    await repositories.instruments.upsert(
        [
            replace(instrument(), symbol="Alpha"),
            replace(instrument("1002"), symbol="Beta", industry=other_industry, is_active=False),
            replace(instrument("1003"), symbol="Gamma", security_type=other_type),
        ]
    )
    page = await repositories.instruments.list_page(
        InstrumentFilters(), Pagination(limit=1, offset=1)
    )
    assert page.total == 3
    assert [item.symbol for item in page.items] == ["Beta"]
    filtered = await repositories.instruments.list_page(
        InstrumentFilters(industry_code="01", security_type_code="300", is_active=True),
        Pagination(),
    )
    assert [item.ins_code for item in filtered.items] == ["1001"]
    assert (
        await repositories.instruments.list_page(InstrumentFilters(is_active=False), Pagination())
    ).total == 1
    assert (
        await repositories.instruments.list_page(
            InstrumentFilters(industry_code="missing"), Pagination()
        )
    ).total == 0
    for search in ("alpha", "STEEL", "IRO1FOLD", "1001"):
        found = await repositories.instruments.list_page(
            InstrumentFilters(search=search), Pagination()
        )
        assert "1001" in [item.ins_code for item in found.items]
    assert (
        await repositories.instruments.list_page(
            InstrumentFilters(search="unmatched"), Pagination()
        )
    ).total == 0
    assert (
        await repositories.instruments.list_page(InstrumentFilters(), Pagination(offset=10))
    ).items == ()


async def test_unicode_symbol_search(repositories: MarketRepositories) -> None:
    await seed(repositories)
    page = await repositories.instruments.list_page(InstrumentFilters(search="ولا"), Pagination())
    assert [item.symbol for item in page.items] == ["فولاد"]


async def test_snapshot_bucket_upsert_and_exact_numeric_roundtrip(
    repositories: MarketRepositories,
) -> None:
    pk = await seed(repositories)
    original = snapshot(instrument())
    revised = replace(
        original,
        fetched_at=INSTANT + timedelta(seconds=10),
        value=Decimal("999999999999999999999999999999"),
        volume=2**63 - 1,
    )
    assert await repositories.snapshots.upsert([original, revised]) == 1
    latest = await repositories.snapshots.latest(pk)
    assert latest is not None
    assert latest.fetched_at == revised.fetched_at
    assert latest.value == revised.value
    assert latest.volume == revised.volume
    assert latest.open == Decimal("100.1250")
    assert latest.instrument.id == pk
    initial_id = latest.id
    assert await repositories.snapshots.upsert([original]) == 1
    replaced = await repositories.snapshots.latest(pk)
    assert replaced is not None and replaced.id == initial_id
    assert replaced.fetched_at == original.fetched_at
    next_bucket = replace(original, fetched_at=INSTANT.replace(second=30))
    assert await repositories.snapshots.upsert([next_bucket]) == 1
    history = await repositories.snapshots.history(pk, DateRange(), Pagination())
    assert history.total == 2
    assert history.items[0].fetched_at == next_bucket.fetched_at


async def test_latest_snapshot_per_symbol_date_and_activity(
    repositories: MarketRepositories,
) -> None:
    pk = await seed(repositories)
    second = (
        await repositories.instruments.upsert([replace(instrument("1002"), is_active=False)])
    )[0]
    yesterday = INSTANT - timedelta(days=1)
    await repositories.snapshots.upsert(
        [
            snapshot(instrument(), yesterday),
            snapshot(instrument()),
            snapshot(instrument(), INSTANT + timedelta(minutes=1)),
            snapshot(second),
        ]
    )
    assert [item.instrument.id for item in await repositories.snapshots.list_latest()] == [pk]
    all_latest = await repositories.snapshots.list_latest(active_only=False)
    assert len(all_latest) == 2
    assert all_latest[0].fetched_at == INSTANT + timedelta(minutes=1)
    previous = await repositories.snapshots.list_latest(yesterday.date())
    assert len(previous) == 1 and previous[0].fetched_at == yesterday
    assert await repositories.snapshots.list_latest(DAY + timedelta(days=1)) == []
    await repositories.industries.upsert([replace(INDUSTRY, name="Renamed")])
    latest = await repositories.snapshots.latest(pk)
    assert latest is not None and latest.instrument.industry.name == "Renamed"


async def test_histories_have_inclusive_date_bounds_and_stable_pages(
    repositories: MarketRepositories,
) -> None:
    pk = await seed(repositories)
    times = [INSTANT + timedelta(days=n) for n in range(3)]
    await repositories.snapshots.upsert([snapshot(instrument(), time) for time in times])
    await repositories.closings.upsert([closing(instrument(), time.date()) for time in times])
    bounds = DateRange(start=DAY, end=DAY + timedelta(days=1))
    page = await repositories.snapshots.history(pk, bounds, Pagination(limit=1, offset=1))
    assert page.total == 2 and page.items[0].trade_date == DAY
    closed = await repositories.closings.history(pk, bounds, Pagination(limit=1))
    assert closed.total == 2 and closed.items[0].trade_date == DAY + timedelta(days=1)
    assert (
        await repositories.snapshots.history(pk, DateRange(start=times[2].date()), Pagination())
    ).total == 1
    assert (await repositories.closings.history(pk, DateRange(end=DAY), Pagination())).total == 1


async def test_closing_upsert_preserves_identity(repositories: MarketRepositories) -> None:
    pk = await seed(repositories)
    original = closing(instrument())
    revised = replace(original, close=Decimal("111.1234"), volume=2**63 - 1)
    assert await repositories.closings.upsert([original, revised]) == 1
    history = await repositories.closings.history(pk, DateRange(), Pagination())
    assert history.total == 1 and history.items[0].close == revised.close
    first_id = history.items[0].id
    assert await repositories.closings.upsert([original]) == 1
    changed = (await repositories.closings.history(pk, DateRange(), Pagination())).items[0]
    assert changed.id == first_id and changed.close == original.close


async def test_unknown_observation_reference_does_not_partially_write(
    repositories: MarketRepositories,
) -> None:
    pk = await seed(repositories)
    with pytest.raises(EntityNotFound):
        await repositories.snapshots.upsert([snapshot(instrument()), snapshot(instrument("9999"))])
    with pytest.raises(EntityNotFound):
        await repositories.closings.upsert([closing(instrument()), closing(instrument("9999"))])
    assert await repositories.snapshots.latest(pk) is None
    assert (await repositories.closings.history(pk, DateRange(), Pagination())).total == 0


async def test_retention_preserves_boundary_and_daily_records(
    repositories: MarketRepositories,
) -> None:
    pk = await seed(repositories)
    await repositories.snapshots.upsert(
        [snapshot(instrument(), INSTANT - timedelta(days=1)), snapshot(instrument())]
    )
    await repositories.closings.upsert([closing(instrument(), DAY - timedelta(days=1))])
    assert await repositories.snapshots.prune_before(DAY) == 1
    assert await repositories.snapshots.prune_before(DAY) == 0
    assert (await repositories.snapshots.history(pk, DateRange(), Pagination())).total == 1
    assert (await repositories.closings.history(pk, DateRange(), Pagination())).total == 1


async def test_holiday_upserts_ranges_and_existence(repositories: MarketRepositories) -> None:
    holiday = TradingHoliday(date=DAY, description="Market closed")
    saved = await repositories.holidays.upsert(
        [
            holiday,
            replace(holiday, description="Corrected"),
            TradingHoliday(date=DAY + timedelta(days=1)),
            TradingHoliday(date=DAY - timedelta(days=1)),
        ]
    )
    assert len(saved) == 3 and saved[0].description == "Corrected"
    changed = (await repositories.holidays.upsert([holiday]))[0]
    assert changed.id == saved[0].id
    assert await repositories.holidays.is_holiday(DAY)
    assert not await repositories.holidays.is_holiday(DAY + timedelta(days=2))
    assert await repositories.holidays.list_between(DateRange(DAY, DAY)) == [changed]
    assert [item.date for item in await repositories.holidays.list_between(DateRange())] == [
        DAY - timedelta(days=1),
        DAY,
        DAY + timedelta(days=1),
    ]


async def test_bulk_upsert_spans_batches(repositories: MarketRepositories) -> None:
    entries = [Industry(code=str(index).zfill(4), name=f"Industry {index}") for index in range(501)]
    saved = await repositories.industries.upsert([*entries, replace(entries[0], name="Final")])
    assert len(saved) == 501 and saved[0].name == "Final"
    assert len(await repositories.industries.list_all()) == 501


async def test_user_roundtrip_and_unique_name(users: UserRepository) -> None:
    source = User(username="investor", password_hash="!unusable-password", is_active=False)
    saved = await users.create(source)
    assert saved.id is not None
    assert await users.get(saved.id) == saved
    assert await users.get_by_username("investor") == saved
    assert saved.password_hash == source.password_hash and not saved.is_active
    with pytest.raises(EntityConflict):
        await users.create(source)
    with pytest.raises(EntityNotFound):
        await users.get_by_username("INVESTOR")
    with pytest.raises(EntityNotFound):
        await users.get(9999)
    assert "!unusable-password" not in repr(saved)
