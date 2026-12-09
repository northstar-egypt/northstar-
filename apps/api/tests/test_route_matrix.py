"""Complete route-level access matrix for all FastAPI endpoints.

Maps every registered `(METHOD, path)` pair on `app.main:app` to its expected access outcome
across all six caller profiles (`signed_out`, `coach_a`, `scout`, `federation`, `player_self`,
`admin`). Fails automatically if a route is added or removed without updating the table.

Evaluated with `pytest -v --basetemp=D:\\pytest-tmp tests/test_route_matrix.py` against
`northstar_test`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.main import app

CALLERS = ("signed_out", "coach_a", "scout", "federation", "player_self", "admin")

# Expected outcomes:
# - "allow": caller is permitted (status < 500 and not 401/403)
# - "unauth": unauthenticated caller rejected (401)
# - "forbidden": authenticated caller lacks role/permission (403)
# - "not_found": caller is scoped out and hidden via non-disclosure (404)
# - "auth_public": public auth endpoint (login/logout); never 403 or 5xx
ROUTE_MATRIX: dict[tuple[str, str], dict[str, str]] = {
    # Root and health
    ("GET", "/"): {c: "allow" for c in CALLERS},
    ("GET", "/health"): {c: "allow" for c in CALLERS},
    ("GET", "/health/db"): {c: "allow" for c in CALLERS},
    # Auth and dev
    ("POST", "/auth/login"): {c: "auth_public" for c in CALLERS},
    ("POST", "/auth/logout"): {c: "auth_public" for c in CALLERS},
    ("GET", "/me"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/dev/identities"): {c: "allow" for c in CALLERS},
    # Players and consent
    ("GET", "/players"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("POST", "/players"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("GET", "/squad/measuring-plan"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("POST", "/players/import/preview"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("POST", "/players/import"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/profile"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/summary"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/radar"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/submitted-seasons"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/pro-seasons"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/estimates"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/scouting-report"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/similar"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/academy-matches"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/age-curve"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("POST", "/players/{player_id}/measurements"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("POST", "/players/{player_id}/consent/withdraw"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "allow",
        "admin": "allow",
    },
    # Search, comparison, explore, assistant
    ("POST", "/search"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/compare"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/explore/scatter"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/explore/leaders"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("POST", "/assistant"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    # Match events
    ("GET", "/events"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("POST", "/events"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("DELETE", "/events/{event_id}"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("PUT", "/events/{event_id}/details"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/players/{player_id}/events"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    # Analysis, gaps, sports, oversight
    ("GET", "/analysis/{sport}/{key}"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/gaps"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/gaps/club/{club_id}"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/gaps/national"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/sports"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/test-day"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("GET", "/oversight"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("GET", "/oversight/strongest"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "allow",
    },
    # Results import
    ("POST", "/results/import/preview"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("POST", "/results/import"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "allow",
    },
    # Scout home and shortlist
    ("GET", "/home/scout"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/shortlist"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("PUT", "/shortlist/{player_id}"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("DELETE", "/shortlist/{player_id}"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    # Integrity board and merges
    ("GET", "/integrity/counts"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("GET", "/integrity/flags"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("POST", "/integrity/flags/{flag_id}/decision"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "allow",
    },
    ("POST", "/integrity/merges/{merged_id}/undo"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "allow",
    },
    # Diaspora submissions
    ("POST", "/submissions"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "forbidden",
    },
    ("GET", "/submissions/mine"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "forbidden",
    },
    ("GET", "/submissions"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/submissions/{submission_id}"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "allow",
    },
    ("PUT", "/submissions/{submission_id}"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "allow",
        "admin": "forbidden",
    },
    ("POST", "/submissions/{submission_id}/consent"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("POST", "/submissions/{submission_id}/decision"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "forbidden",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
}


def _registered_routes() -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in route.methods - {"HEAD", "OPTIONS"}:
            out.add((method, route.path))
    return out


def test_route_matrix_covers_every_registered_route() -> None:
    """Fail immediately if a route is added or removed without updating ROUTE_MATRIX."""
    registered = _registered_routes()
    listed = set(ROUTE_MATRIX.keys())
    missing = registered - listed
    extra = listed - registered
    assert not missing, f"Routes missing from ROUTE_MATRIX: {sorted(missing)}"
    assert not extra, f"Routes in ROUTE_MATRIX no longer exist: {sorted(extra)}"


def _resolve_path_and_request(
    method: str, path: str, world: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    adult_id = str(world["players"]["adult_a"].id)
    missing_uuid = str(uuid.uuid4())
    resolved = (
        path.replace("{player_id}", adult_id)
        .replace("{event_id}", missing_uuid)
        .replace("{flag_id}", missing_uuid)
        .replace("{merged_id}", missing_uuid)
        .replace("{submission_id}", missing_uuid)
        .replace("{club_id}", missing_uuid)
        .replace("{sport}", "football")
        .replace("{key}", "scoring")
    )

    kwargs: dict[str, Any] = {}
    if path == "/auth/login":
        kwargs["json"] = {"email": "nobody@test.invalid", "password": "wrong"}
    elif path == "/events" and method == "GET":
        kwargs["params"] = {"playerId": adult_id, "matchDate": "2026-01-01"}
    elif path == "/events" and method == "POST":
        kwargs["json"] = {
            "playerId": adult_id,
            "matchDate": "2026-01-01",
            "eventType": "shot",
            "outcome": "goal",
        }
    elif path == "/events/{event_id}/details":
        kwargs["json"] = {"details": {}}
    elif path == "/compare":
        kwargs["params"] = {"ids": adult_id}
    elif path == "/search":
        kwargs["json"] = {"query": "", "limit": 5, "offset": 0}
    elif path == "/assistant":
        kwargs["json"] = {"question": "show top strikers"}
    elif path == "/players" and method == "POST":
        kwargs["json"] = {
            "fullName": "Matrix Test Player",
            "dateOfBirth": "2000-01-01",
            "sex": "male",
            "nationality": ["EG"],
            "isEgyptEligible": True,
            "primarySport": "football",
            "tier": "pro",
            "position": "ST",
            "organizationId": str(world["orgs"]["a"].id),
            "consent": {"signed": True},
        }
    elif path in ("/players/import/preview", "/players/import"):
        kwargs["json"] = {
            "csv": "full_name,date_of_birth,primary_sport,consent_signed\n",
            "organizationId": str(world["orgs"]["a"].id),
        }
    elif path in ("/results/import/preview", "/results/import"):
        kwargs["json"] = {"csv": "date,event,player,opponent,sets_won,sets_lost\n"}
    elif path == "/players/{player_id}/measurements":
        kwargs["json"] = {
            "measuredAt": "2026-01-01",
            "metrics": [{"metric": "height_cm", "value": 175, "unit": "cm"}],
        }
    elif path == "/players/{player_id}/consent/withdraw":
        kwargs["json"] = {"purposes": ["analytics"]}
    elif path == "/shortlist/{player_id}" and method == "PUT":
        kwargs["json"] = {"note": "Matrix test"}
    elif path == "/integrity/flags/{flag_id}/decision":
        kwargs["json"] = {"decision": "dismissed", "reason": "Matrix test."}
    elif path == "/integrity/merges/{merged_id}/undo":
        kwargs["json"] = {"reason": "Matrix test."}
    elif path == "/submissions" and method in ("POST", "PUT"):
        kwargs["json"] = {}
    elif path == "/submissions/{submission_id}" and method == "PUT":
        kwargs["json"] = {}
    elif path == "/submissions/{submission_id}/consent":
        kwargs["json"] = {"signed": True}
    elif path == "/submissions/{submission_id}/decision":
        kwargs["json"] = {"action": "reject", "reason": "Matrix test."}

    return resolved, kwargs


@pytest.mark.parametrize(
    ("method", "path", "caller_key", "expected"),
    [
        (method, path, caller_key, expected)
        for (method, path), per_caller in sorted(ROUTE_MATRIX.items())
        for caller_key, expected in per_caller.items()
    ],
)
def test_route_access_matrix(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    world: dict[str, Any],
    method: str,
    path: str,
    caller_key: str,
    expected: str,
) -> None:
    resolved_path, kwargs = _resolve_path_and_request(method, path, world)
    headers = {} if caller_key == "signed_out" else auth(caller_key)
    response = client.request(method, resolved_path, headers=headers, **kwargs)

    if expected == "unauth":
        assert response.status_code == 401, (
            f"{method} {path} as {caller_key}: expected 401, got {response.status_code} ({response.text})"
        )
    elif expected == "forbidden":
        assert response.status_code == 403, (
            f"{method} {path} as {caller_key}: expected 403, got {response.status_code} ({response.text})"
        )
    elif expected == "not_found":
        assert response.status_code == 404, (
            f"{method} {path} as {caller_key}: expected 404, got {response.status_code} ({response.text})"
        )
    elif expected == "auth_public":
        assert response.status_code not in (403,) and response.status_code < 500, (
            f"{method} {path} as {caller_key}: unexpected {response.status_code} ({response.text})"
        )
    elif expected == "allow":
        assert response.status_code not in (401, 403) and response.status_code < 500, (
            f"{method} {path} as {caller_key}: expected allowed (<500, not 401/403), "
            f"got {response.status_code} ({response.text})"
        )
    else:
        pytest.fail(f"Unknown expectation {expected!r} in ROUTE_MATRIX")
