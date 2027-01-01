"""Complete route-level access matrix for all FastAPI endpoints.

Maps every registered `(METHOD, path)` pair on `app.main:app` to its expected access outcome
across all six caller profiles (`signed_out`, `coach_a`, `scout`, `federation`, `player_self`,
`admin`). Fails automatically if a route is added or removed without updating the table.

Every request is one that works for an allowed caller: real ids from `world` and records made
for the test (a tagged event, an open flag, a real merge, submissions, a club with a season of
team stats, shortlist entries), and valid bodies. So "allow" means 2xx, not merely "not 401 or
403": a 404 or a 422 would hide whether access was ever checked.

Run from apps/api: `pytest -q tests/test_route_matrix.py`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

from app.main import app
from app.security import DEMO_PASSWORD

TODAY = date.today()
MATCH_DAY = TODAY - timedelta(days=3)

CALLERS = ("signed_out", "coach_a", "scout", "federation", "player_self", "admin")

# Expected outcomes:
# - "allow": caller is permitted and the request works (2xx)
# - "unauth": unauthenticated caller rejected (401)
# - "forbidden": authenticated caller lacks role/permission (403)
# - "not_found": the record is hidden from this caller (404), so the answer does not confirm
#   that it exists. Used only where hiding is the rule: another coach's tag, another user's
#   submission or saved moment, a second player that a player account may not open.
# - "no_club": the caller passed access control but has no club, and this route lists one
#   club's matches (400, "your account has none"). Asserted by its message, not its status alone.
ROUTE_MATRIX: dict[tuple[str, str], dict[str, str]] = {
    # Root and health
    ("GET", "/"): {c: "allow" for c in CALLERS},
    ("GET", "/health"): {c: "allow" for c in CALLERS},
    ("GET", "/health/db"): {c: "allow" for c in CALLERS},
    # Auth and dev
    # Public: signing in (with a real account) and out works with or without a session.
    ("POST", "/auth/login"): {c: "allow" for c in CALLERS},
    ("POST", "/auth/logout"): {c: "allow" for c in CALLERS},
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
    ("GET", "/players/{player_id}/release-check"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("POST", "/players/{player_id}/release-check/decisions"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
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
        "player_self": "not_found",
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
        "player_self": "forbidden",
        "admin": "allow",
    },
    # Match events
    ("GET", "/events"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "no_club",
        "federation": "no_club",
        "player_self": "allow",
        "admin": "no_club",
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
        "scout": "not_found",
        "federation": "not_found",
        "player_self": "not_found",
        "admin": "allow",
    },
    ("PUT", "/events/{event_id}/details"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "not_found",
        "federation": "not_found",
        "player_self": "not_found",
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
    # The club home page: coaches (their own club only, test_club_home.py), scouts, federation.
    ("GET", "/clubs"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/clubs/{club_id}"): {
        "signed_out": "unauth",
        "coach_a": "not_found",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/clubs/{club_id}/next"): {
        "signed_out": "unauth",
        "coach_a": "not_found",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    # Match insights (require_scouting, like the gaps): scouts and federation staff.
    ("GET", "/insights"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/insights/club/{club_id}"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    # Match video analysis (require_video): coaches, scouts and federation staff.
    ("GET", "/video"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/video/{video_id}"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/video/{video_id}/replay"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    # The matrix's clip has no file, so whoever is allowed in gets a 404. Playing it: test_video.py.
    ("GET", "/video/{video_id}/file"): {
        "signed_out": "unauth",
        "coach_a": "not_found",
        "scout": "not_found",
        "federation": "not_found",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/video/{video_id}/moment"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/video/{video_id}/freeze"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    # Saved moments: whoever may read match video keeps their own (services/video_marks.py).
    ("GET", "/video/{video_id}/marks"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("POST", "/video/{video_id}/marks"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("PUT", "/video/{video_id}/marks/{mark_id}"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "not_found",
        "federation": "not_found",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("DELETE", "/video/{video_id}/marks/{mark_id}"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "not_found",
        "federation": "not_found",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/video/{video_id}/space"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/video/{video_id}/movement"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    # Sending a match video: an academy's coach, and only their academy sees it.
    ("GET", "/video/uploads"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("POST", "/video/uploads"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("PUT", "/video/uploads/{upload_id}/file"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    # Clips of the opponents: the academy's own coaches (services/opponent_clips.py).
    ("GET", "/video/uploads/{upload_id}/file"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/opponents"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("POST", "/opponents/videos"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/opponents/{opponent_id}/clips"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("POST", "/opponents/{opponent_id}/clips"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("DELETE", "/opponents/{opponent_id}/clips/{clip_id}"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("DELETE", "/video/uploads/{upload_id}"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    # Saying who a tracked player is: a coach, for their own players (services/video.py).
    ("PUT", "/video/{video_id}/tracks/{track}/player"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("DELETE", "/video/{video_id}/tracks/{track}/player"): {
        "signed_out": "unauth",
        "coach_a": "allow",
        "scout": "forbidden",
        "federation": "forbidden",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/players/{player_id}/video"): {
        "signed_out": "unauth",
        "coach_a": "allow",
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
    # Scout cases
    ("GET", "/cases"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("GET", "/players/{player_id}/case"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("POST", "/players/{player_id}/case/reports"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "allow",
        "player_self": "forbidden",
        "admin": "forbidden",
    },
    ("POST", "/players/{player_id}/case/decisions"): {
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
        "coach_a": "not_found",
        "scout": "allow",
        "federation": "allow",
        "player_self": "not_found",
        "admin": "not_found",
    },
    ("PUT", "/submissions/{submission_id}"): {
        "signed_out": "unauth",
        "coach_a": "forbidden",
        "scout": "allow",
        "federation": "forbidden",
        "player_self": "not_found",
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
    # Since FastAPI 0.16x, app.routes holds each included router as one node instead of its
    # routes, so the routes are read through iter_route_contexts, which gives each one with its
    # full path (prefixes applied).
    out: set[tuple[str, str]] = set()
    for context in iter_route_contexts(app.routes):
        if not isinstance(context.original_route, APIRoute):
            continue
        for method in set(context.methods or ()) - {"HEAD", "OPTIONS"}:
            out.add((method, context.path))
    return out


def test_route_matrix_covers_every_registered_route() -> None:
    """Fail immediately if a route is added or removed without updating ROUTE_MATRIX."""
    registered = _registered_routes()
    listed = set(ROUTE_MATRIX.keys())
    missing = registered - listed
    extra = listed - registered
    assert not missing, f"Routes missing from ROUTE_MATRIX: {sorted(missing)}"
    assert not extra, f"Routes in ROUTE_MATRIX no longer exist: {sorted(extra)}"


def _club_with_a_season(db) -> Any:
    """A football club with one season of team stats, so its gap report has something to read."""
    from app.models.organization import Organization
    from app.models.team_season_stat import TeamSeasonStat

    club = Organization(
        id=uuid.uuid4(), name="Matrix Invented Club", type="club", sport="football", country="EG"
    )
    db.add(club)
    db.flush()
    db.add(TeamSeasonStat(
        organization_id=club.id, sport="football", competition="Matrix Invented League",
        season="2025/26", period_start=date(2025, 8, 1), period_end=date(2026, 5, 31),
        schema_ref="football.team_season.v1", source="api", metrics={
            "matches": 34, "wins": 12, "draws": 10, "losses": 12, "points": 46, "goals_for": 40,
            "goals_against": 40, "xg_for": 35.0, "xg_against": 40.0, "shots_for": 400,
            "shots_against": 400, "possession_pct": 50.0, "clean_sheets": 9, "home_points": 26,
            "away_points": 20, "goals_for_first_half": 18, "goals_against_first_half": 18,
            "goals_against_last_15": 8, "set_piece_goals_for": 9, "set_piece_goals_against": 9,
        },
    ))
    db.flush()
    return club


def _club_with_results(db) -> Any:
    """An invented club with a results-only season far ahead, so its league is the latest one."""
    from app.models.organization import Organization
    from app.models.team_season_stat import TeamSeasonStat

    club = Organization(id=uuid.uuid4(), name="Matrix Invented League Club", type="club", sport="football",
                        country="EG", external_ids={"egypt": "matrix"})
    db.add(club)
    db.flush()
    db.add(TeamSeasonStat(
        organization_id=club.id, sport="football", competition="Matrix Invented League", season="2091/92",
        period_start=date(2091, 8, 1), period_end=date(2092, 5, 31), schema_ref="football.team_results.v1",
        source="public_record", metrics={"matches": 1, "wins": 1, "draws": 0, "losses": 0, "points": 3,
                                         "goals_for": 1, "goals_against": 0}))
    db.flush()
    return club


def _club_with_matches(db) -> Any:
    """Four invented clubs that each played the others home and away in one season, so a club's
    match insights have matches to read. Returns the first club."""
    from datetime import datetime, timezone

    from app.models.match import Match
    from app.models.organization import Organization

    clubs = [
        Organization(
            id=uuid.uuid4(), name=f"Matrix Invented Insight Club {i}", type="club",
            sport="football", country="EG",
        )
        for i in range(4)
    ]
    db.add_all(clubs)
    db.flush()
    side = {"goals": 1, "xg": 1.4, "shots": 12, "possession_pct": 50.0, "goals_last_15": 0}
    kickoff = datetime(2025, 8, 10, 18, tzinfo=timezone.utc)
    for home in clubs:
        for away in clubs:
            if home is away:
                continue
            db.add(Match(
                sport="football", competition="Matrix Invented Insight League", season="2025/26",
                kickoff=kickoff, home_organization_id=home.id, away_organization_id=away.id,
                home_score=1, away_score=1, schema_ref="football.team_match.v1",
                home_metrics=dict(side), away_metrics=dict(side), source="api",
            ))
            kickoff += timedelta(days=1)
    db.flush()
    return clubs[0]


def _records_for(method: str, path: str, client, auth, db, world) -> dict[str, str]:
    """Make the records this route acts on, and return the ids to put in its path.

    Only what the route needs is made, so a merge (which moves records between players) cannot
    change what another row sees. Each test runs in its own rolled-back transaction.
    """
    from app.models.enums import FlagType
    from app.models.flag import Flag
    from app.models.match_event import MatchEvent
    from app.services import flags as flag_service
    from tests.test_submissions import _payload

    adult = world["players"]["adult_a"]
    if "/case" in path:
        # A case belongs to an organisation, so writing in one needs an account that has one.
        for who in ("scout", "federation"):
            world["users"][who].organization_id = world["orgs"]["a"].id
        db.flush()
    ids = {"player_id": str(adult.id), "sport": "football", "key": "finishing"}

    if "{event_id}" in path:
        event = MatchEvent(
            id=uuid.uuid4(), player_id=adult.id, organization_id=world["orgs"]["a"].id,
            sport="football", match_date=MATCH_DAY, match_label="vs Matrix FC",
            event_type="shot", outcome="goal", x=88.0, y=47.5, source="coach_tagged",
            tagged_by=world["users"]["coach_a"].id,
        )
        db.add(event)
        db.flush()
        ids["event_id"] = str(event.id)
    if "{flag_id}" in path:
        flag = Flag(
            id=uuid.uuid4(), player_id=world["players"]["minor_ok_a"].id, type="fraud",
            status="open", confidence=0.9, reason="Route matrix test flag.", evidence={},
            detector_name="route_matrix", detector_version="test",
            dedupe_key=f"matrix:{uuid.uuid4()}",
        )
        db.add(flag)
        db.flush()
        ids["flag_id"] = str(flag.id)
    if "{merged_id}" in path:
        # A real merge: Adult B confirmed as a duplicate of Adult A, Adult A kept.
        other = world["players"]["adult_b"]
        flag, _ = flag_service.upsert(
            db, player_id=adult.id, flag_type=FlagType.DUPLICATE.value,
            reason="Route matrix: the same player entered twice.", evidence={"points": []},
            detector_name="duplicate", detector_version="v1", fingerprint=f"pair:{uuid.uuid4()}",
            related_player_id=other.id,
        )
        db.flush()
        merged = client.post(
            f"/integrity/flags/{flag.id}/decision",
            json={"decision": "confirmed", "reason": "Route matrix: same player.",
                  "keepPlayerId": str(adult.id)},
            headers=auth("federation"),
        )
        assert merged.status_code == 200, merged.text
        ids["merged_id"] = str(other.id)
    if "{submission_id}" in path:
        # The scout's own submission. One recording consent needs one that waits for it.
        waiting = path.endswith("/consent")
        made = client.post(
            "/submissions",
            json=_payload(consent=None) if waiting else _payload(),
            headers=auth("scout"),
        )
        assert made.status_code == 201, made.text
        assert made.json()["status"] == ("awaiting_consent" if waiting else "pending")
        ids["submission_id"] = made.json()["id"]
    if "{upload_id}" in path:
        from tests.test_video_upload import body

        made = client.post("/video/uploads", json=body(), headers=auth("coach_a"))
        assert made.status_code == 201, made.text
        ids["upload_id"] = made.json()["id"]
        if (method, path) == ("GET", "/video/uploads/{upload_id}/file"):
            from tests.test_video_upload import VIDEO

            sent = client.put(f"/video/uploads/{ids['upload_id']}/file", content=VIDEO, headers=auth("coach_a"))
            assert sent.status_code == 200, sent.text
    if "{opponent_id}" in path:
        from app.models.opponent_clip import OpponentClip

        from tests.test_opponent_clips import invented_mark, two_clubs

        opponent = two_clubs(db, world)
        mark = invented_mark(db, world)
        ids["opponent_id"], ids["mark_id"] = str(opponent.id), str(mark.id)
        if "{clip_id}" in path:
            clip = OpponentClip(organization_id=world["orgs"]["a"].id, opponent_id=opponent.id, video_mark_id=mark.id,
                                phase="attack", note="Route matrix.")
            db.add(clip)
            db.flush()
            ids["clip_id"] = str(clip.id)
    if "{video_id}" in path:
        # One analysed clip, its report built the way the video tests build it.
        from app.models.video_analysis import VideoAnalysis
        from tests.test_video import _replay, _report

        clip = VideoAnalysis(
            sport="football", title="Matrix invented clip", start_seconds=0.0,
            duration_seconds=60.0, player_schema_ref="football.video_player.v1",
            team_schema_ref="football.video_team.v1", report={**_report(), "replay": _replay()},
            source="test", external_id=str(uuid.uuid4()),
        )
        db.add(clip)
        db.flush()
        ids["video_id"] = str(clip.id)
        if "{mark_id}" in path:
            from app.models.video_mark import VideoMark

            mark = VideoMark(video_analysis_id=clip.id, user_id=world["users"]["coach_a"].id, first_track=4, second_track=1,
                             kick=2.0, arrive=4.0, reading={"kind": "pass", "verdict": None, "before": None, "after": None,
                                                            "metres": None, "forward": None, "xg": None})
            db.add(mark)
            db.flush()
            ids["mark_id"] = str(mark.id)
        ids["track"] = "7"
        if method == "DELETE":
            named = client.put(f"/video/{clip.id}/tracks/7/player", headers=auth("coach_a"),
                               json={"playerId": str(adult.id), "playedOn": MATCH_DAY.isoformat()})
            assert named.status_code == 200, named.text
    if path in ("/clubs/{club_id}", "/clubs/{club_id}/next"):
        ids["club_id"] = str(_club_with_results(db).id)
    elif path == "/insights/club/{club_id}":
        ids["club_id"] = str(_club_with_matches(db).id)
    elif "{club_id}" in path:
        ids["club_id"] = str(_club_with_a_season(db).id)
    if (method, path) == ("DELETE", "/shortlist/{player_id}"):
        # On the shortlist of both roles that keep one, so removing it is real work.
        for who in ("scout", "federation"):
            added = client.put(
                f"/shortlist/{adult.id}", json={"note": "Route matrix."}, headers=auth(who)
            )
            assert 200 <= added.status_code < 300, added.text
    return ids


def _players_csv() -> str:
    """One invented boy, in the import template's own columns."""
    born = (TODAY - timedelta(days=int(13 * 365.25))).isoformat()
    return (
        "full_name,date_of_birth,sport,gender,position,consent_signed,guardian_name\n"
        f"Matrix Invented Boy,{born},football,male,ST,yes,Matrix Guardian\n"
    )


