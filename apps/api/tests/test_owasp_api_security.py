"""Systematic OWASP API Security Top 10 checks against the FastAPI application.

Covers seven security categories:
1. IDOR / BOLA (Broken Object Level Authorization)
2. Response field leakage (Sensitive Data Exposure)
3. Mass assignment (Broken Object Property Level Authorization)
4. Post-logout cookie reuse and account deactivation revocation
5. CSRF / Origin enforcement on cookie-authenticated writes
6. Oversized, malformed, and formula-injection bulk imports
7. Verbose error messages (stack trace / SQL / secret non-disclosure)

Run from apps/api: `pytest -q tests/test_owasp_api_security.py`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.security import DEMO_PASSWORD, SESSION_COOKIE

TODAY = date.today()


# ---------------------------------------------------------------------------
# 1. IDOR / BOLA
# ---------------------------------------------------------------------------


def test_idor_cross_org_coach_cannot_access_or_mutate_other_org_player(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    world: dict[str, Any],
) -> None:
    other_player_id = world["players"]["adult_b"].id
    for endpoint in (
        f"/players/{other_player_id}/profile",
        f"/players/{other_player_id}/radar",
        f"/players/{other_player_id}/age-curve",
        f"/players/{other_player_id}/events",
    ):
        assert client.get(endpoint, headers=auth("coach_a")).status_code == 404

    assert (
        client.post(
            f"/players/{other_player_id}/measurements",
            json={
                "measuredAt": TODAY.isoformat(),
                "metrics": [{"metric": "height_cm", "value": 180, "unit": "cm"}],
            },
            headers=auth("coach_a"),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/players/{other_player_id}/consent/withdraw",
            json={"purposes": ["analytics"]},
            headers=auth("coach_a"),
        ).status_code
        == 404
    )


def test_idor_scout_cannot_probe_unconsented_minor_across_endpoints(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    world: dict[str, Any],
) -> None:
    minor_id = world["players"]["minor_no_a"].id
    for endpoint in (
        f"/players/{minor_id}/profile",
        f"/players/{minor_id}/summary",
        f"/players/{minor_id}/radar",
        f"/players/{minor_id}/age-curve",
        f"/players/{minor_id}/scouting-report",
        f"/players/{minor_id}/events",
    ):
        assert client.get(endpoint, headers=auth("scout")).status_code == 404

    assert (
        client.put(
            f"/shortlist/{minor_id}",
            json={"note": "Trying to shortlist hidden minor"},
            headers=auth("scout"),
        ).status_code
        == 404
    )


def test_idor_player_cannot_read_other_player_or_other_users_submission(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    world: dict[str, Any],
) -> None:
    other_id = world["players"]["minor_ok_a"].id
    assert client.get(f"/players/{other_id}/profile", headers=auth("player_self")).status_code == 404

    created = client.post(
        "/submissions",
        json={
            "fullName": "Invented Diaspora Wing",
            "dateOfBirth": (TODAY - timedelta(days=int(21 * 365.25))).isoformat(),
            "sex": "male",
            "nationality": ["EG", "FR"],
            "eligibilityBasis": "egyptian_nationality",
            "position": "RW",
            "clubName": "FC Invented Lyon",
            "clubCountry": "FR",
            "competition": "Invented League",
            "sourceUrl": "https://example.org/fc-invented-lyon/squad",
            "note": "",
            "seasons": [],
            "consent": {"signed": True},
        },
        headers=auth("scout"),
    )
    assert created.status_code == 201, created.text
    sub_id = created.json()["id"]
    assert client.get(f"/submissions/{sub_id}", headers=auth("player_self")).status_code == 404


# ---------------------------------------------------------------------------
# 2. Response field leakage
# ---------------------------------------------------------------------------


def test_response_field_leakage_auth_and_withheld_search(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    world: dict[str, Any],
) -> None:
    me_body = client.get("/me", headers=auth("coach_a")).json()
    assert "password" not in me_body
    assert "passwordHash" not in me_body
    assert "password_hash" not in me_body

    search_body = client.post(
        "/search",
        json={"query": "", "limit": 50, "offset": 0},
        headers=auth("scout"),
    ).json()
    withheld = [r for r in search_body["results"] if r.get("withheld")]
    assert withheld, "Expected minor_no_a/minor_no_b to appear as withheld cards"
    for card in withheld:
        assert card.get("fullName") in (None, "")
        assert card.get("knownAs") is None
        assert card.get("dateOfBirth") is None
        assert card.get("organizationName") is None

    own_profile = client.get(
        f"/players/{world['players']['adult_a'].id}/profile",
        headers=auth("player_self"),
    ).json()
    assert own_profile.get("flags") == []


# ---------------------------------------------------------------------------
# 3. Mass assignment
# ---------------------------------------------------------------------------


def test_mass_assignment_cannot_override_server_derived_fields(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
) -> None:
    minor_dob = (TODAY - timedelta(days=int(15 * 365.25))).isoformat()
    created = client.post(
        "/players",
        json={
            "fullName": "Mass Assign Youth",
            "dateOfBirth": minor_dob,
            "sex": "male",
            "nationality": ["EG"],
            "isEgyptEligible": True,
            "primarySport": "football",
            "tier": "youth",
            "position": "CM",
            "consent": {"signed": True, "guardianName": "Parent Name"},
            # Unexpected fields that a client must not be able to force:
            "isMinor": False,
            "status": "archived",
            "role": "admin",
        },
        headers=auth("coach_a"),
    )
    assert created.status_code == 201, created.text
    player = created.json()["player"]
    assert player["isMinor"] is True
    assert player["status"] == "active"

    sub = client.post(
        "/submissions",
        json={
            "fullName": "Mass Assign Diaspora",
            "dateOfBirth": (TODAY - timedelta(days=int(22 * 365.25))).isoformat(),
            "sex": "male",
            "nationality": ["EG", "IT"],
            "eligibilityBasis": "egyptian_nationality",
            "position": "CB",
            "clubName": "FC Invented Roma",
            "clubCountry": "IT",
            "competition": "Invented Serie",
            "sourceUrl": "https://example.org/fc-invented-roma/squad",
            "note": "",
            "seasons": [],
            "consent": {"signed": True},
            # Unexpected review fields:
            "status": "approved",
            "reviewReason": "Self-approved",
        },
        headers=auth("scout"),
    )
    assert sub.status_code == 201, sub.text
    assert sub.json()["status"] == "pending"
    assert sub.json()["reviewReason"] is None


# ---------------------------------------------------------------------------
# 4. Post-logout cookie reuse & account deactivation
# ---------------------------------------------------------------------------


def test_post_logout_cookie_reuse_and_deactivation_revocation(
    client: TestClient,
    db: Session,
    world: dict[str, Any],
) -> None:
    coach = world["users"]["coach_a"]
    login_res = client.post(
        "/auth/login",
        json={"email": coach.email, "password": DEMO_PASSWORD},
    )
    assert login_res.status_code == 200, login_res.text
    stolen_cookie = login_res.cookies.get(SESSION_COOKIE)
    assert stolen_cookie

    logout_res = client.post("/auth/logout", cookies={SESSION_COOKIE: stolen_cookie})
    assert logout_res.status_code == 204

    # Already a known gap, not a new finding: docs/threat-model.md, "Authentication and
    # sessions", Known gaps, "A stolen token cannot be revoked early". The token is stateless,
    # so a copied cookie stays valid until it expires unless the account is deactivated.
    reused = client.get("/me", cookies={SESSION_COOKIE: stolen_cookie})
    assert reused.status_code == 200

    # Deactivating the account in DB stops the copied cookie on the very next request.
    coach.is_active = False
    db.flush()
    after_disable = client.get("/me", cookies={SESSION_COOKIE: stolen_cookie})
    assert after_disable.status_code == 401


# ---------------------------------------------------------------------------
# 5. CSRF / Origin check
# ---------------------------------------------------------------------------


def test_csrf_foreign_origin_blocks_cookie_writes_but_allows_safe_reads(
    client: TestClient,
    world: dict[str, Any],
) -> None:
    scout = world["users"]["scout"]
    login_res = client.post(
        "/auth/login",
        json={"email": scout.email, "password": DEMO_PASSWORD},
    )
    assert login_res.status_code == 200
    cookie = login_res.cookies.get(SESSION_COOKIE)
    assert cookie

    # Safe GET with foreign Origin is allowed.
    get_res = client.get(
        "/me",
        cookies={SESSION_COOKIE: cookie},
        headers={"Origin": "https://evil.example"},
    )
    assert get_res.status_code == 200

    # State-changing PUT with foreign Origin is refused with 403.
    put_res = client.put(
        f"/shortlist/{world['players']['adult_a'].id}",
        json={"note": "CSRF attempt"},
        cookies={SESSION_COOKIE: cookie},
        headers={"Origin": "https://evil.example"},
    )
    assert put_res.status_code == 403


# ---------------------------------------------------------------------------
# 6. Oversized / malformed / formula-injection bulk imports
# ---------------------------------------------------------------------------


# The import template's own columns (apps/api/app/services/imports.py, COLUMNS), so each case
# below reaches the check it is about instead of stopping at the header.
_TEMPLATE = "full_name,date_of_birth,sport,gender,position,consent_signed,guardian_name"
_BOY_BORN = (TODAY - timedelta(days=int(13 * 365.25))).isoformat()


def test_bulk_import_control_case_is_read_past_the_header(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
) -> None:
    # Without this, every case below could be refused at the header for the same wrong reason.
    ok = client.post(
        "/players/import/preview",
        json={"csv": f"{_TEMPLATE}\nMatrix Invented Boy,{_BOY_BORN},football,male,ST,yes,A Guardian\n"},
        headers=auth("coach_a"),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["fileProblems"] == []
    assert ok.json()["counts"]["ready"] == 1


def test_bulk_import_rejects_an_oversized_file(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
) -> None:
    oversized = f"{_TEMPLATE}\n" + ("a" * 1_000_050)
    res = client.post("/players/import", json={"csv": oversized}, headers=auth("coach_a"))
    assert res.status_code == 422
    (error,) = res.json()["detail"]
    assert error["loc"] == ["body", "csv"]
    assert error["type"] == "string_too_long"


def test_bulk_import_rejects_an_unknown_column(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
) -> None:
    unknown_col = (
        f"{_TEMPLATE},hacker_col\nMatrix Invented Boy,{_BOY_BORN},football,male,ST,yes,A Guardian,1\n"
    )
    res = client.post("/players/import", json={"csv": unknown_col}, headers=auth("coach_a"))
    assert res.status_code == 422
    problems = res.json()["detail"]["problems"]
    # Only the column added for this test is named: the template's columns are all accepted.
    assert problems == ["Unknown column(s): hacker_col. Use the template's column names."]


def test_bulk_import_refuses_a_formula_cell(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    db: Session,
) -> None:
    from sqlalchemy import func, select

    from app.models.player import Player

    formula_csv = f"{_TEMPLATE}\n=CMD|' /C calc'!A0,{_BOY_BORN},football,male,ST,yes,A Guardian\n"
    res = client.post("/players/import", json={"csv": formula_csv}, headers=auth("coach_a"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["fileProblems"] == []
    assert body["counts"] == {"created": 0, "skipped": 0, "rejected": 1}
    (row,) = body["rows"]
    assert row["status"] == "rejected"
    assert row["problems"] == [
        "full_name starts like a spreadsheet formula (\"=CMD|' /C ca\"). Remove the leading "
        "character."
    ]
    saved = db.execute(
        select(func.count()).select_from(Player).where(Player.full_name.like("=CMD%"))
    ).scalar_one()
    assert saved == 0


# Finding 1 (docs/threat-model.md), fixed: the import routes check the caller's role before
# they read the body, so a role that may not import learns nothing about what to send.
_IMPORT_ROUTES = {
    "/players/import/preview": ("scout", "federation", "player_self"),
    "/players/import": ("scout", "federation", "player_self"),
    "/results/import/preview": ("coach_a", "scout", "player_self"),
    "/results/import": ("coach_a", "scout", "player_self"),
}
_BAD_BODIES = {
    "no body": {},
    "empty object": {"json": {}},
    "csv of the wrong type": {"json": {"csv": 5}},
    "csv missing, other fields sent": {"json": {"organizationId": str(uuid.uuid4())}},
}


@pytest.mark.parametrize("path", sorted(_IMPORT_ROUTES))
@pytest.mark.parametrize("body", sorted(_BAD_BODIES))
def test_bulk_import_refuses_a_disallowed_role_before_reading_the_body(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    path: str,
    body: str,
) -> None:
    kwargs = dict(_BAD_BODIES[body])
    extra_headers = kwargs.pop("headers", {})
    for who in _IMPORT_ROUTES[path]:
        res = client.post(path, headers={**auth(who), **extra_headers}, **kwargs)
        assert res.status_code == 403, f"{path} as {who} with {body}: {res.status_code} {res.text}"
        assert "csv" not in res.text.lower(), res.text


@pytest.mark.parametrize("path", sorted(_IMPORT_ROUTES))
def test_bulk_import_body_that_is_not_json_names_no_field(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    path: str,
) -> None:
    # FastAPI decodes the JSON before any dependency runs, on every route (require_reviewer
    # behaves the same). A body that is not JSON at all is therefore a 422 even for a role
    # that may not import, but a generic one: it says the JSON could not be read and names
    # no field of the route, so it tells the caller nothing about what to send.
    for who in _IMPORT_ROUTES[path]:
        res = client.post(
            path, content=b"not json",
            headers={**auth(who), "Content-Type": "application/json"},
        )
        assert res.status_code == 422
        (error,) = res.json()["detail"]
        assert error["type"] == "json_invalid"
        assert "csv" not in res.text.lower()


@pytest.mark.parametrize("path, who", [
    ("/players/import/preview", "coach_a"),
    ("/results/import/preview", "federation"),
])
def test_bulk_import_still_validates_the_body_for_an_allowed_role(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    path: str,
    who: str,
) -> None:
    # The same bad body from a role that may import is still a 422 that names the field.
    res = client.post(path, json={}, headers=auth(who))
    assert res.status_code == 422
    assert res.json()["detail"][0]["loc"] == ["body", "csv"]


# ---------------------------------------------------------------------------
# 7. Verbose error messages
# ---------------------------------------------------------------------------


def test_error_responses_do_not_leak_internal_details(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
) -> None:
    responses = [
        client.post("/auth/login", json={"email": "x@test.invalid", "password": "wrong"}),
        client.get(f"/players/{uuid.uuid4()}/profile", headers=auth("scout")),
        client.get("/oversight", headers=auth("scout")),
        client.get("/players/not-a-uuid/profile", headers=auth("admin")),
    ]
    sensitive_markers = ("traceback", "sqlalchemy", "psycopg", "select ", "jwt_secret", "footystats")
    for res in responses:
        assert res.status_code in (401, 403, 404, 422)
        lowered = res.text.lower()
        for marker in sensitive_markers:
            assert marker not in lowered, f"Leaked {marker!r} in {res.status_code} response: {res.text}"
