"""Football first on the squad table: each row carries the player's strongest skill and how much
he has played lately (app/services/views.py build_squad, app/services/radar.py strengths)."""

from __future__ import annotations


def _rows(client, auth):
    return {r["player"]["id"]: r for r in client.get("/players", headers=auth("coach_a")).json()}


def test_the_strongest_skill_is_the_radars_own_percentile(client, auth, forwards):
    rows = _rows(client, auth)
    best, worst = rows[str(forwards[-1].id)], rows[str(forwards[0].id)]
    # Only shots differ between these forwards, so shots is everyone's strongest skill.
    assert best["strength"]["key"] == "shots"
    assert best["strength"]["percentile"] > 90
    assert worst["strength"]["percentile"] < 10
    assert "forwards, boys aged 15" in best["strength"]["population"]
    radar = client.get(f"/players/{forwards[-1].id}/radar", headers=auth("coach_a")).json()
    shots = next(a for a in radar["axes"] if a["key"] == "shots")
    assert best["strength"]["percentile"] == shots["percentile"]


def test_distance_is_never_the_strongest_skill(client, auth, db, forwards):
    from app.models.performance_entry import PerformanceEntry

    # The weakest shooter now runs far more than anyone; distance is still not his strength.
    for entry in db.query(PerformanceEntry).filter_by(player_id=forwards[0].id):
        entry.metrics = {**entry.metrics, "distance_km": 14.0}
    db.flush()
    from app.services import similar

    similar.reset_cache()
    row = _rows(client, auth)[str(forwards[0].id)]
    assert row["strength"] is None or row["strength"]["key"] != "distance_km"


def test_recent_matches_are_counted(client, auth, forwards):
    row = _rows(client, auth)[str(forwards[-1].id)]
    assert row["matchesLast90Days"] > 0
