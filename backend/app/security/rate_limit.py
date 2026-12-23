"""In-memory sliding-window login rate limiter."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException

from ..core.config import settings


class LoginRateLimiter:
    """Thread-safe sliding window rate limiter keyed by client identifier."""

    def __init__(self, max_attempts: int | None = None, window_sec: int | None = None) -> None:
        self.max_attempts = max_attempts or settings.LOGIN_RATE_LIMIT_MAX
        self.window_sec = window_sec or settings.LOGIN_RATE_LIMIT_WINDOW_SEC
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_and_record(self, key: str) -> None:
        """Record an attempt and raise HTTP 429 if rate limit is exceeded."""
        now = time.monotonic()
        cutoff = now - self.window_sec
        with self._lock:
            q = self._attempts[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_attempts:
                raise HTTPException(status_code=429, detail="Too many login attempts. Please wait and try again.")
            q.append(now)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._attempts.clear()
            else:
                self._attempts.pop(key, None)


login_rate_limiter = LoginRateLimiter()
