from typing import Protocol

from identity.domain.entities import User
from identity.domain.tokens import TokenClaims, TokenType


class UserRepository(Protocol):
    async def create(self, user: User) -> User:
        """Persist a pre-hashed password; raise EntityConflict for a duplicate username."""

    async def get(self, user_id: int) -> User:
        """Raise EntityNotFound for a missing ID."""

    async def get_by_username(self, username: str) -> User:
        """Case-sensitive lookup, including inactive users; raise EntityNotFound if absent."""


class PasswordVerifier(Protocol):
    async def verify(self, password: str, encoded: str | None) -> bool:
        """Check a password safely; missing users still incur hashing work."""


class TokenCodec(Protocol):
    def encode(self, claims: TokenClaims) -> str:
        """Sign claims with the configured algorithm."""

    def decode(self, token: str, expected_type: TokenType) -> TokenClaims:
        """Validate signature, required claims, timestamps and token type."""


class SessionStore(Protocol):
    async def start(self, user_id: int, sid: str, refresh_jti: str, ttl: int) -> None:
        """Atomically replace a user's active session and refresh JTI."""

    async def matches(self, user_id: int, sid: str) -> bool:
        """Whether this SID is currently active; dependency errors fail closed."""

    async def rotate(self, user_id: int, sid: str, old_jti: str, new_jti: str, ttl: int) -> bool:
        """Atomically compare and replace refresh JTI, retaining SID."""

    async def end(self, user_id: int, sid: str) -> None:
        """Delete only the matching active session, never a later login."""
