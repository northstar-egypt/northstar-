"""The academy test day: the test list, logging a test day, and the profile's results."""

from __future__ import annotations

from datetime import date, timedelta

TODAY = date.today()


def _day(on: date, **values):
    units = {"dribble_slalom_s": "s", "lspt_s": "s", "sprint_30m_s": "s", "agility_505_s": "s",
             "cmj_cm": "cm", "yoyo_ir1_m": "m"}
    return {"measuredAt": on.isoformat(), "acknowledgeWarnings": False,
            "metrics": [{"metric": k, "value": v, "unit": units[k]} for k, v in values.items()]}


def test_the_test_list_puts_skill_first_with_how_to_run_each(client, auth):
    tests = client.get("/test-day", headers=auth("coach_a")).json()
    assert [t["group"] for t in tests[:2]] == ["skill", "skill"]
    assert {t["metric"] for t in tests} == {"dribble_slalom_s", "lspt_s", "sprint_30m_s", "agility_505_s",
                                            "cmj_cm", "yoyo_ir1_m"}
    assert all(t["how"] and t["plausibleLow"] < t["plausibleHigh"] for t in tests)
    assert next(t for t in tests if t["metric"] == "cmj_cm")["higherIsBetter"] is True


def test_a_coach_logs_a_test_day_and_the_profile_shows_it(client, auth, world):
    player = world["players"]["adult_a"]
    earlier = client.post(f"/players/{player.id}/measurements", headers=auth("coach_a"),
                          json=_day(TODAY - timedelta(days=180), lspt_s=58.0))
    assert earlier.status_code == 201, earlier.text
    saved = client.post(f"/players/{player.id}/measurements", headers=auth("coach_a"),
                        json=_day(TODAY, dribble_slalom_s=12.4, lspt_s=52.5, cmj_cm=34.0, yoyo_ir1_m=1480))
    assert saved.status_code == 201, saved.text

    results = {r["metric"]: r for r in client.get(f"/players/{player.id}/profile", headers=auth("coach_a")).json()["testDay"]}
    assert set(results) == {"dribble_slalom_s", "lspt_s", "cmj_cm", "yoyo_ir1_m"}
    lspt = results["lspt_s"]
    assert (lspt["group"], lspt["value"], lspt["previous"], lspt["higherIsBetter"]) == ("skill", 52.5, 58.0, False)
    assert results["cmj_cm"]["group"] == "physical"
    # One player tested: too few in the age group for a percentile, so none is invented.
    assert all(r["percentile"] is None for r in results.values())


def test_an_impossible_result_is_refused_with_the_reason(client, auth, world):
    player = world["players"]["adult_a"]
    response = client.post(f"/players/{player.id}/measurements", headers=auth("coach_a"),
                           json=_day(TODAY, sprint_30m_s=45.0))
    assert response.status_code == 422
    assert "30 m sprint time" in " ".join(response.json()["detail"]["problems"])
