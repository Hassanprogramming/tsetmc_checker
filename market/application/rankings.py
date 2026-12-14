import asyncio
from collections.abc import Sequence

from core.domain.errors import CacheUnavailable, DomainValidationError
from market.domain.protocols import RankingCache, RankingStrategy
from market.domain.rankings import RANKING_NAMES, RankingItem, RankingName


class ComputeRankings:
    def __init__(self, strategies: Sequence[RankingStrategy], cache: RankingCache) -> None:
        if {strategy.name for strategy in strategies} != set(RANKING_NAMES) or len(strategies) != 3:
            raise DomainValidationError("Exactly one strategy per ranking is required")
        self.strategies, self.cache = strategies, cache

    async def execute(self) -> dict[RankingName, list[RankingItem]]:
        rows = await asyncio.gather(*(strategy.compute(100) for strategy in self.strategies))
        rankings = {
            strategy.name: items for strategy, items in zip(self.strategies, rows, strict=True)
        }
        await self.cache.replace(rankings)
        return rankings


class GetRankings:
    def __init__(self, strategies: Sequence[RankingStrategy], cache: RankingCache) -> None:
        self.compute, self.cache = ComputeRankings(strategies, cache), cache

    async def execute(self, name: RankingName, limit: int = 10) -> list[RankingItem]:
        if not 1 <= limit <= 100:
            raise DomainValidationError("Ranking limit must be between 1 and 100")
        try:
            cached = await self.cache.get(name)
        except CacheUnavailable:
            cached = None
        if cached is not None:
            return cached[:limit]
        rows = await asyncio.gather(
            *(strategy.compute(100) for strategy in self.compute.strategies)
        )
        rankings = {
            strategy.name: items
            for strategy, items in zip(self.compute.strategies, rows, strict=True)
        }
        try:
            await self.cache.replace(rankings)
        except CacheUnavailable:
            pass
        return rankings[name][:limit]
