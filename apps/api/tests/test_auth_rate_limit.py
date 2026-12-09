"""Tests for sign-in rate limiting on POST /auth/login (app/rate_limit.py).

Verifies per-email lockout, that many failures from one shared address (the Docker gateway)
lock nobody else out, deterministic lock expiry via an injectable clock, counter reset on
successful sign-in, email normalization (case and surrounding whitespace), an audit row for
every refused attempt, bounded memory, and correct counts under concurrent use.

Run from apps/api: `pytest -q tests/test_auth_rate_limit.py`.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.rate_limit import LoginRateLimiter, login_rate_limiter
from app.routers import auth as auth_router
from app.security import DEMO_PASSWORD


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Replace the rate limiter's monotonic clock with a controllable value."""
    now = [1000.0]
    original_clock = login_rate_limiter.clock
    login_rate_limiter.clock = lambda: now[0]
    yield now
    login_rate_limiter.clock = original_clock
    login_rate_limiter.reset()


def test_per_email_lockout_returns_429_with_retry_after(
    client: TestClient,
    world: dict[str, Any],
    fake_clock: list[float],
) -> None:
    coach = world["users"]["coach_a"]

    for _ in range(login_rate_limiter.email_limit):
        res = client.post(
            "/auth/login",
            json={"email": coach.email, "password": "wrong-password"},
        )
        assert res.status_code == 401

    locked = client.post(
        "/auth/login",
        json={"email": coach.email, "password": DEMO_PASSWORD},
    )
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) >= 1
    assert "too many failed sign-in attempts" in locked.json()["detail"].lower()


def test_failures_from_one_shared_address_lock_nobody_else_out(
    client: TestClient,
    world: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    fake_clock: list[float],
) -> None:
    # Behind Docker every browser request arrives from the network gateway, so one address
    # stands for every user. Many failed sign-ins from it must not lock anyone else out.
    monkeypatch.setattr(auth_router, "_ip", lambda _request: "172.18.0.1")

    for i in range(login_rate_limiter.email_limit * 4):
        res = client.post(
            "/auth/login",
            json={"email": f"attacker-{i}@test.invalid", "password": "wrong-password"},
        )
        assert res.status_code == 401

    ok = client.post(
        "/auth/login",
        json={"email": world["users"]["scout"].email, "password": DEMO_PASSWORD},
    )
    assert ok.status_code == 200


def test_lock_expires_after_lock_duration(
    client: TestClient,
    world: dict[str, Any],
    fake_clock: list[float],
) -> None:
    scout = world["users"]["scout"]

    for _ in range(login_rate_limiter.email_limit):
        client.post("/auth/login", json={"email": scout.email, "password": "wrong"})

    assert (
        client.post("/auth/login", json={"email": scout.email, "password": DEMO_PASSWORD}).status_code
        == 429
    )

    # Advance clock past the lock duration.
    fake_clock[0] += login_rate_limiter.lock_seconds + 1.0
    ok = client.post(
        "/auth/login",
        json={"email": scout.email, "password": DEMO_PASSWORD},
    )
    assert ok.status_code == 200


def test_successful_login_clears_per_email_failure_counter(
    client: TestClient,
    world: dict[str, Any],
    fake_clock: list[float],
) -> None:
    federation = world["users"]["federation"]

    for _ in range(login_rate_limiter.email_limit - 1):
        res = client.post(
            "/auth/login",
            json={"email": federation.email, "password": "wrong"},
        )
        assert res.status_code == 401

    ok = client.post(
        "/auth/login",
        json={"email": federation.email, "password": DEMO_PASSWORD},
    )
    assert ok.status_code == 200

    # Counter was cleared, so another (email_limit - 1) failures do not lock yet.
    for _ in range(login_rate_limiter.email_limit - 1):
        res = client.post(
            "/auth/login",
            json={"email": federation.email, "password": "wrong"},
        )
        assert res.status_code == 401


def test_email_normalization_prevents_case_or_whitespace_bypass(
    client: TestClient,
    world: dict[str, Any],
    fake_clock: list[float],
) -> None:
    admin = world["users"]["admin"]
    variants = [
        admin.email.upper(),
        f"  {admin.email}  ",
        admin.email.capitalize(),
        f"\t{admin.email.upper()}\n",
        admin.email,
    ]
    for variant in variants[: login_rate_limiter.email_limit]:
        res = client.post(
            "/auth/login",
            json={"email": variant, "password": "wrong"},
        )
        assert res.status_code == 401

    locked = client.post(
        "/auth/login",
        json={"email": f" {admin.email.upper()} ", "password": DEMO_PASSWORD},
    )
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) >= 1


def test_each_refused_sign_in_is_audited(
    client: TestClient,
    db,
    world: dict[str, Any],
    fake_clock: list[float],
) -> None:
    coach = world["users"]["coach_a"]
    for _ in range(login_rate_limiter.email_limit):
        client.post("/auth/login", json={"email": coach.email, "password": "wrong"})

    for _ in range(3):
        res = client.post("/auth/login", json={"email": coach.email, "password": DEMO_PASSWORD})
        assert res.status_code == 429

    rows = list(
        db.execute(select(AuditLog).where(AuditLog.action == "auth.login_throttled")).scalars()
    )
    assert len(rows) == 3
    for row in rows:
        assert row.entity_id == coach.id
        assert row.event_metadata["email"] == coach.email.lower()
        assert DEMO_PASSWORD not in str(row.event_metadata)


def test_emails_are_forgotten_once_their_window_passes() -> None:
    now = [0.0]
    limiter = LoginRateLimiter(max_tracked=100, clock=lambda: now[0])
    for i in range(100):
        limiter.record_failure(f"random-{i}@test.invalid")
    assert limiter.tracked() == 100

    # Once the window has passed, the next new email finds the table full and sweeps every
    # expired entry, not only the oldest one.
    now[0] += limiter.window_seconds + 1
    limiter.record_failure("next@test.invalid")
    assert limiter.tracked() == 1


def test_random_emails_cannot_grow_memory_without_bound() -> None:
    now = [0.0]
    limiter = LoginRateLimiter(max_tracked=100, clock=lambda: now[0])
    for i in range(5_000):
        limiter.record_failure(f"random-{i}@test.invalid")
    assert limiter.tracked() <= 100

    # Locks are bounded the same way.
    for i in range(500):
        for _ in range(limiter.email_limit):
            limiter.record_failure(f"locked-{i}@test.invalid")
    assert len(limiter._locked_until) <= 100
    assert len(limiter._failures) <= 100


def test_concurrent_failures_are_all_counted() -> None:
    limiter = LoginRateLimiter(email_limit=10_000, clock=lambda: 0.0)
    threads_n, per_thread = 8, 500
    start = threading.Barrier(threads_n)

    def fail() -> None:
        start.wait()
        for _ in range(per_thread):
            limiter.record_failure("target@test.invalid")

    threads = [threading.Thread(target=fail) for _ in range(threads_n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(limiter._failures["target@test.invalid"]) == threads_n * per_thread
