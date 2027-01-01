"""The next opponent page (app/services/next_match.py), on the invented league of test_club_home.py."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from tests.test_club_home import SEASON, _listed, league  # noqa: F401  (a fixture)

LAST = date(2090, 11, 9)  # the last results; the club seasons say the same


@pytest.fixture
def coming(db, league):  # noqa: F811
    """Everybody plays everybody once, then club 7 goes to club 3. Lower numbers win by one."""
    from app.models.fixture import Fixture
    from app.models.match import Match

    n = 0
    for i in range(9):
        for j in range(i + 1, 9):
            if (i, j) == (3, 7):
                continue
            home, away = (i, j) if n % 2 else (j, i)
            score = (2, 1) if home < away else (1, 2)
            db.add(Match(sport="football", competition="Invented League", season=SEASON,
                         kickoff=datetime(2090, 9, 2, tzinfo=timezone.utc) + timedelta(days=n),
                         home_organization_id=league[home].id, away_organization_id=league[away].id,
                         home_score=score[0], away_score=score[1], source="public_record",
                         schema_ref="football.match_result.v1", home_metrics={"goals": score[0]},
                         away_metrics={"goals": score[1]}))
            n += 1
    for k, (day, home, away) in enumerate([(date(2090, 11, 20), 3, 7), (date(2090, 11, 27), 7, 1)]):
        db.add(Fixture(sport="football", competition="Invented League", season=SEASON, day=day,
                       home_organization_id=league[home].id, away_organization_id=league[away].id,
                       source="public_record", external_id=f"invented-next-{k}"))
    db.flush()
    return league


def _next(client, auth, club, who="scout"):
    r = client.get(f"/clubs/{club.id}/next", headers=auth(who))
    assert r.status_code == 200, r.text
    return r.json()


def test_the_next_match_is_the_first_still_to_come(client, auth, coming):
    page = _next(client, auth, coming[7])
    n = page["next"]
    assert (n["day"], n["home"], n["opponent"]["name"], n["uncounted"]) == ("2090-11-20", False, "Invented Club 3", 0)
    # The same match from the other bench.
    other = _next(client, auth, coming[3])["next"]
    assert (other["home"], other["opponent"]["name"]) == (True, "Invented Club 7")


def test_once_its_day_has_passed_the_one_after_it_is_shown(db, coming, world):
    from app.services import next_match
    from app.services.access import Caller

    scout = Caller(user_id=world["users"]["scout"].id, role="scout", organization_id=None, linked_player_id=None,
                   full_name="S", email="s@test.invalid")
    n = next_match.page(db, scout, coming[7].id, today=date(2090, 11, 21))["next"]
    assert (n["day"], n["opponent"]["name"], n["uncounted"]) == ("2090-11-27", "Invented Club 1", 1)
    assert next_match.page(db, scout, coming[7].id, today=date(2090, 12, 21))["next"] is None


def test_their_record_is_for_their_side_of_the_match(client, auth, db, coming):
    n = _next(client, auth, coming[7])["next"]
    there = n["opponent"]["there"]
    assert there["home"] is True and n["club"]["there"]["home"] is False
    assert there["wins"] + there["draws"] + there["losses"] == there["matches"]
    assert all(m["home"] is not None for m in n["opponent"]["form"]) and len(n["opponent"]["form"]) == 5


def test_the_shared_opponents_and_their_points(client, auth, coming):
    shared = _next(client, auth, coming[7])["next"]["shared"]
    # Seven other clubs, met once each by both; club 7 also lost to club 0 a second time.
    assert (shared["count"], shared["clubMatches"], shared["opponentMatches"]) == (7, 8, 7)
    assert (shared["clubPoints"], shared["opponentPoints"]) == (3, 12)


def test_too_few_league_matches_give_no_chances(client, auth, coming):
    assert _next(client, auth, coming[7])["next"]["chances"] is None  # 36 of the 40 it takes


def test_what_stands_out_is_the_opponents_not_the_clubs_own(client, auth, coming):
    facts = {f["key"]: f for f in _next(client, auth, coming[3])["next"]["facts"]}
    assert facts["scored"]["good"] is True and facts["scored"]["rank"] == 9
    # Club 7 scored 4 in the table, and its listed forward has more than a third of them.
    assert facts["one_scorer"]["player"]["fullName"] == "Forward 7"


def test_a_coach_reads_the_opponents_list_but_opens_nobody(client, auth, db, world, coming):
    world["orgs"]["a"].external_ids = {"egypt_club": "invented_3"}
    _listed(db, coming[7], "Invented Child", "forward", goals=9, minor=True)
    db.flush()
    r = client.get(f"/clubs/{coming[3].id}/next", headers=auth("coach_a"))
    n = r.json()["next"]
    people = [p for g in n["squad"] for p in g["players"]]
    assert [p["fullName"] for p in people] == ["Defender 7", "Forward 7"]
    assert not any(p["canOpen"] for p in people) and "Invented Child" not in r.text
    assert client.get(f"/players/{people[0]['playerId']}", headers=auth("coach_a")).status_code in (403, 404)
    assert {f["key"]: f for f in n["facts"]}["one_scorer"]["player"]["fullName"] == "Forward 7"
    # Their page, and everybody else's players, stay closed.
    assert client.get(f"/clubs/{coming[7].id}/next", headers=auth("coach_a")).status_code == 404
    assert "Forward 5" not in r.text


def test_with_no_fixture_the_page_still_opens(client, auth, league):  # noqa: F811
    assert _next(client, auth, league[0])["next"] is None
