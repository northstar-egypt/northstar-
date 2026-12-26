"""The club home page (app/routers/club_home.py, app/services/club_home.py), and the loader that
feeds it (data/pipelines/egypt/load.py).

An invented league of nine clubs in a season far in the future, so it is the latest one whatever
the database holds. Club 0 leads and club 8 is last; club 7 scores least and club 6 concedes most.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

SEASON, BEFORE = "2090/91", "2089/90"
GOALS = [(20, 5), (18, 6), (16, 7), (14, 5), (13, 9), (12, 10), (11, 20), (4, 11), (9, 18)]


def _season(db, org, i, season, start):
    from app.models.team_season_stat import TeamSeasonStat

    scored, conceded = GOALS[i]
    wins = 9 - i
    db.add(TeamSeasonStat(
        organization_id=org.id, sport="football", competition="Invented League", season=season,
        period_start=start, period_end=start + timedelta(days=100), schema_ref="football.team_results.v1",
        source="public_record", metrics={
            "matches": 10, "wins": wins, "draws": 0, "losses": 10 - wins, "points": 3 * wins, "goals_for": scored,
            "goals_against": conceded, "clean_sheets": 1, "home_matches": 5, "home_points": 7, "away_matches": 5,
            "away_points": 7}))


def _listed(db, org, name, group, goals=None, minor=False):
    from app.models.performance_entry import PerformanceEntry
    from app.models.player import Player
    from app.models.player_organization import PlayerOrganization

    start = date(2090, 8, 1)
    player = Player(id=uuid.uuid4(), full_name=name, sex="male", nationality=["EG"], primary_sport="football",
                    tier="pro", is_minor=minor, status="active", external_ids={})
    db.add(player)
    db.flush()
    db.add(PlayerOrganization(id=uuid.uuid4(), player_id=player.id, organization_id=org.id, role="player",
                              start_date=start))
    db.add(PerformanceEntry(
        id=uuid.uuid4(), player_id=player.id, sport="football", period_type="squad_listing", period_start=start,
        period_end=start + timedelta(days=100), organization_id=org.id, event=f"Invented League {SEASON}",
        metrics={"position_group": group} | ({} if goals is None else {"goals": goals}),
        schema_ref="football.squad_listing.v1", source="public_record", is_validated=True))
    return player


@pytest.fixture
def league(db, world):
    from app.models.match import Match
    from app.models.organization import Organization

    clubs = []
    for i in range(9):
        org = Organization(id=uuid.uuid4(), name=f"Invented Club {i}", type="club", sport="football", country="EG",
                           external_ids={"egypt": f"invented_{i}"})
        db.add(org)
        db.flush()
        clubs.append(org)
        _season(db, org, i, SEASON, date(2090, 8, 1))
        _season(db, org, i, BEFORE, date(2089, 8, 1))
        if i != 4:  # one club's squad is not published
            _listed(db, org, f"Forward {i}", "forward", goals=i + 1 if i in (1, 5, 7) else None)
            _listed(db, org, f"Defender {i}", "defender")
    db.add(Match(sport="football", competition="Invented League", season=SEASON,
                 kickoff=datetime(2090, 9, 1, tzinfo=timezone.utc), home_organization_id=clubs[0].id,
                 away_organization_id=clubs[7].id, home_score=3, away_score=0, source="public_record",
                 schema_ref="football.match_result.v1", home_metrics={"goals": 3}, away_metrics={"goals": 0}))
    db.flush()
    return clubs


def _page(client, auth, club, who="scout"):
    r = client.get(f"/clubs/{club.id}", headers=auth(who))
    assert r.status_code == 200, r.text
    return r.json()


def test_the_clubs_come_in_table_order(client, auth, league):
    clubs = client.get("/clubs", headers=auth("scout")).json()["clubs"]
    assert [c["name"] for c in clubs] == [f"Invented Club {i}" for i in range(9)]
    assert [c["position"] for c in clubs] == list(range(1, 10))


def test_the_weak_spot_comes_first_with_last_season_beside_it(client, auth, league):
    page = _page(client, auth, league[7])
    first = page["metrics"][0]
    assert (first["key"], first["weak"], first["rank"], first["of"]) == ("scored", True, 9, 9)
    assert first["lastSeason"] == {"season": BEFORE, "rank": 9, "of": 9, "weak": True}
    assert (page["position"], page["record"]["points"]) == (8, 6)
    assert page["form"] == [{"date": "2090-09-01", "home": False, "opponent": "Invented Club 0", "scored": 0,
                             "conceded": 3}]


def test_a_club_short_of_goals_is_shown_other_clubs_scorers(client, auth, league):
    look = next(x for x in _page(client, auth, league[7])["looks"] if x["metric"] == "scored")
    # Its own scorer (8 goals) is not on the list, and no unlisted player is given a number.
    assert [(p["fullName"], p["goals"]) for p in look["scorers"]] == [("Forward 5", 6), ("Forward 1", 2)]
    # Best scoring clubs outside the top three, without the one whose squad is not on record.
    assert [c["name"] for c in look["clubs"]] == ["Invented Club 3", "Invented Club 5", "Invented Club 6"]
    assert {p["goals"] for p in look["clubs"][0]["players"]} == {None}


def test_a_club_that_concedes_is_shown_the_best_defences(client, auth, league):
    look = next(x for x in _page(client, auth, league[6])["looks"] if x["metric"] == "conceded")
    assert look["scorers"] == [] and look["clubs"][0]["name"] == "Invented Club 3"
    assert [p["fullName"] for p in look["clubs"][0]["players"]] == ["Defender 3"]


def test_with_no_weak_spot_it_says_what_to_improve_first(client, auth, league):
    page = _page(client, auth, league[5])
    assert not any(m["weak"] for m in page["metrics"])
    assert len(page["looks"]) == 1


def test_a_child_without_consent_is_not_named_to_a_scout(client, auth, db, league):
    _listed(db, league[3], "Withheld Child", "forward", goals=9, minor=True)
    db.flush()
    assert "Withheld Child" not in client.get(f"/clubs/{league[7].id}", headers=auth("scout")).text
    assert "Withheld Child" not in client.get(f"/clubs/{league[3].id}", headers=auth("scout")).text


def test_a_coach_opens_their_own_club_and_no_other(client, auth, db, world, league):
    # A made-up club that stands for a real one, as the loader marks it.
    world["orgs"]["a"].external_ids = {"egypt_club": "invented_7"}
    db.flush()
    clubs = client.get("/clubs", headers=auth("coach_a")).json()["clubs"]
    assert [c["name"] for c in clubs] == ["Invented Club 7"]
    page = _page(client, auth, league[7], "coach_a")
    assert [p["fullName"] for g in page["squad"] for p in g["players"]] == ["Defender 7", "Forward 7"]
    # Which clubs to look at, but nobody at them.
    assert page["looks"][0]["clubs"] and page["looks"][0]["scorers"] == []
    assert all(c["players"] == [] for c in page["looks"][0]["clubs"])
    assert client.get(f"/clubs/{league[6].id}", headers=auth("coach_a")).status_code == 404


def test_a_coach_outside_the_league_is_offered_no_club(client, auth, league):
    assert client.get("/clubs", headers=auth("coach_a")).json()["clubs"] == []


def test_match_insights_leave_out_matches_known_by_their_score(client, auth, league):
    assert "Invented League" not in client.get("/insights", headers=auth("scout")).text
    assert client.get(f"/insights/club/{league[0].id}", headers=auth("scout")).status_code == 404


def _person(name, group="forward", **over):
    return {"name": name, "page": None, "group": group, "shirt": 9, "nation": "EGY", "wikidata": None, "born": None,
            **over}


def test_the_loader_keeps_real_and_made_up_players_apart(db):
    """data/pipelines/egypt/load.py, run twice on an invented league: ids stay, nothing doubles."""
    import sys
    from pathlib import Path

    from sqlalchemy import select

    from app.models.fixture import Fixture
    from app.models.organization import Organization
    from app.models.player import Player
    from app.models.player_organization import PlayerOrganization

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from data.pipelines.egypt import load, sources

    name = sources.BY_KEY["kahrabaa"].name
    synthetic = Organization(id=uuid.uuid4(), name=name, type="club", sport="football", country="EG",
                             external_ids={"source": "synthetic"})
    db.add(synthetic)
    db.flush()
    league = {
        "collected": "2090-10-01", "season": SEASON, "past": {},
        "fixtures": [{"id": "invented-2", "date": "2090-10-05", "round": 2, "home": "dakhleya", "away": "kahrabaa"}],
        "matches": [{"id": "invented-1", "date": "2090-09-01", "round": 1, "home": "kahrabaa", "away": "dakhleya",
                     "home_goals": 2, "away_goals": 0}],
        "scorers": [{"page": "P", "name": "Invented Scorer", "club": "kahrabaa", "goals": 2}],
        "squads": {
            "kahrabaa": [_person("Invented Scorer"), _person("Invented Twin", shirt=4), _person("Invented Twin", shirt=5),
                         _person("Invented Child", born="2080-01-01"), _person("Invented Mover", wikidata="QX1")],
            "dakhleya": [_person("Invented Keeper", "goalkeeper"), _person("Invented Mover", wikidata="QX1")]},
    }
    first = load.write(db, league)
    ids = set(db.execute(select(Player.id).where(Player.external_ids.has_key("egypt"))).scalars())
    again = load.write(db, league)
    db.flush()

    assert first == again
    fixture = db.execute(select(Fixture).where(Fixture.external_id == "invented-2")).scalar_one()
    assert (fixture.day, fixture.season, first["fixtures"]) == (date(2090, 10, 5), SEASON, 1)
    assert (first["players"], first["under_18_left_out"]) == (4, 1)
    assert first["listed_by_two_clubs"] == ["Invented Mover (kahrabaa)", "Invented Mover (dakhleya)"]
    assert first["scorers_not_in_a_squad"] == []
    assert ids == set(db.execute(select(Player.id).where(Player.external_ids.has_key("egypt"))).scalars())
    assert (synthetic.name, synthetic.external_ids["egypt_club"]) == (f"{name} (demo)", "kahrabaa")
    assert not db.execute(select(PlayerOrganization).where(
        PlayerOrganization.organization_id == synthetic.id)).first()
