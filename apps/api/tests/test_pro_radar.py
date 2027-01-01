"""The radar and similar players of a professional, from the league season
(app/services/pro_radar.py). The league is test_gaps.py's: nine strikers, each more dangerous than
the one before."""

from __future__ import annotations

import uuid

from tests.conftest import _add_player, withdraw_analytics
from tests.test_gaps import LEAGUE, SEASON, _season, league  # noqa: F401


def _radar(client, auth, player, who="scout", **params):
    response = client.get(f"/players/{player.id}/radar", headers=auth(who), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _similar(client, auth, player, who="scout"):
    return client.get(f"/players/{player.id}/similar", headers=auth(who)).json()


def test_the_radar_says_what_the_scouting_report_says(client, auth, league):  # noqa: F811
    best = league[1][-1]
    body = _radar(client, auth, best)
    assert body["basis"] == "season"
    assert body["population"] == f"strikers in the {LEAGUE} {SEASON}: 8 others with 450 minutes or more"
    core = {a["key"]: (a["value"], a["percentile"]) for a in body["axes"] if a["core"]}
    assert core["npxg_per_90"][1] > 90
    report = client.get(f"/players/{best.id}/scouting-report", headers=auth("scout")).json()["report"]
    evidence = {e["key"]: (e["value"], e["percentile"])
                for area in report["areas"] if area["graded"] for e in area["evidence"]}
    assert core == evidence


def test_statistics_outside_the_role_are_sent_but_not_marked_as_its_own(client, auth, league):  # noqa: F811
    axes = {a["key"]: a["core"] for a in _radar(client, auth, league[1][0])["axes"]}
    assert len(axes) == 13 and axes["npxg_per_90"] and not axes["tackles_per_90"]


def test_match_records_can_be_asked_for_and_are_the_answer_without_a_season(client, auth, world, league):  # noqa: F811
    striker = league[1][0]
    assert _radar(client, auth, striker, basis="matches")["basis"] == "matches"
    assert _radar(client, auth, world["players"]["adult_a"], who="federation")["basis"] == "matches"
    refused = client.get(f"/players/{striker.id}/radar", headers=auth("scout"), params={"basis": "other"})
    assert refused.status_code == 422


def test_a_child_in_the_league_is_not_measured_against_adults(client, auth, db, league):  # noqa: F811
    clubs, _ = league
    child = _add_player(db, clubs[0], "Radar Child", age=16, position="ST", shots=1, n_matches=0)
    _season(db, child, clubs[0], npxg=9.0)
    db.flush()
    assert _radar(client, auth, child, who="federation")["basis"] == "matches"
    assert _similar(client, auth, child, who="federation")["basis"] == "matches"


def test_without_consent_there_is_neither_and_no_place_in_the_others(client, auth, db, league):  # noqa: F811
    from app.models.enums import ConsentPurpose
    from app.services.access import has_consent

    clubs, strikers = league
    extra = _add_player(db, clubs[0], "Radar Extra", age=25, position="ST", shots=1, n_matches=0)
    _season(db, extra, clubs[0], npxg=5.0)
    db.flush()
    assert ": 9 others" in _radar(client, auth, strikers[0])["population"]
    withdraw_analytics(db, extra)
    assert not has_consent(db, extra.id, ConsentPurpose.ANALYTICS.value)
    assert ": 8 others" in _radar(client, auth, strikers[0])["population"]
    own = _radar(client, auth, extra, who="federation")
    assert own["axes"] == [] and "consent" in own["note"].lower()
    names = {i["fullName"] for i in _similar(client, auth, strikers[0], who="federation")["items"]}
    assert "Radar Extra" not in names


def test_the_league_is_read_only_for_a_player_with_a_season_and_once(client, auth, world, league, monkeypatch):  # noqa: F811
    from app.services import gaps

    read, real = [], gaps._player_rows
    monkeypatch.setattr(gaps, "_player_rows", lambda db: read.append(1) or real(db))
    youth = world["players"]["minor_ok_a"]
    _radar(client, auth, youth, who="federation")
    _similar(client, auth, youth, who="federation")
    assert read == []
    _radar(client, auth, league[1][0])
    _similar(client, auth, league[1][0])
    assert read == [1, 1]


def test_similar_professionals_are_by_style_and_only_ones_the_caller_may_see(
    client, auth, db, league, monkeypatch  # noqa: F811
):
    from app.services import pro_radar

    clubs, strikers = league
    # Two alike in style, high on aerials and low on the rest, one with far more minutes.
    for name in ("Radar Tower A", "Radar Tower B"):
        tower = _add_player(db, clubs[1], name, age=26, position="ST", shots=1, n_matches=0)
        _season(db, tower, clubs[1], npxg=3.0)
        db.flush()
        from app.models.performance_entry import PerformanceEntry

        entry = db.query(PerformanceEntry).filter_by(player_id=tower.id,
                                                     schema_ref="football.season_aggregate.v2").one()
        entry.metrics = {**entry.metrics, "aerial_duels_won": 55, "crosses": 1}
        strikers.append(tower)
    db.flush()
    body = _similar(client, auth, strikers[-2])
    first = body["items"][0]
    assert body["basis"] == "season" and first["fullName"] == "Radar Tower B"
    assert first["similarity"] > 90 and first["season"] == f"{LEAGUE} {SEASON}" and first["club"] == clubs[1].name
    assert "aerial duels won" in " ".join(first["alike"]) and first["distance"] is None

    # The same season again, played by a child: as alike as can be, and still not listed.
    child = _add_player(db, clubs[1], "Radar Tower Child", age=16, position="ST", shots=1, n_matches=0)
    _season(db, child, clubs[1], npxg=3.0)
    db.flush()
    entry = db.query(PerformanceEntry).filter_by(player_id=child.id, schema_ref="football.season_aggregate.v2").one()
    entry.metrics = {**entry.metrics, "aerial_duels_won": 55, "crosses": 1}
    db.flush()
    names = [i["fullName"] for i in _similar(client, auth, strikers[-2], who="federation")["items"]]
    assert "Radar Tower B" in names and "Radar Tower Child" not in names

    hidden = uuid.UUID(first["playerId"])
    real = pro_radar.may_view
    monkeypatch.setattr(pro_radar, "may_view",
                        lambda db, caller, p: (False, None) if p.id == hidden else real(db, caller, p))
    assert first["playerId"] not in {i["playerId"] for i in _similar(client, auth, strikers[-2])["items"]}


def test_a_professional_who_cannot_be_compared_is_told_the_real_reason(client, auth, db, league):  # noqa: F811
    from app.models.performance_entry import PerformanceEntry

    clubs, _ = league
    keeper = _add_player(db, clubs[0], "Radar Keeper", age=25, position="GK", shots=1, n_matches=0)
    short = _add_player(db, clubs[0], "Radar Short", age=25, position="ST", shots=1, n_matches=0)
    for player in (keeper, short):
        _season(db, player, clubs[0], npxg=1.0)
    db.flush()
    entry = db.query(PerformanceEntry).filter_by(player_id=short.id, schema_ref="football.season_aggregate.v2").one()
    entry.metrics = {**entry.metrics, "minutes_played": 600}
    db.flush()
    for body in (_radar(client, auth, keeper), _similar(client, auth, keeper)):
        assert "no goalkeeping statistics" in body["note"]
    # Enough for the radar, not for style.
    assert _radar(client, auth, short)["axes"]
    assert "600 minutes" in _similar(client, auth, short)["note"] and "900" in _similar(client, auth, short)["note"]
