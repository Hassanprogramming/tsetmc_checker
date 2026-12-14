import asyncio
from dataclasses import dataclass, field, replace
from datetime import timedelta
from uuid import uuid4

import jwt
import pytest
from django.conf import settings
from redis.asyncio import Redis

from core.domain.errors import Unauthorized
from identity.application.auth import Authentication
from identity.domain.entities import User
from identity.domain.tokens import TokenClaims
from identity.infrastructure.sessions import RedisSessionStore
from identity.infrastructure.tokens import JWTCodec
from tests.fakes import FakeUserRepository
from tests.test_ingestion import FixedClock


@dataclass
class MemorySessions:
    data: dict[int, tuple[str, str]] = field(default_factory=dict)

    async def start(self, user_id: int, sid: str, refresh_jti: str, ttl: int) -> None:
        self.data[user_id] = (sid, refresh_jti)

    async def matches(self, user_id: int, sid: str) -> bool:
        return self.data.get(user_id, (None, None))[0] == sid

    async def rotate(self, user_id: int, sid: str, old_jti: str, new_jti: str, ttl: int) -> bool:
        if self.data.get(user_id) != (sid, old_jti):
            return False
        self.data[user_id] = (sid, new_jti)
        return True

    async def end(self, user_id: int, sid: str) -> None:
        if await self.matches(user_id, sid):
            del self.data[user_id]


class PlainVerifier:
    async def verify(self, password: str, encoded: str | None) -> bool:
        return encoded == f"test:{password}"


async def test_auth_use_cases_with_fakes() -> None:
    clock, users, sessions = FixedClock(), FakeUserRepository(), MemorySessions()
    saved = await users.create(User(username="investor", password_hash="test:secret"))
    service = Authentication(
        users, PlainVerifier(), JWTCodec("x" * 64, clock), sessions, clock, 60, 3600
    )
    with pytest.raises(Unauthorized):
        await service.login("missing", "secret")
    with pytest.raises(Unauthorized):
        await service.login("investor", "wrong")
    first = await service.login("investor", "secret")
    assert await service.authenticate(first.access) == saved
    second = await service.login("investor", "secret")
    with pytest.raises(Unauthorized):
        await service.authenticate(first.access)
    rotated = await service.refresh(second.refresh)
    with pytest.raises(Unauthorized):
        await service.refresh(second.refresh)
    assert await service.authenticate(rotated.access) == saved
    await service.logout(rotated.access)
    with pytest.raises(Unauthorized):
        await service.authenticate(second.access)


def test_jwt_signature_time_types_and_required_claims() -> None:
    clock = FixedClock()
    codec = JWTCodec("a" * 64, clock)
    now = int(clock.now().timestamp())
    claims = TokenClaims("1", now + 60, now, uuid4().hex, uuid4().hex, "access")
    token = codec.encode(claims)
    assert codec.decode(token, "access") == claims
    with pytest.raises(Unauthorized):
        codec.decode(token, "refresh")
    with pytest.raises(Unauthorized):
        JWTCodec("b" * 64, clock).decode(token, "access")
    clock.instant += timedelta(seconds=60)
    with pytest.raises(Unauthorized):
        codec.decode(token, "access")
    for bad in (
        replace(claims, sub="0"),
        replace(claims, jti="invalid"),
        replace(claims, iat=now + 120),
    ):
        with pytest.raises(Unauthorized):
            codec.decode(codec.encode(bad), "access")
    with pytest.raises(Unauthorized):
        codec.decode(jwt.encode({"sub": "1"}, "a" * 64, algorithm="HS256"), "access")
    with pytest.raises(Unauthorized):
        codec.decode(jwt.encode({"sub": "1"}, "", algorithm="none"), "access")


@pytest.mark.integration
async def test_real_session_atomic_rotation_and_stale_logout() -> None:
    user_id = 9_000_000_000 + int(uuid4().hex[:8], 16)
    store = RedisSessionStore(settings.REDIS_URL)
    old_sid, new_sid, old_jti = uuid4().hex, uuid4().hex, uuid4().hex
    async with Redis.from_url(settings.REDIS_URL) as client:
        try:
            await store.start(user_id, old_sid, old_jti, 60)
            results = await asyncio.gather(
                store.rotate(user_id, old_sid, old_jti, uuid4().hex, 60),
                store.rotate(user_id, old_sid, old_jti, uuid4().hex, 60),
            )
            assert sorted(results) == [False, True]
            await store.start(user_id, new_sid, uuid4().hex, 60)
            await store.end(user_id, old_sid)
            assert await store.matches(user_id, new_sid)
            assert 0 < await client.ttl(f"active_sid:{user_id}") <= 60
        finally:
            await client.delete(*store.keys(user_id))
