from collections.abc import AsyncIterator

import pytest
from asgiref.sync import sync_to_async
from django.db import connections

from core.container import (
    MarketRepositories,
    build_market_repositories,
    build_user_repository,
)
from identity.domain.protocols import UserRepository
from tests.fakes import FakeUserRepository, fake_market_repositories

BACKENDS = [
    "fake",
    pytest.param(
        "postgres", marks=[pytest.mark.integration, pytest.mark.django_db(transaction=True)]
    ),
]


@pytest.fixture(autouse=True)
async def close_async_database_connections(request: pytest.FixtureRequest) -> AsyncIterator[None]:
    yield
    if request.node.get_closest_marker("django_db") is not None:
        # Async ORM work uses a thread-local connection outside the test runner's
        # thread. Close it in that same thread before Django flushes/drops the DB.
        await sync_to_async(connections.close_all, thread_sensitive=True)()


@pytest.fixture(params=BACKENDS)
def repositories(request: pytest.FixtureRequest) -> MarketRepositories:
    if request.param == "postgres":
        request.getfixturevalue("transactional_db")
        return build_market_repositories()
    return fake_market_repositories()


@pytest.fixture(params=BACKENDS)
def users(request: pytest.FixtureRequest) -> UserRepository:
    if request.param == "postgres":
        request.getfixturevalue("transactional_db")
        return build_user_repository()
    return FakeUserRepository()
