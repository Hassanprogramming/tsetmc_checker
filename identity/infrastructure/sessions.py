from collections.abc import Awaitable
from typing import cast

from redis.asyncio import Redis
from redis.exceptions import RedisError

from core.domain.errors import ServiceUnavailable

ROTATE = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] or redis.call('GET', KEYS[2]) ~= ARGV[2] then
    return 0
end
redis.call('SET', KEYS[2], ARGV[3], 'EX', ARGV[4])
redis.call('EXPIRE', KEYS[1], ARGV[4])
return 1
"""
END = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    redis.call('DEL', KEYS[1], KEYS[2])
end
return 1
"""


class RedisSessionStore:
    def __init__(self, url: str) -> None:
        self.url = url

    @staticmethod
    def keys(user_id: int) -> tuple[str, str]:
        return f"active_sid:{user_id}", f"refresh_jti:{user_id}"

    async def start(self, user_id: int, sid: str, refresh_jti: str, ttl: int) -> None:
        try:
            async with Redis.from_url(
                self.url, socket_connect_timeout=2, socket_timeout=2
            ) as client:
                async with client.pipeline(transaction=True) as pipe:
                    active, refresh = self.keys(user_id)
                    pipe.set(active, sid, ex=ttl)
                    pipe.set(refresh, refresh_jti, ex=ttl)
                    await pipe.execute()
        except RedisError as exc:
            raise ServiceUnavailable("Session store unavailable") from exc

    async def matches(self, user_id: int, sid: str) -> bool:
        try:
            async with Redis.from_url(
                self.url, socket_connect_timeout=2, socket_timeout=2
            ) as client:
                value = await client.get(self.keys(user_id)[0])
                return bool(value == sid.encode())
        except RedisError as exc:
            raise ServiceUnavailable("Session store unavailable") from exc

    async def rotate(self, user_id: int, sid: str, old_jti: str, new_jti: str, ttl: int) -> bool:
        try:
            async with Redis.from_url(
                self.url, socket_connect_timeout=2, socket_timeout=2
            ) as client:
                result = await cast(
                    Awaitable[object],
                    client.eval(ROTATE, 2, *self.keys(user_id), sid, old_jti, new_jti, ttl),
                )
                return bool(result)
        except RedisError as exc:
            raise ServiceUnavailable("Session store unavailable") from exc

    async def end(self, user_id: int, sid: str) -> None:
        try:
            async with Redis.from_url(
                self.url, socket_connect_timeout=2, socket_timeout=2
            ) as client:
                await cast(Awaitable[object], client.eval(END, 2, *self.keys(user_id), sid))
        except RedisError as exc:
            raise ServiceUnavailable("Session store unavailable") from exc
