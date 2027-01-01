"""The height forecast on the player profile.

The test that matters most is the first one: the number on the screen must be the graded model
in ml/forecasting run on this database, not a re-implementation that drifts from it. After that,
the band is always there around a forecast, adults get a flat line, and every "no forecast" case
says why instead of drawing something.

The population is built here, inside the rolled-back transaction, so the tests do not depend on
whatever the database was seeded with. If the database also holds the synthetic dataset, the
model learns from both, which is why assertions compare against the model rather than against
fixed centimetres.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from tests.conftest import TODAY, withdraw_analytics


@pytest.fixture
def population(db, world):
    """Sixty children and twenty adults, measured every 60 days for three years.

    Children grow 6 cm a year with a little deterministic wobble, so the walk-forward run has
    hundreds of past forecasts per horizon to learn a band from. Everyone holds analytics
    consent, as everyone does after signing up; the consent tests withdraw it.
    """
    from app.models.consent import Consent
    from app.models.enums import ConsentPurpose
    from app.models.measurement import Measurement
    from app.models.player import Player

    def add(name: str, dob: date, start_cm: float, rate: float) -> Player:
        player = Player(
            id=uuid.uuid4(),
            full_name=name,
            date_of_birth=dob,
            sex="male",
            nationality=["EG"],
            primary_sport="football",
            is_minor=(TODAY - dob).days < 18 * 365.25,
        )
        db.add(player)
        db.add(
            Consent(
                id=uuid.uuid4(),
                player_id=player.id,
                purpose=ConsentPurpose.ANALYTICS.value,
                granted=True,
                granted_by="guardian",
                guardian_name="Test Guardian",
                valid_from=TODAY - timedelta(days=4 * 365),
                valid_until=None,
            )
        )
        when = TODAY - timedelta(days=3 * 365)
        index = 0
        while when <= TODAY - timedelta(days=20):
            years = (when - (TODAY - timedelta(days=3 * 365))).days / 365.25
            wobble = ((index * 7) % 5 - 2) * 0.2
            db.add(
                Measurement(
                    player_id=player.id,
                    measured_at=when,
                    metric="height_cm",
                    value=Decimal(str(round(start_cm + rate * years + wobble, 1))),
                    unit="cm",
                    source="coach_logged",
                )
            )
            when += timedelta(days=60)
            index += 1
        return player

    kids = [
        add(f"Forecast Child {i}", TODAY - timedelta(days=int((10 + i % 6) * 365.25)), 135 + i % 9, 6.0)
        for i in range(60)
    ]
    adults = [
        add(f"Forecast Adult {i}", TODAY - timedelta(days=int((22 + i % 8) * 365.25)), 170 + i % 7, 0.0)
        for i in range(20)
    ]
    db.flush()
    from app.services import forecast

    forecast.reset_cache()
    return {"kids": kids, "adults": adults}


def test_the_profile_forecast_is_the_graded_model(db, population):
    """Same number as the evaluated XGBoost forecaster on the same rows, to the millimetre."""
    # The service first: importing it is what puts the repository's ml/ on the path.
    from app.services import forecast
    from ml.challengers.xgb_forecast import xgboost_forecast
    from ml.forecasting.models import Snapshot

    child = population["kids"][0]
    result = forecast.forecast_height(db, child, today=TODAY)
    assert len(result.points) == 3

    histories = forecast._histories(db, TODAY)
    snapshot = Snapshot(TODAY, histories)
    for point in result.points:
        expected = xgboost_forecast(snapshot, histories[str(child.id)], point["date"])
        assert point["value"] == pytest.approx(round(expected, 1))


def test_a_new_measurement_moves_the_forecast_at_once(db, population):
    """The model is cached, but the player's own readings are not: a height a coach has just
    logged must change that player's forecast on the next page load."""
    from app.models.measurement import Measurement
    from app.services import forecast

    child = population["kids"][6]
    before = forecast.forecast_height(db, child, today=TODAY)
    last = max(child.measurements, key=lambda m: m.measured_at)
    db.add(
        Measurement(
            player_id=child.id,
            measured_at=TODAY,
            metric="height_cm",
            value=last.value + Decimal("4.0"),
            unit="cm",
            source="coach_logged",
        )
    )
    db.flush()
    after = forecast.forecast_height(db, child, today=TODAY)
    assert after.points[0]["value"] > before.points[0]["value"]


