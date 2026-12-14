from collections.abc import Awaitable
from dataclasses import dataclass, field
from typing import cast
from uuid import uuid4

from redis.asyncio import Redis

RELEASE = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


@dataclass
class RedisLock:
    client: Redis
    key: str
    ttl: int = 150
    token: str = field(default_factory=lambda: uuid4().hex)

    async def acquire(self) -> bool:
        return bool(await self.client.set(self.key, self.token, nx=True, ex=self.ttl))

    async def release(self) -> bool:
        return bool(
            await cast(Awaitable[object], self.client.eval(RELEASE, 1, self.key, self.token))
        )
