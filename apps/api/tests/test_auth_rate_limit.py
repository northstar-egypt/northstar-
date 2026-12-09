"""Tests for sign-in rate limiting on POST /auth/login.

Verifies per-email lockout, per-IP lockout across distinct emails, deterministic lock expiry
via an injectable clock, counter reset on successful sign-in, and email normalization
(case-insensitivity and surrounding whitespace).

Evaluated with `pytest -v --basetemp=D:\\pytest-tmp tests/test_auth_rate_limit.py` against
`northstar_test`.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.rate_limit import login_rate_limiter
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


def test_per_ip_lockout_blocks_across_different_emails(
    client: TestClient,
    world: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    fake_clock: list[float],
) -> None:
    current_ip = ["198.51.100.42"]
    monkeypatch.setattr(auth_router, "_ip", lambda _request: current_ip[0])

    for i in range(login_rate_limiter.ip_limit):
        res = client.post(
            "/auth/login",
            json={"email": f"attacker-{i}@test.invalid", "password": "wrong-password"},
        )
        assert res.status_code == 401

    blocked = client.post(
        "/auth/login",
        json={"email": world["users"]["scout"].email, "password": DEMO_PASSWORD},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1

    # A different client IP is unaffected.
    current_ip[0] = "198.51.100.99"
    other_ip = client.post(
        "/auth/login",
        json={"email": world["users"]["scout"].email, "password": DEMO_PASSWORD},
    )
    assert other_ip.status_code == 200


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