def test_an_out_of_date_model_is_served_while_one_refresh_runs(db, population, monkeypatch):
    """Building takes seconds, so a model from yesterday is used at once and rebuilt in the
    background, never by the request itself, and never by two threads at a time."""
    import threading

    from app.services import forecast

    forecast.forecast_height(db, population["kids"][0], today=TODAY)
    built = forecast._get_model(db, TODAY)

    started = threading.Event()
    release = threading.Event()
    calls = []

    def fake_refresh(today, generation):
        calls.append(today)
        started.set()
        release.wait(5)
        with forecast._lock:
            forecast._refreshing = False

    monkeypatch.setattr(forecast, "_refresh_in_background", fake_refresh)
    tomorrow = TODAY + timedelta(days=1)
    result = forecast.forecast_height(db, population["kids"][0], today=tomorrow)
    assert result.points, "the out-of-date model should still answer"
    assert forecast._get_model(db, tomorrow) is built
    assert started.wait(5)
    assert calls == [tomorrow], "exactly one refresh, however many requests arrive"
    release.set()


def test_every_point_carries_a_band_around_it(db, population):
    from app.services import forecast

    result = forecast.forecast_height(db, population["kids"][3], today=TODAY)
    assert [p["date"] for p in result.points] == [
        TODAY + timedelta(days=d) for d in forecast.HORIZONS_DAYS
    ]
    for point in result.points:
        assert point["lower"] < point["value"] < point["upper"]
    assert result.origin == TODAY
    assert "80%" in result.note and "fell inside the band" in result.note


def test_a_growing_child_is_forecast_to_grow(db, population):
    from app.services import forecast

    child = population["kids"][5]
    last = float(max(child.measurements, key=lambda m: m.measured_at).value)
    result = forecast.forecast_height(db, child, today=TODAY)
    assert result.points[-1]["value"] > last


def test_an_adult_gets_a_flat_line(db, population):
    """Last value is still the best model for adults in the evaluation, so they get it."""
    from app.services import forecast

    adult = population["adults"][0]
    last = float(max(adult.measurements, key=lambda m: m.measured_at).value)
    result = forecast.forecast_height(db, adult, today=TODAY)
    assert result.points
    assert {p["value"] for p in result.points} == {round(last, 1)}
    assert result.note.startswith("Adult")


def test_one_reading_is_not_enough(db, population):
    from app.models.measurement import Measurement
    from app.models.player import Player
    from app.services import forecast

    from app.models.consent import Consent
    from app.models.enums import ConsentPurpose

    player = Player(
        id=uuid.uuid4(),
        full_name="One Reading",
        date_of_birth=TODAY - timedelta(days=12 * 365),
        sex="male",
        nationality=["EG"],
        primary_sport="football",
        is_minor=True,
    )
    db.add(player)
    db.add(
        Consent(
            id=uuid.uuid4(),
            player_id=player.id,
            purpose=ConsentPurpose.ANALYTICS.value,
            granted=True,
            granted_by="guardian",
            valid_from=TODAY - timedelta(days=30),
        )
    )
    db.add(
        Measurement(
            player_id=player.id,
            measured_at=TODAY - timedelta(days=10),
            metric="height_cm",
            value=Decimal("150.0"),
            unit="cm",
            source="coach_logged",
        )
    )
    db.flush()
    forecast.reset_cache()
    result = forecast.forecast_height(db, player, today=TODAY)
    assert result.points == []
    assert "at least two" in result.note


def test_a_stale_history_gets_no_forecast(db, population):
    """A year after the last reading is beyond anything the model was checked on."""
    from app.services import forecast

    child = population["kids"][1]
    later = TODAY + timedelta(days=400)
    result = forecast.forecast_height(db, child, today=later)
    assert result.points == []
    assert "more than a year ago" in result.note


def test_no_band_means_no_forecast(db, population, monkeypatch):
    """With too little history to learn a band from, nothing is drawn at all."""
    from app.services import forecast

    monkeypatch.setattr(forecast, "MIN_INTERVAL_HISTORY", 10**9)
    result = forecast.forecast_height(db, population["kids"][2], today=TODAY)
    assert result.points == []
    assert "uncertainty band" in result.note


def test_missing_date_of_birth_is_said_plainly(db, population):
    from app.services import forecast

    child = population["kids"][4]
    child.date_of_birth = None
    result = forecast.forecast_height(db, child, today=TODAY)
    assert result.points == []
    assert "date of birth" in result.note


