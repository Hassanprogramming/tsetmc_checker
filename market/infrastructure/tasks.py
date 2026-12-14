import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Any

import structlog
from asgiref.sync import sync_to_async
from celery import shared_task
from django.conf import settings
from django.db import OperationalError, connections
from redis.asyncio import Redis
from redis.exceptions import RedisError
from structlog.contextvars import bound_contextvars

from core.container import build_ingest, build_prune, build_reconcile
from core.domain.errors import CacheUnavailable, TransientProviderError
from market.infrastructure.lock import RedisLock

logger = structlog.stdlib.get_logger(__name__)


async def run_locked(operation: Callable[[], Awaitable[object]]) -> object:
    async with Redis.from_url(
        settings.REDIS_URL, socket_connect_timeout=3, socket_timeout=3
    ) as client:
        lock = RedisLock(client, "market:ingestion:lock")
        if not await lock.acquire():
            await logger.ainfo("market_task_skipped", reason="lock_held")
            return {"reason": "lock_held"}
        try:
            result = await operation()
            await logger.ainfo("market_task_completed", result=result)
            return result
        except Exception as exc:
            await logger.aerror("market_task_failed", reason=type(exc).__name__)
            raise
        finally:
            try:
                await lock.release()
            finally:
                await sync_to_async(connections.close_all, thread_sensitive=True)()


@shared_task(
    bind=True,
    name="market.ingest_market_data",
    acks_late=True,
    reject_on_worker_lost=True,
    soft_time_limit=100,
    time_limit=120,
    autoretry_for=(TransientProviderError, OperationalError, RedisError, CacheUnavailable),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def ingest_market_data(self: Any) -> object:
    async def execute() -> object:
        return asdict(await build_ingest().execute())

    with bound_contextvars(task_id=self.request.id):
        return asyncio.run(run_locked(execute))


@shared_task(
    bind=True,
    name="market.prune_old_snapshots",
    acks_late=True,
    soft_time_limit=100,
    time_limit=120,
    autoretry_for=(OperationalError, RedisError),
    retry_backoff=True,
    max_retries=3,
)
def prune_old_snapshots(self: Any) -> object:
    with bound_contextvars(task_id=self.request.id):
        return asyncio.run(run_locked(build_prune().execute))


@shared_task(
    bind=True,
    name="market.reconcile_daily_closing",
    acks_late=True,
    soft_time_limit=100,
    time_limit=120,
    autoretry_for=(OperationalError, RedisError),
    retry_backoff=True,
    max_retries=3,
)
def reconcile_daily_closing(self: Any) -> object:
    with bound_contextvars(task_id=self.request.id):
        return asyncio.run(run_locked(build_reconcile().execute))
