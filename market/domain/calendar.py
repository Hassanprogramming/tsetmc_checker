"""Pure trading calendar; holiday dates are supplied through a repository boundary."""

from collections.abc import Mapping, Set
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from core.domain.clock import Clock
from core.domain.errors import DomainValidationError

TEHRAN = ZoneInfo("Asia/Tehran")


class TradingCalendar:
    def __init__(
        self,
        clock: Clock,
        *,
        weekend: frozenset[int] = frozenset({3, 4}),
        window_start: time = time(8, 55),
        window_end: time = time(18, 5),
        session_ends: Mapping[str, time] | None = None,
    ) -> None:
        if not weekend <= set(range(7)) or window_start > window_end:
            raise DomainValidationError("Invalid trading calendar configuration")
        self.clock = clock
        self.weekend = weekend
        self.window_start = window_start
        self.window_end = window_end
        self.session_ends = dict(session_ends or {"300": time(12, 30), "305": time(18)})

    def local_now(self) -> datetime:
        instant = self.clock.now()
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise DomainValidationError("Clock must return an aware datetime")
        return instant.astimezone(TEHRAN)

    def is_trading_day(self, day: date, holidays: Set[date] = frozenset()) -> bool:
        return day.weekday() not in self.weekend and day not in holidays

    def is_within_ingest_window(self, instant: datetime | None = None) -> bool:
        local = (instant or self.local_now()).astimezone(TEHRAN)
        return self.window_start <= local.time() <= self.window_end

    def session_end(self, group: str) -> time:
        return self.session_ends.get(group, time(12, 30))

    def is_session_closed(self, group: str, instant: datetime | None = None) -> bool:
        local = (instant or self.local_now()).astimezone(TEHRAN)
        return local.time() >= self.session_end(group)
