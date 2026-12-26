"""A clock for the harvest tests: sleeps are recorded and advance it instantly."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

START = datetime(2026, 10, 14, 12, 0, tzinfo=timezone.utc)


class FakeClock:
    """Sleeps are recorded and advance the clock instantly."""

    def __init__(self, start: datetime = START) -> None:
        self.start = start
        self.elapsed = 0.0
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        return self.start + timedelta(seconds=self.elapsed)

    def monotonic(self) -> float:
        return self.elapsed

    async def sleep(self, seconds: float) -> None:
        if seconds > 0:
            self.sleeps.append(seconds)
            self.elapsed += seconds
