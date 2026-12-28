"""Simple rate limiting, kept in the backend's memory.

Every interview costs several calls to the AI provider, so a public site needs two guards:
  * a limit per visitor (identified by IP address), so one person cannot use up everything
  * a limit for the whole site per rolling 24 hours, so a flood of visitors cannot use up the free quota

The numbers can be changed with environment variables (see .env.example). The counters live in memory,
so they reset when the backend restarts, which is fine for protection against casual abuse.
"""
import math
import os
import threading
import time
from collections import deque

from fastapi import HTTPException, Request


class SlidingWindow:
    """Remembers when each key (an IP address, say) last did something, and allows at most `limit` times per window."""

    def __init__(self) -> None:
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window: float, now: float | None = None) -> int:
        """Record a hit and return 0 if it is allowed, otherwise the number of seconds to wait."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - window:  # forget hits that fell out of the window
                hits.popleft()
            if len(hits) >= limit:
                return max(1, math.ceil(hits[0] + window - now))
            hits.append(now)
            if len(self._hits) > 5000:  # tidy up so the dictionary cannot grow forever
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > now - window}
            return 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


starts = SlidingWindow()  # interviews started, per IP
answers = SlidingWindow()  # answers sent, per IP
daily = SlidingWindow()  # interviews started, whole site


def reset() -> None:
    for limiter in (starts, answers, daily):
        limiter.reset()


def _setting(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def client_ip(request: Request) -> str:
    """The visitor's real address. Caddy puts it first in X-Forwarded-For and nothing else can reach the backend."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _refuse(message: str, wait: int):
    raise HTTPException(429, message, headers={"Retry-After": str(wait)})


def limit_starts(request: Request) -> None:
    """FastAPI dependency for POST /api/sessions."""
    wait = starts.check(client_ip(request), _setting("RATE_LIMIT_STARTS_PER_HOUR", 10), 3600)
    if wait:
        _refuse(f"You've started a lot of interviews. Please try again in {math.ceil(wait / 60)} minute(s).", wait)
    wait = daily.check("site", _setting("DAILY_INTERVIEW_CAP", 300), 86400)
    if wait:
        _refuse("Prepdojo has reached its limit of free interviews for today. Please come back later.", wait)


def limit_answers(request: Request) -> None:
    """FastAPI dependency for POST /api/sessions/{id}/answer."""
    wait = answers.check(client_ip(request), _setting("RATE_LIMIT_ANSWERS_PER_MINUTE", 30), 60)
    if wait:
        _refuse(f"You're going too fast. Please wait {wait} second(s).", wait)
