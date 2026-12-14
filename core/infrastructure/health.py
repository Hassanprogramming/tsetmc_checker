from collections.abc import Awaitable
from dataclasses import dataclass, field
from typing import cast

from psycopg import AsyncConnection
from redis.asyncio import Redis


@dataclass(frozen=True, slots=True)
class PostgresHealthProbe:
    host: str
    port: int
    dbname: str
    user: str
    password: str = field(repr=False)

    async def check(self) -> bool:
        async with await AsyncConnection.connect(
            host=self.host,
            port=self.port,
            dbname=self.dbname,
            user=self.user,
            password=self.password,
            connect_timeout=3,
            autocommit=True,
        ) as connection:
            async with connection.cursor() as cursor:
                await cursor.execute("SELECT 1")
                return await cursor.fetchone() == (1,)


@dataclass(frozen=True, slots=True)
class RedisHealthProbe:
    url: str = field(repr=False)

    async def check(self) -> bool:
        async with Redis.from_url(self.url, socket_connect_timeout=2, socket_timeout=2) as client:
            # redis shares this command's annotation with its synchronous client.
            return await cast(Awaitable[bool], client.ping())
