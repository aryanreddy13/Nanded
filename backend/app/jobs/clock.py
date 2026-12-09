"""Clocks for the watchdog. FakeClock lets tests and the demo (`--accelerate`) move time deterministically."""
from datetime import datetime, timedelta, timezone
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class FakeClock:
    """Starts at `start`; time moves only by advance() (speed scales each advance, for accelerated demos)."""

    def __init__(self, start: datetime, speed: float = 1.0):
        self._now = start if start.tzinfo else start.replace(tzinfo=timezone.utc)
        self.speed = speed

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> datetime:
        self._now += delta * self.speed
        return self._now


class OffsetClock:
    """System time plus a demo offset (DEMO_MODE only): lets a live demo jump forward without faking the OS clock."""

    def __init__(self):
        self.offset = timedelta(0)

    def now(self) -> datetime:
        return datetime.now(timezone.utc) + self.offset

    def advance(self, delta: timedelta) -> datetime:
        self.offset += delta
        return self.now()
