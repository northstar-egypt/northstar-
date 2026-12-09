"""In-memory sign-in rate limiting per normalized email and per client IP address.

Prevents repeated password-guessing attempts on `POST /auth/login` by locking an email or
client IP briefly after repeated failures. Uses an injectable monotonic clock so tests can
advance time deterministically without sleeping.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict
from collections.abc import Callable


def normalize_email(email: str) -> str:
    """Normalize an email address for consistent rate-limit keying."""
    return email.strip().lower()


class LoginRateLimiter:
    """Track failed sign-in attempts per email and per IP within a sliding window."""

    def __init__(
        self,
        *,
        email_limit: int = 5,
        ip_limit: int = 15,
        window_seconds: float = 300.0,
        lock_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.email_limit = email_limit
        self.ip_limit = ip_limit
        self.window_seconds = window_seconds
        self.lock_seconds = lock_seconds
        self.clock = clock
        self._email_failures: dict[str, list[float]] = defaultdict(list)
        self._ip_failures: dict[str, list[float]] = defaultdict(list)
        self._email_locked_until: dict[str, float] = {}
        self._ip_locked_until: dict[str, float] = {}

    def _prune(self, timestamps: list[float], now: float) -> list[float]:
        cutoff = now - self.window_seconds
        return [ts for ts in timestamps if ts > cutoff]

    def _active_lock(self, locks: dict[str, float], key: str, now: float) -> int | None:
        until = locks.get(key)
        if until is None:
            return None
        remaining = until - now
        if remaining <= 0:
            locks.pop(key, None)
            return None
        return max(1, math.ceil(remaining))

    def check(self, email: str, ip: str | None) -> int | None:
        """Return Retry-After seconds if the email or IP is currently locked, else None."""
        now = self.clock()
        norm_email = normalize_email(email)
        wait_email = self._active_lock(self._email_locked_until, norm_email, now)
        wait_ip = self._active_lock(self._ip_locked_until, ip, now) if ip else None
        if wait_email is None and wait_ip is None:
            return None
        return max(wait_email or 0, wait_ip or 0)

    def record_failure(self, email: str, ip: str | None) -> int | None:
        """Record a failed login attempt and lock the key if its threshold is reached."""
        now = self.clock()
        norm_email = normalize_email(email)

        email_hits = self._prune(self._email_failures[norm_email], now)
        email_hits.append(now)
        self._email_failures[norm_email] = email_hits
        if len(email_hits) >= self.email_limit:
            self._email_locked_until[norm_email] = now + self.lock_seconds
            self._email_failures.pop(norm_email, None)

        if ip:
            ip_hits = self._prune(self._ip_failures[ip], now)
            ip_hits.append(now)
            self._ip_failures[ip] = ip_hits
            if len(ip_hits) >= self.ip_limit:
                self._ip_locked_until[ip] = now + self.lock_seconds
                self._ip_failures.pop(ip, None)

        return self.check(norm_email, ip)

    def record_success(self, email: str) -> None:
        """Clear failed-attempt history and any lock for the signed-in email."""
        norm_email = normalize_email(email)
        self._email_failures.pop(norm_email, None)
        self._email_locked_until.pop(norm_email, None)

    def reset(self) -> None:
        """Clear all tracked failures and locks so each test starts clean."""
        self._email_failures.clear()
        self._ip_failures.clear()
        self._email_locked_until.clear()
        self._ip_locked_until.clear()


login_rate_limiter = LoginRateLimiter()