def _request_kwargs(method: str, path: str, world: dict[str, Any], ids: dict[str, str]) -> dict[str, Any]:
    """A body or query that works for an allowed caller."""
    from tests.test_submissions import _payload
    from tests.test_writes import new_player

    adult_id = str(world["players"]["adult_a"].id)
    org_a = str(world["orgs"]["a"].id)
    key = (method, path)

    if key == ("POST", "/auth/login"):
        return {"json": {"email": world["users"]["coach_a"].email, "password": DEMO_PASSWORD}}
    if key == ("POST", "/players"):
        return {"json": new_player(organizationId=org_a)}
    if key in {("POST", "/players/import/preview"), ("POST", "/players/import")}:
        return {"json": {"csv": _players_csv(), "organizationId": org_a}}
    if key == ("POST", "/players/{player_id}/measurements"):
        return {"json": {
            "measuredAt": TODAY.isoformat(), "acknowledgeWarnings": True,
            "metrics": [{"metric": "height_cm", "value": 161.0, "unit": "cm"}],
        }}
    if key == ("POST", "/players/{player_id}/release-check/decisions"):
        return {"json": {"decision": "keep", "reason": "Route matrix."}}
    if key == ("POST", "/players/{player_id}/consent/withdraw"):
        return {"json": {"purposes": ["scouting_visibility"]}}
    if key == ("POST", "/search"):
        return {"json": {"query": "", "organizationId": org_a}}
    if key == ("GET", "/compare"):
        return {"params": {"players": f"{adult_id},{world['players']['minor_ok_a'].id}"}}
    if key in {("GET", "/explore/scatter"), ("GET", "/explore/leaders")}:
        return {"params": {"sport": "football"}}
    if path == "/video/{video_id}/moment":
        from tests.test_video import PASS

        return {"params": dict(pair.split("=") for pair in PASS.split("&"))}
    if key == ("POST", "/video/{video_id}/marks"):
        return {"json": {"first": 4, "second": 1, "kick": 2, "arrive": 4}}
    if key == ("PUT", "/video/{video_id}/marks/{mark_id}"):
        return {"json": {"wasRight": True}}
    if path == "/video/{video_id}/freeze":
        return {"params": {"t": 2}}
    if key == ("POST", "/assistant"):
        return {"json": {"question": "who are the best strikers under 16"}}
    if key == ("POST", "/events"):
        return {"json": {
            "playerId": adult_id, "matchDate": MATCH_DAY.isoformat(), "matchLabel": "vs Matrix FC",
            "eventType": "shot", "outcome": "goal", "x": 88.0, "y": 47.5,
        }}
    if key == ("PUT", "/events/{event_id}/details"):
        return {"json": {"details": {}}}
    if key == ("GET", "/events"):
        return {"params": {"matchDate": MATCH_DAY.isoformat(), "matchLabel": "vs Matrix FC"}}
    if key == ("GET", "/gaps/national"):
        return {"params": {"need": ["strikers:npxg_per_90"]}}
    if key == ("PUT", "/video/{video_id}/tracks/{track}/player"):
        return {"json": {"playerId": adult_id, "playedOn": MATCH_DAY.isoformat()}}
    if key == ("POST", "/video/uploads"):
        from tests.test_video_upload import body

        return {"json": body()}
    if key == ("POST", "/opponents/videos"):
        return {"json": {"title": "Route matrix", "playedOn": TODAY.isoformat(), "sizeBytes": 100}}
    if key == ("POST", "/opponents/{opponent_id}/clips"):
        return {"json": {"phase": "attack", "note": "Route matrix.", "markId": ids["mark_id"]}}
    if key == ("PUT", "/video/uploads/{upload_id}/file"):
        from tests.test_video_upload import VIDEO

        return {"content": VIDEO}
    if key == ("PUT", "/shortlist/{player_id}"):
        return {"json": {"note": "Route matrix."}}
    if key == ("POST", "/players/{player_id}/case/reports"):
        return {"json": {"watchedOn": TODAY.isoformat(), "rating": 4, "body": "Route matrix."}}
    if key == ("POST", "/players/{player_id}/case/decisions"):
        return {"json": {"verdict": "watch", "reason": "Route matrix."}}
    if key in {("POST", "/results/import/preview"), ("POST", "/results/import")}:
        played = (TODAY - timedelta(days=5)).isoformat()
        return {"json": {"csv": (
            "date,player_a,player_b,games\n"
            f'{played},Matrix Invented One,Matrix Invented Two,"11-7, 11-5, 11-8"\n'
        )}}
    if key == ("POST", "/integrity/flags/{flag_id}/decision"):
        return {"json": {"decision": "dismissed", "reason": "Route matrix: checked and fine."}}
    if key == ("POST", "/integrity/merges/{merged_id}/undo"):
        return {"json": {"reason": "Route matrix: two different players after all."}}
    if key == ("POST", "/submissions"):
        return {"json": _payload(fullName="Matrix Invented Forward")}
    if key == ("PUT", "/submissions/{submission_id}"):
        return {"json": _payload(note="Edited by the route matrix.")}
    if key == ("POST", "/submissions/{submission_id}/consent"):
        return {"json": {"signed": True}}
    if key == ("POST", "/submissions/{submission_id}/decision"):
        return {"json": {"action": "reject", "reason": "Route matrix: not enough evidence."}}
    return {}


