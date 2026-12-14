import asyncio

from core.domain.health import HealthProbe, HealthReport


class CheckHealth:
    def __init__(self, database: HealthProbe, redis: HealthProbe, timeout_seconds: float) -> None:
        self._database = database
        self._redis = redis
        self._timeout_seconds = timeout_seconds

    async def _check(self, probe: HealthProbe) -> bool:
        try:
            async with asyncio.timeout(self._timeout_seconds):
                return await probe.check()
        except Exception:
            # Dependency failures produce unready responses without leaking secrets.
            # CancelledError inherits BaseException and still propagates.
            return False

    async def execute(self) -> HealthReport:
        database, redis = await asyncio.gather(
            self._check(self._database), self._check(self._redis)
        )
        return HealthReport(database=database, redis=redis)
