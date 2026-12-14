from uuid import uuid4

from core.domain.clock import Clock
from core.domain.errors import EntityNotFound, Unauthorized
from identity.domain.entities import User
from identity.domain.protocols import PasswordVerifier, SessionStore, TokenCodec, UserRepository
from identity.domain.tokens import TokenClaims, TokenPair


class Authentication:
    def __init__(
        self,
        users: UserRepository,
        passwords: PasswordVerifier,
        tokens: TokenCodec,
        sessions: SessionStore,
        clock: Clock,
        access_ttl: int,
        refresh_ttl: int,
    ) -> None:
        self.users, self.passwords, self.tokens, self.sessions = users, passwords, tokens, sessions
        self.clock, self.access_ttl, self.refresh_ttl = clock, access_ttl, refresh_ttl

    def _pair(self, user_id: int, sid: str, refresh_jti: str) -> TokenPair:
        now = int(self.clock.now().timestamp())
        access = TokenClaims(str(user_id), now + self.access_ttl, now, uuid4().hex, sid, "access")
        refresh = TokenClaims(
            str(user_id), now + self.refresh_ttl, now, refresh_jti, sid, "refresh"
        )
        return TokenPair(self.tokens.encode(access), self.tokens.encode(refresh))

    async def login(self, username: str, password: str) -> TokenPair:
        try:
            user = await self.users.get_by_username(username)
        except EntityNotFound:
            user = None
        valid = await self.passwords.verify(password, user.password_hash if user else None)
        if not valid or user is None or not user.is_active or user.id is None:
            raise Unauthorized("Invalid credentials")
        sid, jti = uuid4().hex, uuid4().hex
        pair = self._pair(user.id, sid, jti)
        await self.sessions.start(user.id, sid, jti, self.refresh_ttl)
        return pair

    async def _user(self, user_id: int) -> User:
        try:
            user = await self.users.get(user_id)
        except EntityNotFound as exc:
            raise Unauthorized("Invalid session") from exc
        if not user.is_active:
            raise Unauthorized("Invalid session")
        return user

    async def authenticate(self, token: str) -> User:
        claims = self.tokens.decode(token, "access")
        user_id = int(claims.sub)
        if not await self.sessions.matches(user_id, claims.sid):
            raise Unauthorized("Invalid session")
        return await self._user(user_id)

    async def refresh(self, token: str) -> TokenPair:
        claims = self.tokens.decode(token, "refresh")
        user_id = int(claims.sub)
        await self._user(user_id)
        jti = uuid4().hex
        pair = self._pair(user_id, claims.sid, jti)
        if not await self.sessions.rotate(user_id, claims.sid, claims.jti, jti, self.refresh_ttl):
            raise Unauthorized("Invalid refresh token")
        return pair

    async def logout(self, token: str) -> None:
        claims = self.tokens.decode(token, "access")
        await self.sessions.end(int(claims.sub), claims.sid)
