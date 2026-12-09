"""In-memory sign-in rate limiting, per normalized email.

Slows password guessing on `POST /auth/login`: after `email_limit` failed sign-ins for one
email within `window_seconds`, that email is locked for `lock_seconds` and every attempt on
it answers 429 with a Retry-After header, the right password included.

Why there is no per-address limit: in the Docker setup every browser request reaches the API
through the Docker network gateway, so `request.client.host` is the same address for every
user. A per-address limit would let anyone lock everyone out. Counting by the real client
address needs uvicorn behind a trusted reverse proxy (`--proxy-headers
--forwarded-allow-ips=<proxy>`); until the deployment has one, the per-address limit belongs
at that proxy (docs/deployment-checklist.md).

Limits that are known and accepted (docs/threat-model.md, "Known gaps"):
- The counts are in memory. They reset when the API restarts and are not shared between
  worker processes, so with N workers an attacker gets up to N times the limit.
- Anyone who knows an email can lock it for `lock_seconds` by failing on purpose. The lock is
  short so that this is a nuisance, not a denial of service.
- At most `max_tracked` emails are remembered. When full, expired entries are dropped first,
  then the oldest ones, so a flood of random emails cannot grow memory without bound.

The clock is injectable so tests can move time without sleeping. All state is guarded by one
lock, because `login` is a sync endpoint that FastAPI runs in a thread pool.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable


def normalize_email(email: str) -> str:
    """Normalize an email address for consistent rate-limit keying."""
    return email.strip().lower()


class LoginRateLimiter:
    """Track failed sign-in attempts per email within a sliding window."""

    def __init__(
        self,
        *,
        email_limit: int = 5,
        window_seconds: float = 300.0,
        lock_seconds: float = 60.0,
        max_tracked: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.email_limit = email_limit
        self.window_seconds = window_seconds
        self.lock_seconds = lock_seconds
        self.max_tracked = max_tracked
        self.clock = clock
        # Both dicts keep insertion order, and a key is re-inserted on every update, so the
        # first key is always the one touched longest ago.
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._mutex = threading.Lock()

    # -- internals (call with self._mutex held) ---------------------------------------------

    def _recent(self, key: str, now: float) -> list[float]:
        """The failures for `key` still inside the window. Drops the key when none are."""
        cutoff = now - self.window_seconds
        hits = [ts for ts in self._failures.get(key, ()) if ts > cutoff]
        if not hits:
            self._failures.pop(key, None)
        return hits

    def _lock_remaining(self, key: str, now: float) -> int | None:
        until = self._locked_until.get(key)
        if until is None:
            return None
        remaining = until - now
        if remaining <= 0:
            self._locked_until.pop(key, None)
            return None
        return max(1, math.ceil(remaining))

    def _make_room(self, now: float) -> None:
        """Keep each dict below `max_tracked`: drop expired entries, then the oldest."""
        if len(self._failures) >= self.max_tracked:
            cutoff = now - self.window_seconds
            for key in [k for k, hits in self._failures.items() if hits[-1] <= cutoff]:
                del self._failures[key]
            while len(self._failures) >= self.max_tracked:
                del self._failures[next(iter(self._failures))]
        if len(self._locked_until) >= self.max_tracked:
            for key in [k for k, until in self._locked_until.items() if until <= now]:
                del self._locked_until[key]
            while len(self._locked_until) >= self.max_tracked:
                del self._locked_until[next(iter(self._locked_until))]

    # -- public -----------------------------------------------------------------------------

    def check(self, email: str) -> int | None:
        """Return Retry-After seconds if the email is currently locked, else None."""
        key = normalize_email(email)
        with self._mutex:
            return self._lock_remaining(key, self.clock())

    def record_failure(self, email: str) -> int | None:
        """Record a failed sign-in and lock the email once it reaches the limit.

        Returns Retry-After seconds if the email is now locked, else None.
        """
        key = normalize_email(email)
        with self._mutex:
            now = self.clock()
            hits = self._recent(key, now)
            hits.append(now)
            self._failures.pop(key, None)
            if len(hits) >= self.email_limit:
                self._locked_until.pop(key, None)
                self._make_room(now)
                self._locked_until[key] = now + self.lock_seconds
            else:
                self._make_room(now)
                self._failures[key] = hits
            return self._lock_remaining(key, now)

    def record_success(self, email: str) -> None:
        """Clear the failure history and any lock for the signed-in email."""
        key = normalize_email(email)
        with self._mutex:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def tracked(self) -> int:
        """How many emails are remembered (failures or locks). For tests and monitoring."""
        with self._mutex:
            return len(self._failures.keys() | self._locked_until.keys())

    def reset(self) -> None:
        """Clear all tracked failures and locks so each test starts clean."""
        with self._mutex:
            self._failures.clear()
            self._locked_until.clear()


login_rate_limiter = LoginRateLimiter()