def test_the_profile_endpoint_carries_the_forecast(client, auth, db, population):
    """End to end through the API, as the admin (who may view any player)."""
    child = population["kids"][0]
    growth = client.get(f"/players/{child.id}/profile", headers=auth("admin")).json()["growth"]
    assert len(growth["forecast"]) == 3
    assert growth["forecastFrom"] == TODAY.isoformat()
    assert growth["forecastNote"].startswith("XGBoost")
    for point in growth["forecast"]:
        assert point["lower"] < point["value"] < point["upper"]


def test_the_band_is_learned_from_the_players_own_gender(db, population):
    """Girls' forecasts are less accurate (fewer of them to learn from), so a girl's band must
    come from girls' past errors, not from a pool dominated by boys."""
    from app.services import forecast
    from ml.forecasting.walk_forward import horizon_band, quantile

    child = population["kids"][0]
    result = forecast.forecast_height(db, child, today=TODAY)
    model = forecast._get_model(db, TODAY)
    for days, point in zip(forecast.HORIZONS_DAYS, result.points):
        errors = model.errors[("youth", "male", horizon_band(days))]
        assert point["lower"] == pytest.approx(round(point["value"] + quantile(errors, 0.1), 1), abs=0.11)
        assert point["upper"] == pytest.approx(round(point["value"] + quantile(errors, 0.9), 1), abs=0.11)
    assert all(key[1] in ("male", "female") for key in model.errors)
    assert "for boys" in result.note


def test_withdrawn_analytics_consent_means_no_forecast(db, population):
    """Forecasting a child's height is analytics on their data. Once the guardian withdraws
    that consent, the profile draws nothing and says why, on the very next request."""
    from app.services import forecast

    child = population["kids"][7]
    assert forecast.forecast_height(db, child, today=TODAY).points
    withdraw_analytics(db, child)
    result = forecast.forecast_height(db, child, today=TODAY)
    assert result.points == []
    assert "analytics consent" in result.note


def test_a_player_without_consent_does_not_train_the_model(db, population):
    """Their readings are left out of the population everyone else's forecast learns from."""
    from app.services import forecast

    child = population["kids"][8]
    assert str(child.id) in forecast._histories(db, TODAY)
    withdraw_analytics(db, child)
    assert str(child.id) not in forecast._histories(db, TODAY)


def test_a_consent_change_rebuilds_the_model_without_waiting(db, population, monkeypatch):
    """The model is cached for minutes, but a withdrawal must not wait out the cache: a
    changed consent table starts a rebuild on the next request, even on the same day."""
    from app.services import forecast

    forecast.forecast_height(db, population["kids"][0], today=TODAY)
    calls = []

    def fake_refresh(today, generation):
        calls.append(today)
        with forecast._lock:
            forecast._refreshing = False

    monkeypatch.setattr(forecast, "_refresh_in_background", fake_refresh)
    forecast._get_model(db, TODAY)
    assert calls == [], "nothing changed, so nothing is rebuilt"
    withdraw_analytics(db, population["kids"][9])
    forecast._get_model(db, TODAY)
    assert calls == [TODAY]


@pytest.fixture
def rebuilds(monkeypatch):
    """The days a background rebuild was asked for. None really runs."""
    from app.services import forecast

    calls = []

    def start_instead(target, args=(), daemon=None):
        def start():
            calls.append(args[0])
            forecast._refreshing = False  # the caller holds the lock

        return SimpleNamespace(start=start)

    monkeypatch.setattr(forecast.threading, "Thread", start_instead)
    return calls


def _sign_up(db, name: str):
    """A new boy with two readings and the sign-up consent, as POST /players leaves him."""
    from app.models.consent import Consent
    from app.models.enums import ConsentPurpose
    from app.models.measurement import Measurement
    from app.models.player import Player

    player = Player(id=uuid.uuid4(), full_name=name, date_of_birth=TODAY - timedelta(days=int(12.5 * 365.25)),
                    sex="male", nationality=["EG"], primary_sport="football", is_minor=True)
    db.add(player)
    db.add(Consent(id=uuid.uuid4(), player_id=player.id, purpose=ConsentPurpose.ANALYTICS.value, granted=True,
                   granted_by="guardian", guardian_name="Test Guardian", valid_from=TODAY, valid_until=None))
    for days, cm in ((200, "147.0"), (10, "150.0")):
        db.add(Measurement(player_id=player.id, measured_at=TODAY - timedelta(days=days), metric="height_cm",
                           value=Decimal(cm), unit="cm", source="coach_logged"))
    db.flush()
    return player


