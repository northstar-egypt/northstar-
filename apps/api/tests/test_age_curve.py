"""GET /players/{id}/age-curve (app/services/age_curve.py, reading ml/pro's exported curves).

The card places a professional's age on his position's Premier League minutes curve, with the
README's forecast test beside it. It says nothing at an age the curve does not cover, draws no
goalkeeper curve because none exists, and reads nothing without analytics consent.
"""

from __future__ import annotations

import uuid
from datetime import date

from tests.conftest import _add_player, withdraw_analytics

TODAY = date.today()


def _last_season() -> tuple[date, date]:
    last = TODAY.year if (TODAY.month, TODAY.day) >= (6, 1) else TODAY.year - 1
    return date(last - 1, 8, 1), date(last, 5, 31)


def _write(db, player, org, schema="football.season_aggregate.v2", metrics=None):
    from app.models.performance_entry import PerformanceEntry

    start, end = _last_season()
    db.add(PerformanceEntry(
        id=uuid.uuid4(), player_id=player.id, sport="football", period_type="season_aggregate",
        period_start=start, period_end=end, organization_id=org.id,
        event=f"Egyptian Premier League {start.year}/{str(end.year)[2:]}",
        metrics=metrics or {"appearances": 30, "minutes_played": 2500, "goals": 1, "assists": 2},
        schema_ref=schema, source="api", is_validated=True,
    ))
    db.flush()


def _get(client, auth, player):
    return client.get(f"/players/{player.id}/age-curve", headers=auth("federation")).json()


def test_a_defender_gets_his_curve_his_age_and_the_forecast_test(client, auth, world, db):
    from ml.pro.age_curves import age_on_first_of_september

    org = world["orgs"]["a"]
    cb = _add_player(db, org, "Curve Defender", age=24.5, position="CB", shots=1, n_matches=0)
    _write(db, cb, org)
    body = _get(client, auth, cb)
    assert body["group"] == "defender" and body["note"] is None
    assert body["age"] == age_on_first_of_september(cb.date_of_birth, _last_season()[0].year)
    curve = body["curve"]
    assert len(curve["ages"]) == len(curve["level"]) == len(curve["low"]) == len(curve["high"])
    assert all(lo <= mid <= hi for lo, mid, hi in zip(curve["low"], curve["level"], curve["high"]))
    assert body["forecast"]["maeCurve"] < body["forecast"]["maeSame"]
    assert body["league"] == "Premier League" and body["directionOnlyFrom"] == 28
    assert body["competition"] == "Egyptian Premier League" and body["sameLeague"] is False


def test_no_goalkeeper_curve_is_drawn_because_none_exists(client, auth, world, db):
    org = world["orgs"]["a"]
    gk = _add_player(db, org, "Curve Keeper", age=26, position="GK", shots=1, n_matches=0)
    _write(db, gk, org)
    body = _get(client, auth, gk)
    assert body["curve"] is None and "No goalkeeper curve" in body["note"]


def test_an_age_the_curve_does_not_cover_gets_the_curve_and_no_reading(client, auth, world, db):
    org = world["orgs"]["a"]
    young = _add_player(db, org, "Curve Teen", age=18.5, position="ST", shots=1, n_matches=0)
    _write(db, young, org)
    body = _get(client, auth, young)
    assert body["curve"] is not None and "nothing is said about his age" in body["note"]


def test_a_footystats_season_gives_the_group_from_its_own_field(client, auth, world, db):
    org = world["orgs"]["a"]
    mid = _add_player(db, org, "Curve Import", age=25.5, position=None, shots=1, n_matches=0)
    _write(db, mid, org, schema="football.season_basic.v1",
           metrics={"position_group": "midfielder", "appearances": 20, "minutes_played": 1500, "goals": 2,
                    "assists": 1})
    assert _get(client, auth, mid)["group"] == "midfielder"


def test_nothing_is_read_without_analytics_consent_or_without_seasons(client, auth, world, db):
    org = world["orgs"]["a"]
    withheld = _add_player(db, org, "Curve Withheld", age=25, position="CM", shots=1, n_matches=0)
    _write(db, withheld, org)
    withdraw_analytics(db, withheld)
    body = _get(client, auth, withheld)
    assert body["curve"] is None and body["age"] is None and "consent" in body["note"]

    academy = _add_player(db, org, "Curve Academy", age=15, position="CM", shots=1, n_matches=0)
    assert _get(client, auth, academy)["note"] == "No league seasons on record."
