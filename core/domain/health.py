from dataclasses import dataclass
from typing import Protocol


class HealthProbe(Protocol):
    async def check(self) -> bool:
        """Return whether the dependency can serve requests."""


@dataclass(frozen=True, slots=True)
class HealthReport:
    database: bool
    redis: bool

    @property
    def ready(self) -> bool:
        return self.database and self.redis
