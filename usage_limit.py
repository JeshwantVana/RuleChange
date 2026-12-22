"""App-wide daily cap on Gemini calls, shared by every visitor.

The count lives in server memory, so it is shared across all browser
sessions. It resets at midnight Pacific time. If the server restarts,
the count starts over at 0.
"""
import threading
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")
DAILY_LIMIT = 15
LIMIT_MESSAGE = "Daily limit reached. Try an example, or come back tomorrow."


def pacific_today(now: Optional[datetime] = None) -> date:
    now = now or datetime.now(PACIFIC)
    return now.astimezone(PACIFIC).date()


class DailyLimiter:
    def __init__(self, limit: int = DAILY_LIMIT):
        self.limit = limit
        self._lock = threading.Lock()
        self._day = pacific_today()
        self._count = 0

    def _roll_over(self, now: Optional[datetime]) -> None:
        today = pacific_today(now)
        if today != self._day:
            self._day = today
            self._count = 0

    def try_use(self, now: Optional[datetime] = None) -> bool:
        """Count one call. Returns False (and counts nothing) if the limit is reached."""
        with self._lock:
            self._roll_over(now)
            if self._count >= self.limit:
                return False
            self._count += 1
            return True

    def remaining(self, now: Optional[datetime] = None) -> int:
        with self._lock:
            self._roll_over(now)
            return max(self.limit - self._count, 0)
