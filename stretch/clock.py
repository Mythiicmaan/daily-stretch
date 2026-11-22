"""Time. "Today" is the local date in the configured time zone; stored timestamps are UTC."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo


class Clock:
    def __init__(self, tz_name: str = ""):
        self.tz = ZoneInfo(tz_name) if tz_name else None

    def now(self) -> datetime:
        """Aware local time."""
        return datetime.now(self.tz).astimezone(self.tz) if self.tz else datetime.now().astimezone()

    def today(self) -> date:
        return self.now().date()

    def utcnow(self) -> datetime:
        """Naive UTC, for storing in SQLite."""
        return self.now().astimezone(UTC).replace(tzinfo=None)


class FixedClock(Clock):
    """A clock frozen at a given local time (tests and sample data)."""

    def __init__(self, when: datetime):
        super().__init__("")
        self.when = when if when.tzinfo else when.astimezone()

    def now(self) -> datetime:
        return self.when

    def advance(self, **kw) -> None:
        self.when = self.when + timedelta(**kw)
