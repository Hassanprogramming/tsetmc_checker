import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError

from core.domain.errors import CacheUnavailable
from market.domain.rankings import (
    RANKING_NAMES,
    IndustryValueRanking,
    RankingItem,
    RankingName,
    SymbolValueRanking,
    VolatilityRanking,
)


def decode_rankings(name: RankingName, payload: str | bytes) -> list[RankingItem]:
    if name == "top-value-symbols":
        return [*TypeAdapter(list[SymbolValueRanking]).validate_json(payload)]
    if name == "top-value-industries":
        return [*TypeAdapter(list[IndustryValueRanking]).validate_json(payload)]
    return [*TypeAdapter(list[VolatilityRanking]).validate_json(payload)]


class RedisRankingCache:
    def __init__(self, url: str, ttl: int = 60, *, prefix: str = "rankings") -> None:
        self.url, self.ttl, self.prefix = url, ttl, prefix

    async def get(self, name: RankingName) -> list[RankingItem] | None:
        try:
            async with Redis.from_url(
                self.url, socket_connect_timeout=2, socket_timeout=2
            ) as client:
                version = await client.get(f"{self.prefix}:current")
                if version is None:
                    return None
                version_text = version.decode() if isinstance(version, bytes) else str(version)
                payload = await client.get(f"{self.prefix}:v{version_text}:{name}")
        except RedisError as exc:
            raise CacheUnavailable("Ranking cache unavailable") from exc
        if payload is None:
            return None
        try:
            return decode_rankings(name, payload)
        except (ValidationError, ValueError, TypeError):
            return None

    async def replace(self, rankings: Mapping[RankingName, Sequence[RankingItem]]) -> None:
        if set(rankings) != set(RANKING_NAMES):
            raise ValueError("A cache version must contain all rankings")
        version = uuid4().hex
        try:
            async with Redis.from_url(
                self.url, socket_connect_timeout=2, socket_timeout=2
            ) as client:
                async with client.pipeline(transaction=True) as pipeline:
                    for name, items in rankings.items():
                        payload = json.dumps([asdict(item) for item in items], default=str)
                        pipeline.set(f"{self.prefix}:v{version}:{name}", payload, ex=self.ttl)
                    pipeline.set(f"{self.prefix}:current", version, ex=self.ttl)
                    await pipeline.execute()
        except RedisError as exc:
            raise CacheUnavailable("Ranking cache unavailable") from exc