def test_new_players_do_not_rebuild_the_model_and_still_get_a_forecast(db, population, rebuilds):
    """A coach adding a squad kept the model rebuilding without a break. A new player waits for
    the next ordinary rebuild, but their own forecast is there at once, from their own readings."""
    from app.services import forecast

    built = forecast._get_model(db, TODAY)
    for i in range(5):
        new = _sign_up(db, f"Forecast New Boy {i}")
        assert forecast.forecast_height(db, new, today=TODAY).points
    assert rebuilds == []
    assert forecast._get_model(db, TODAY) is built

    built.built_at -= forecast._TTL_SECONDS + 1
    forecast._get_model(db, TODAY)
    assert rebuilds == [TODAY], "the ordinary rebuild still comes"


def test_a_withdrawal_after_new_players_still_rebuilds_at_once(db, population, rebuilds):
    from app.services import forecast

    forecast._get_model(db, TODAY)
    _sign_up(db, "Forecast New Boy")
    forecast._get_model(db, TODAY)
    assert rebuilds == []
    withdraw_analytics(db, population["kids"][10])
    # And one more in the same moment, so the number of consents held is the same as before.
    _sign_up(db, "Forecast Another Boy")
    forecast._get_model(db, TODAY)
    assert rebuilds == [TODAY]


def test_a_withdrawal_by_a_player_the_model_never_learned_from_rebuilds_nothing(db, population, rebuilds):
    from app.services import forecast

    forecast._get_model(db, TODAY)
    new = _sign_up(db, "Forecast Brief Boy")
    forecast._get_model(db, TODAY)
    withdraw_analytics(db, new)
    forecast._get_model(db, TODAY)
    assert rebuilds == []
    assert forecast.forecast_height(db, new, today=TODAY).points == [], "his own forecast is gone at once"


def test_new_players_are_checked_once_not_on_every_request(db, population, rebuilds, monkeypatch):
    from app.services import forecast

    forecast._get_model(db, TODAY)
    asked = []
    real = forecast._consent_change_needs_rebuild
    monkeypatch.setattr(forecast, "_consent_change_needs_rebuild", lambda *a: asked.append(1) or real(*a))
    _sign_up(db, "Forecast New Boy")
    for _ in range(4):
        forecast._get_model(db, TODAY)
    assert asked == [1]


def test_a_withdrawal_is_checked_once_while_its_rebuild_is_running(db, population, monkeypatch):
    """Loading every consent holder on each request until the rebuild lands slowed them all."""
    from app.services import forecast

    forecast._get_model(db, TODAY)
    started, asked = [], []
    monkeypatch.setattr(forecast.threading, "Thread", lambda target, args=(), daemon=None: SimpleNamespace(
        start=lambda: started.append(args[0])))  # still running: nothing clears _refreshing
    real = forecast._consent_change_needs_rebuild
    monkeypatch.setattr(forecast, "_consent_change_needs_rebuild", lambda *a: asked.append(1) or real(*a))
    monkeypatch.setattr(forecast, "_refreshing", False)  # put back after the test
    withdraw_analytics(db, population["kids"][11])
    for _ in range(4):
        forecast._get_model(db, TODAY)
    assert (started, asked) == ([TODAY], [1])

    # The rebuild that ran read the consents before another boy's guardian withdrew: once it has
    # finished, the next request sees the difference and starts another.
    monkeypatch.setattr(forecast, "_refreshing", False)
    withdraw_analytics(db, population["kids"][12])
    forecast._get_model(db, TODAY)
    assert (started, asked) == ([TODAY, TODAY], [1, 1])


def test_a_model_with_too_little_to_train_on_does_not_wait_for_new_players(db, population, rebuilds):
    """A database filled while the API is up (the demo's first start) gets its forecasts in
    seconds, not after the cache runs out."""
    from app.services import forecast

    built = forecast._get_model(db, TODAY)
    built.regressor = None
    _sign_up(db, "Forecast First Boy")
    forecast._get_model(db, TODAY)
    assert rebuilds == [TODAY]
