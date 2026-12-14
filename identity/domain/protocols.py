from typing import Protocol

from identity.domain.entities import User


class UserRepository(Protocol):
    async def create(self, user: User) -> User:
        """Persist a pre-hashed password; raise EntityConflict for a duplicate username."""

    async def get(self, user_id: int) -> User:
        """Raise EntityNotFound for a missing ID."""

    async def get_by_username(self, username: str) -> User:
        """Case-sensitive lookup, including inactive users; raise EntityNotFound if absent."""
