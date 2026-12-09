"""Match insight endpoints (app/routers/insights.py, app/services/insights.py).

An invented league of its own, in a competition no seed uses, so the tests mean the same on
CI's empty database and on a seeded local one: six even clubs over two seasons, and one club
that allowed almost nothing in its last five matches.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

LEAGUE = "Insight Test League"


def _club(db, name):
    from app.models.organization import Organization

    org = Organization(id=uuid.uuid4(), name=name, type="club", sport="football", country="EG")
    db.add(org)
    db.flush()
    return org


def _side(goals, xg, late=0):
    return {"goals": goals, "xg": xg, "shots": 12, "possession_pct": 50.0, "goals_last_15": late}


@pytest.fixture
def league(db, world):
    from app.models.match import Match

    clubs = [_club(db, f"Insight Club {i}") for i in range(6)]
    kickoff = datetime(2024, 8, 10, 18, tzinfo=timezone.utc)
    rows = []
    for season in ("2024/25", "2025/26"):
        for home in clubs:
            for away in clubs:
                if home is away:
                    continue
                rows.append(Match(sport="football", competition=LEAGUE, season=season, kickoff=kickoff,
                                  home_organization_id=home.id, away_organization_id=away.id,
                                  home_score=1, away_score=1, schema_ref="football.team_match.v1",
                                  home_metrics=_side(1, 1.4), away_metrics=_side(1, 1.4), source="api"))
                kickoff += timedelta(days=1)
        kickoff = datetime(2025, 8, 10, 18, tzinfo=timezone.utc)
    tight = clubs[0]
    last = [m for m in rows if m.season == "2025/26" and tight.id in (m.home_organization_id, m.away_organization_id)][-5:]
    for m in last:
        if m.home_organization_id == tight.id:
            m.away_metrics = _side(1, 0.2)
        else:
            m.home_metrics = _side(1, 0.2)
    db.add_all(rows)
    db.flush()
    return clubs


def _get(client, auth, path, who="scout", **params):
    return client.get(path, headers=auth(who), params=params)


@pytest.mark.parametrize("who", ["coach_a", "player_self", "admin"])
def test_only_scouts_and_federation_staff_see_it(client, auth, league, who):
    assert _get(client, auth, "/insights", who=who).status_code == 403
    assert _get(client, auth, f"/insights/club/{league[0].id}", who=who).status_code == 403


def test_options_list_the_league_its_seasons_and_clubs(client, auth, league):
    body = _get(client, auth, "/insights").json()
    entry = next(c for c in body["competitions"] if c["name"] == LEAGUE)
    assert entry["seasons"] == ["2025/26", "2024/25"]
    assert {c["id"] for c in entry["clubs"]} == {str(c.id) for c in league}


def test_the_tight_defence_gets_a_clear_card_with_its_numbers_and_record(client, auth, league):
    body = _get(client, auth, f"/insights/club/{league[0].id}", who="federation").json()
    assert body["season"] == "2025/26" and body["matchesPlayed"] == 10
    card = next(c for c in body["cards"] if c["key"] == "defence")
    assert card["verdict"] == "better" and card["sureness"] == "clear"
    assert card["actual"] == pytest.approx(1.0)
    assert card["headline"] == "Defence: better than expected"
    assert "allowed 1 xG in their last 5 matches" in card["body"]
    assert "The best of 6 in the league over their last 5 matches." in card["body"]
    assert card["pastOnly"] is False and "carried on" in card["record"]
    assert len(body["recent"]) == 10
    assert body["recent"][-1]["xgAgainst"] == pytest.approx(0.2)


def test_an_ordinary_club_gets_no_chance_cards(client, auth, league):
    body = _get(client, auth, f"/insights/club/{league[3].id}").json()
    assert not [c for c in body["cards"] if c["key"] in ("defence", "attack")]


def test_an_earlier_season_and_unknown_clubs(client, auth, league):
    body = _get(client, auth, f"/insights/club/{league[0].id}", season="2024/25").json()
    assert body["season"] == "2024/25"
    assert _get(client, auth, f"/insights/club/{league[0].id}", season="1999/00").status_code == 404
    assert _get(client, auth, f"/insights/club/{uuid.uuid4()}").status_code == 404
