"""Explaining a marked pass (ml/vision/moments.py), on invented runs with known answers."""

from __future__ import annotations

import numpy as np
import pytest

from ml.vision.moments import explain, replay_block, window
from ml.vision.stats import FULL_SIZE, Series

STEP = 0.2
T = np.arange(0, 10 + STEP / 2, STEP)


def _run(x: float, y: float, speed: float, team: int, role: str = "player", keep: np.ndarray | None = None) -> Series:
    keep = np.ones(len(T), bool) if keep is None else keep
    return Series(T[keep], np.stack([x + speed * T, np.full(len(T), y)], axis=1)[keep], role, team)


def _scene(**changes) -> dict:
    tracks = {1: _run(20, 30, 7.0, 0), 2: _run(20, 32, 4.0, 1), 3: _run(15, 10, 0.0, 1),
              4: _run(10, 10, 0.0, 0), **changes.get("tracks", {})}
    return replay_block(tracks, STEP, FULL_SIZE)


def _explain(replay: dict, **changes) -> dict:
    marked = {"passer": 4, "receiver": 1, "kick": 2.0, "arrive": 4.0} | changes
    return explain(replay, **marked)


def test_a_free_kicker_and_a_runner_nobody_catches() -> None:
    said = _explain(_scene())
    assert said["pressure"] == {"track": 3, "metres": 5.0, "free": True}
    assert (said["pace"]["track"], said["pace"]["defender"], said["pace"]["faster"]) == (1, 2, True)
    assert said["pace"]["kmh"] == pytest.approx(25.2, abs=0.4)
    assert said["pace"]["defender_kmh"] == pytest.approx(14.4, abs=0.4)


def test_a_close_defender_is_pressure_and_a_goalkeeper_is_not_a_defender() -> None:
    assert _explain(_scene(tracks={5: _run(11, 10, 0, 1)}))["pressure"] == {"track": 5, "metres": 1.0, "free": False}
    assert _explain(_scene(tracks={5: _run(11, 10, 0, 1, role="keeper")}))["pressure"]["track"] == 3


def test_a_short_hole_is_filled_and_a_long_one_is_not_guessed() -> None:
    short, long = (T < 3.0) | (T > 3.7), (T < 2.6) | (T > 4.4)
    assert _explain(_scene(tracks={1: _run(20, 30, 7.0, 0, keep=short)}))["pace"] is not None
    assert _explain(_scene(tracks={1: _run(20, 30, 7.0, 0, keep=long)}))["pace"] is None


def test_an_impossible_speed_or_a_lost_passer_gives_no_answer() -> None:
    assert _explain(_scene(tracks={1: _run(0, 30, 12.0, 0)}))["pace"] is None
    assert _explain(_scene(tracks={4: _run(10, 10, 0, 0, keep=T > 5)}))["pressure"] is None


def test_the_ball_has_to_arrive_after_the_kick() -> None:
    for arrive in (1.0, 2.0, 30.0):
        with pytest.raises(ValueError):
            _explain(_scene(), arrive=arrive)


def test_a_pass_goes_to_another_player_of_the_same_team() -> None:
    for receiver in (4, 2, 99):
        with pytest.raises(ValueError):
            _explain(_scene(), receiver=receiver)


def test_the_replay_starts_where_the_track_does_and_leaves_bad_boxes_out() -> None:
    late = _run(20, 30, 0.0, 0, keep=T >= 4.0)
    far = _run(300, 30, 0.0, 1)
    tracks = {t["track"]: t for t in replay_block({1: late, 2: far}, STEP, FULL_SIZE)["tracks"]}
    assert set(tracks) == {1} and tracks[1]["start"] == 20 and tracks[1]["xy"][0] == [20.0, 30.0]
    part = window(_scene(), 4.0, 1.0)
    assert part[0]["start"] == 20 and len(part[0]["xy"]) == 6
