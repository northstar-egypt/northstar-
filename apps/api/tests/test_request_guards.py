"""The request guards in app/request_guards.py, and the search query's length limit.

Both come from the security testing written up in docs/threat-model.md, "Hardening request
input": finding 2 (a NUL character in stored or filtered text answered 500) and finding 3 (an
unbounded search query kept the API busy), and "Import fuzzing" (half of a character, a lone
surrogate, answered 500). Each test here failed before the fix.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

TODAY = date.today()


def _new_player(name: str) -> dict:
    return {
        "fullName": name,
        "dateOfBirth": (TODAY - timedelta(days=int(13 * 365.25))).isoformat(),
        "sex": "male", "nationality": ["EG"], "isEgyptEligible": True,
        "primarySport": "football", "tier": "youth", "position": "ST",
        "consent": {"signed": True, "guardianName": "Hoda Test Guardian"},
    }


def _refused(response) -> None:
    assert response.status_code == 422, response.text
    assert "NUL character" in response.json()["detail"]


def test_a_nul_in_a_new_players_name_is_refused_not_a_500(client, auth, db, world):
    from sqlalchemy import func, select

    from app.models.player import Player

    _refused(client.post("/players", json=_new_player("Karim\u0000Test"), headers=auth("coach_a")))
    saved = db.execute(select(func.count()).where(Player.full_name.like("Karim%Test"))).scalar_one()
    assert saved == 0


def test_a_nul_in_a_guardians_name_is_refused(client, auth, world):
    body = _new_player("Karim Test")
    body["consent"]["guardianName"] = "Hoda\u0000"
    _refused(client.post("/players", json=body, headers=auth("coach_a")))


def test_a_nul_at_sign_in_is_refused_before_any_account_is_looked_up(client, world):
    _refused(client.post("/auth/login", json={"email": "a\u0000b@x", "password": "x"}))


def test_a_nul_in_an_imported_file_is_refused(client, auth, world):
    born = (TODAY - timedelta(days=int(13 * 365.25))).isoformat()
    csv = (
        "full_name,date_of_birth,sport,gender,consent_signed,guardian_name\n"
        f"Karim\u0000Test,{born},football,male,yes,Hoda Test Guardian\n"
    )
    for path in ("/players/import/preview", "/players/import"):
        _refused(client.post(path, json={"csv": csv}, headers=auth("coach_a")))


@pytest.mark.parametrize(
    ("who", "path", "params"),
    [
        ("coach_a", "/events", {"matchDate": "2026-11-01", "matchLabel": "vs\u0000X"}),
        ("federation", "/submissions", {"status": "open\u0000"}),
    ],
)
def test_a_nul_in_a_query_parameter_is_refused(client, auth, world, who, path, params):
    _refused(client.get(path, params=params, headers=auth(who)))


def test_a_nul_in_the_path_is_refused(client, auth, world):
    _refused(client.get("/analysis/football/finish%00ing", headers=auth("scout")))


def test_a_raw_nul_byte_in_a_body_is_refused(client, auth, world):
    """JSON forbids it, but a client can still send it; it must not get further either."""
    response = client.post(
        "/search", content=b'{"query": "a\x00b"}', headers={**auth("scout"), "Content-Type": "application/json"}
    )
    _refused(response)


def test_text_that_only_mentions_the_escape_is_not_refused(client, auth, world):
    """A backslash before \\u0000 makes it the six characters "\\u0000", not a NUL."""
    response = client.post(
        "/search", content=b'{"query": "\\\\u0000"}', headers={**auth("scout"), "Content-Type": "application/json"}
    )
    assert response.status_code == 200, response.text


def test_requests_without_a_nul_are_untouched(client, auth, world):
    """The guard reads the body to check it; the route must still receive all of it."""
    response = client.post("/players", json=_new_player("Karim Test"), headers=auth("coach_a"))
    assert response.status_code == 201, response.text
    assert response.json()["player"]["fullName"] == "Karim Test"


def test_the_refusal_carries_the_cors_header_the_web_app_needs(client, world):
    response = client.post(
        "/auth/login", json={"email": "a\u0000b@x", "password": "x"},
        headers={"Origin": "http://localhost:3000"},
    )
    assert response.status_code == 422
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"


def _json(body: bytes, who_headers: dict | None = None) -> dict:
    return {**(who_headers or {}), "Content-Type": "application/json"}


def _half_refused(response) -> None:
    assert response.status_code == 422, response.text
    assert "half of a character" in response.json()["detail"]


@pytest.mark.parametrize("text", [rb"Karim \udcff Test", rb"Karim \ud83c Test", rb"Karim \udfc6 Test",
                                  rb"Karim \udfc6\ud83c Test"])
def test_half_a_character_in_a_new_players_name_is_refused_not_a_500(client, auth, db, world, text):
    from sqlalchemy import func, select

    from app.models.player import Player

    body = b'{"fullName": "' + text + b'", "dateOfBirth": "2012-01-01", "sex": "male", ' \
        b'"primarySport": "football", "consent": {"signed": true, "guardianName": "G Test"}}'
    _half_refused(client.post("/players", content=body, headers=_json(body, auth("coach_a"))))
    saved = db.execute(select(func.count()).where(Player.full_name.like("Karim%Test"))).scalar_one()
    assert saved == 0


def test_half_a_character_as_raw_bytes_is_refused(client, auth, world):
    """Python's JSON reader lets the UTF-8 bytes of a surrogate through as one; still refused."""
    body = b'{"fullName": "Karim \xed\xb3\xbf Test"}'
    _half_refused(client.post("/players", content=body, headers=_json(body, auth("coach_a"))))


def test_half_a_character_at_sign_in_is_refused(client, world):
    body = b'{"email": "a\\udcff@x.eg", "password": "x"}'
    _half_refused(client.post("/auth/login", content=body, headers=_json(body)))


def test_a_whole_character_written_as_two_halves_is_untouched(client, auth, world):
    """An emoji in JSON is a high and a low surrogate together: one character, saved as it is."""
    body = b'{"fullName": "Karim \\ud83c\\udfc6 Test", "dateOfBirth": "2012-01-01", "sex": "male", ' \
        b'"primarySport": "football", "consent": {"signed": true, "guardianName": "G Test"}}'
    response = client.post("/players", content=body, headers=_json(body, auth("coach_a")))
    assert response.status_code == 201, response.text
    assert response.json()["player"]["fullName"] == "Karim \U0001f3c6 Test"


def test_text_that_only_mentions_a_surrogate_escape_is_not_refused(client, auth, world):
    body = b'{"query": "\\\\udcff"}'
    response = client.post("/search", content=body, headers=_json(body, auth("scout")))
    assert response.status_code == 200, response.text


def test_a_search_query_is_bounded(client, auth, world):
    long = "a" * 301
    assert client.post("/search", json={"query": long}, headers=auth("scout")).status_code == 422
    assert client.post("/search", json={"query": long[:300]}, headers=auth("scout")).status_code == 200