@pytest.fixture(autouse=True)
def _rules_only(monkeypatch: pytest.MonkeyPatch, tmp_path):
    """No language model is asked: the assistant reads with its fixed rules and the profile
    summary is not written. Access is decided before either, and a model running on the
    developer's machine must not make this suite slow or flaky."""
    from app.config import get_settings
    from app.services import summary

    monkeypatch.setenv("ASSISTANT_READER", "rules")
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path))
    monkeypatch.setenv("VIDEO_KEEP_FREE_MB", "0")
    get_settings.cache_clear()
    monkeypatch.setattr(
        summary, "summarise_soon",
        lambda profile: summary.Summary(text=None, note="Not written in this test."),
    )
    yield
    get_settings.cache_clear()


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
    db,
    world: dict[str, Any],
    method: str,
    path: str,
    caller_key: str,
    expected: str,
) -> None:
    ids = _records_for(method, path, client, auth, db, world)
    if "/release-check" in path:  # young players only, and the matrix player is an adult
        ids = {**ids, "player_id": str(world["players"]["minor_ok_a"].id)}
    resolved_path = path.format(**ids)
    kwargs = _request_kwargs(method, path, world, ids)
    headers = {} if caller_key == "signed_out" else auth(caller_key)
    response = client.request(method, resolved_path, headers=headers, **kwargs)
    status = response.status_code
    what = f"{method} {path} as {caller_key}: got {status} ({response.text[:300]})"

    if expected == "allow":
        assert 200 <= status < 300, f"expected 2xx. {what}"
    elif expected == "unauth":
        assert status == 401, f"expected 401. {what}"
    elif expected == "forbidden":
        assert status == 403, f"expected 403. {what}"
    elif expected == "not_found":
        assert status == 404, f"expected 404. {what}"
    elif expected == "no_club":
        assert status == 400, f"expected 400. {what}"
        assert "your account has none" in response.json()["detail"], what
    else:
        pytest.fail(f"Unknown expectation {expected!r} in ROUTE_MATRIX")
