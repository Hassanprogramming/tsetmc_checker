import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import uuid4

import pytest
from django.conf import settings
from redis.asyncio import Redis

from core.domain.errors import CacheUnavailable
from market.application.rankings import ComputeRankings, GetRankings
from market.domain.protocols import RankingStrategy
from market.domain.rankings import RANKING_NAMES, RankingItem, RankingName, VolatilityRanking
from market.infrastructure.cache import RedisRankingCache


@dataclass
class MemoryCache:
    data: dict[RankingName, list[RankingItem]] = field(default_factory=dict)
    unavailable: bool = False
    writes: int = 0

    async def get(self, name: RankingName) -> list[RankingItem] | None:
        if self.unavailable:
            raise CacheUnavailable()
        return self.data.get(name)

    async def replace(self, rankings: Mapping[RankingName, Sequence[RankingItem]]) -> None:
        if self.unavailable:
            raise CacheUnavailable()
        self.data = {name: list(rows) for name, rows in rankings.items()}
        self.writes += 1


@dataclass
class FixedStrategy:
    name: RankingName
    rows: list[RankingItem] = field(default_factory=list)
    calls: int = 0

    async def compute(self, limit: int = 100) -> list[RankingItem]:
        self.calls += 1
        return self.rows[:limit]


async def test_compute_publish_hit_miss_and_fallback() -> None:
    cache = MemoryCache()
    strategies: list[RankingStrategy] = [FixedStrategy(name) for name in RANKING_NAMES]
    await ComputeRankings(strategies, cache).execute()
    assert set(cache.data) == set(RANKING_NAMES)
    assert cache.writes == 1
    assert await GetRankings(strategies, cache).execute("top-volatility") == []
    assert cache.writes == 1
    cache.data.clear()
    await GetRankings(strategies, cache).execute("top-value-symbols")
    assert cache.writes == 2
    cache.unavailable = True
    assert await GetRankings(strategies, cache).execute("top-value-industries") == []


async def test_cached_rankings_respect_limit_without_recomputing() -> None:
    rows: list[RankingItem] = [
        VolatilityRanking(i, str(i), str(i), Decimal("12.345")) for i in range(1, 4)
    ]
    cache = MemoryCache(data={"top-volatility": rows})
    strategies = [FixedStrategy(name) for name in RANKING_NAMES]
    assert await GetRankings(strategies, cache).execute("top-volatility", limit=1) == rows[:1]
    assert all(strategy.calls == 0 for strategy in strategies)


@pytest.mark.integration
async def test_redis_version_swap_decimal_roundtrip_and_corruption() -> None:
    prefix = f"test:rankings:{uuid4().hex}"
    cache = RedisRankingCache(settings.REDIS_URL, ttl=30, prefix=prefix)
    rows: list[RankingItem] = [
        VolatilityRanking(1, "فولاد", "Steel", Decimal("12.34567890123456789"))
    ]
    bundle: dict[RankingName, Sequence[RankingItem]] = {name: [] for name in RANKING_NAMES}
    bundle["top-volatility"] = rows
    async with Redis.from_url(settings.REDIS_URL) as client:
        try:
            assert await cache.get("top-volatility") is None
            await cache.replace(bundle)
            old = await client.get(f"{prefix}:current")
            assert old is not None
            assert await cache.get("top-volatility") == rows
            assert 0 < await client.ttl(f"{prefix}:current") <= 30
            with pytest.raises(ValueError):
                await cache.replace({"top-volatility": []})
            assert await client.get(f"{prefix}:current") == old
            await asyncio.gather(cache.replace(bundle), cache.replace(bundle))
            version = await client.get(f"{prefix}:current")
            assert version is not None and version != old
            keys = [f"{prefix}:v{version.decode()}:{name}" for name in RANKING_NAMES]
            assert all(value is not None for value in await client.mget(keys))
            await client.set(keys[2], "corrupt-json")
            assert await cache.get("top-volatility") is None
            await client.delete(f"{prefix}:current")
            assert await cache.get("top-value-symbols") is None
        finally:
            keys_to_delete = [key async for key in client.scan_iter(match=f"{prefix}:*")]
            if keys_to_delete:
                await client.delete(*keys_to_delete)
