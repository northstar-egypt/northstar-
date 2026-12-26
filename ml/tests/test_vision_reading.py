"""Reading marked moments (ml/danger, ml/vision/reading.py, movement.py) on invented scenes."""

from __future__ import annotations

import numpy as np
import pytest

from ml.danger import data, model
from ml.vision.movement import players, sprints
from ml.vision.reading import NotAMoment, attacks_right, freeze, read

SIZE = (105.0, 68.0)
N = 101  # twenty seconds at five samples a second


def _track(n: int, team: int, x: float, y: float, vx: float = 0.0, role: str = "player", hole: tuple[int, int] | None = None) -> dict:
    xy = [[round(x + vx * i / 5, 2), float(y)] for i in range(N)]
    for i in range(*(hole or (0, 0))):
        xy[i] = None
    return {"track": n, "team": team, "role": role, "start": 0, "xy": xy}


def _scene(*extra: dict, flip: bool = False) -> dict:
    """Team 0 attacks to the right. Team 1 defends in two lines in front of its own box."""
    tracks = [_track(1, 0, 3, 34, role="keeper"), _track(2, 0, 30, 20), _track(3, 0, 32, 40), _track(4, 0, 88, 34),
              _track(10, 1, 102, 34, role="keeper"),
              *(_track(11 + k, 1, 82, 16 + 12 * k) for k in range(4)), *(_track(15 + k, 1, 68, 16 + 12 * k) for k in range(4)),
              *extra]
    if flip:
        for t in tracks:
            t["xy"] = [None if p is None else [105 - p[0], 68 - p[1]] for p in t["xy"]]
    return {"step": 0.2, "tracks": tracks}


@pytest.mark.parametrize("flip", [False, True])
def test_a_safe_pass_at_the_back_breaks_nothing(flip) -> None:
    said = read(_scene(flip=flip), SIZE, 2, 5.0, 3, 6.0)
    assert (said["kind"], said["verdict"]) == ("pass", "calm")
    assert said["after"] < 0.05 and said["agree"] == 1.0


@pytest.mark.parametrize("flip", [False, True])
def test_a_pass_in_behind_the_line_opened_them_up(flip) -> None:
    said = read(_scene(flip=flip), SIZE, 3, 5.0, 4, 6.5)
    assert said["verdict"] == "opened" and said["after"] - said["before"] > 0.05
    assert said["forward"] == 56.0


def test_who_is_clicked_second_says_what_it_was() -> None:
    scene = _scene(_track(5, 0, 40, 30, vx=2.0))
    assert read(scene, SIZE, 5, 2.0, 5, 6.0)["kind"] == "carry"
    assert read(scene, SIZE, 2, 2.0, 15, 4.0)["kind"] == "lost"
    shot = read(scene, SIZE, 4, 2.0)
    assert shot["kind"] == "shot" and shot["shot"]["metres"] == 17.0 and 0.05 < shot["shot"]["xg"] < 0.4


def test_an_offside_teammate_is_not_a_pass_that_was_on() -> None:
    def option(*extra: dict) -> dict:
        return next(o for o in read(_scene(*extra), SIZE, 3, 5.0, 2, 6.0)["options"] if o["track"] == 4)

    # At 88 m, behind a line at 82 m, with only the keeper beyond.
    assert option()["offside"] and not option()["on"] and not option()["better"]
    # One more defender deeper than they are plays them on.
    assert not option(_track(30, 1, 95, 60))["offside"]


def test_a_runner_owns_the_grass_in_front_of_them() -> None:
    from ml.vision.space import owned

    still = {"step": 0.2, "tracks": [_track(1, 0, 40, 34), _track(2, 1, 60, 34)]}
    middle = np.array([[50.0, 34.0], [42.0, 34.0], [58.0, 34.0]])
    assert owned(still, 1.0, middle) == pytest.approx([0.5, 0.99, 0.01], abs=0.02)
    # At 40 m after a second at 6 m/s, the one already running gets to the middle first.
    running = {"step": 0.2, "tracks": [_track(1, 0, 34, 34, vx=6.0), _track(2, 1, 60, 34)]}
    assert owned(running, 1.0, middle)[0] > 0.8
    assert owned({"step": 0.2, "tracks": [_track(1, 0, 40, 34)]}, 1.0, middle) is None


def test_marking_backwards_is_read_the_right_way_round() -> None:
    assert read(_scene(), SIZE, 4, 6.5, 3, 5.0) == read(_scene(), SIZE, 3, 5.0, 4, 6.5)


def test_losing_the_ball_near_your_own_goal_is_exposed_and_far_away_is_not() -> None:
    near = read(_scene(_track(5, 0, 14, 34), _track(20, 1, 15, 34), *(_track(30 + k, 0, 40, 10 * k) for k in range(5))), SIZE, 5, 2.0, 20, 3.0)
    assert near["verdict"] == "exposed" and near["behind_ball"] == 1  # only the player who lost it
    assert read(_scene(*(_track(30 + k, 0, 20, 10 * k) for k in range(5))), SIZE, 4, 2.0, 12, 3.0)["verdict"] == "calm"


def test_what_cannot_be_one_action_is_refused_in_words() -> None:
    for args in ((99, 1.0, 2, 2.0), (2, 1.0, 99, 2.0), (2, 1.0, 3, 1.0), (2, 1.0, 3, 19.0), (2, 1.0, 3, None)):
        with pytest.raises(NotAMoment):
            read(_scene(), SIZE, *args)


def test_no_verdict_when_a_player_was_lost_or_too_few_defenders_were_followed() -> None:
    lost = _scene(_track(5, 0, 60, 30, hole=(20, 40)))
    assert read(lost, SIZE, 2, 1.0, 5, 6.0)["verdict"] is None
    few = {"step": 0.2, "tracks": [t for t in _scene()["tracks"] if t["track"] not in range(13, 19)]}
    assert read(few, SIZE, 3, 5.0, 4, 6.5)["verdict"] is None


def test_a_verdict_a_shaky_click_would_change_is_not_given() -> None:
    # The danger rises just past the line, so a metre either way decides it.
    said = [read(_scene(_track(5, 0, x, 34)), SIZE, 3, 5.0, 5, 6.5) for x in np.arange(60, 88, 1.0)]
    assert any(s["verdict"] is None and s["agree"] < 0.8 for s in said)
    assert said[0]["verdict"] != "opened" and said[-1]["verdict"] == "opened"


def test_the_way_a_team_attacks_comes_from_the_goalkeepers() -> None:
    assert attacks_right(_scene(), 0, 5, 105) is True and attacks_right(_scene(), 1, 5, 105) is False
    assert attacks_right(_scene(flip=True), 0, 5, 105) is False
    assert attacks_right({"step": 0.2, "tracks": [_track(1, 0, 3, 3)]}, 0, 5, 105) is None


def test_a_paused_moment_has_shapes_and_who_was_free() -> None:
    scene = _scene(_track(5, 0, 60, 60), _track(6, 0, 50, 34))
    said = freeze(scene, SIZE, 4.0, holder=6)
    team, = said["teams"]  # team 0 has too few players here for a shape
    assert (team["team"], team["width"], team["depth"], team["area"]) == (1, 36.0, 14.0, 504)
    assert team["gap"]["metres"] == 12.0 and set(team["back"]) == {11, 12, 13, 14}
    free = {o["track"]: o for o in said["options"]}
    assert set(free) == {2, 3, 4, 5} and free[2]["on"] and free[4]["danger"] > free[2]["danger"]
    with pytest.raises(NotAMoment):
        freeze(scene, SIZE, 4.0, holder=99)


def test_a_space_too_wide_to_believe_is_left_out() -> None:
    scene = _scene()
    scene["tracks"][5:9] = [_track(11 + k, 1, 82, y) for k, y in enumerate((8, 14, 44, 50))]
    team, = freeze(scene, SIZE, 4.0)["teams"]
    assert team["gap"] is None


def test_more_defenders_in_the_way_is_never_more_danger_and_more_room_is() -> None:
    ball, alone = (90.0, 34.0), np.array([[60.0, 10.0]])
    crowd = np.array([[92.0, 34.0], [95.0, 33.0], [97.0, 35.0]])
    assert model.danger(ball, crowd) < model.danger(ball, alone)
    assert model.shot_chance(ball, crowd) < model.shot_chance(ball, alone)
    assert model.danger((20, 34), alone) < 0.02
    assert model.pass_chance((50, 34), (70, 34), [[60, 34]]) < model.pass_chance((50, 34), (70, 34), [[60, 50]])


def test_a_pass_cut_out_is_held_against_whoever_it_was_aimed_at() -> None:
    row = {"ball": (50, 34), "mates": [(80, 34), (50, 60)], "aim": (60, 34.5)}
    assert data.target(row) == (80, 34)
    assert data.target({**row, "aim": (40, 34)}) is None


def test_moments_know_whether_a_shot_followed() -> None:
    def event(n, kind, second, **more):
        return {"id": n, "type": {"name": kind}, "period": 1, "timestamp": f"00:00:{second:06.3f}", "team": {"id": 1},
                "location": [60, 40], **more}

    events = [event("a", "Carry", 1), event("b", "Carry", 20), event("s", "Shot", 25, shot={"type": {"name": "Open Play"}}),
              event("p", "Pass", 24, **{"pass": {"type": {"name": "Corner"}, "end_location": [1, 1]}})]
    around = {"visible_area": [0, 0, 120, 0, 120, 80, 0, 80], "freeze_frame": [{"teammate": False, "actor": False, "keeper": False, "location": [80, 40]}]}
    rows = data.moments(events, [{"event_uuid": e["id"], **around} for e in events], 7)
    assert [(r["id"], r["shot"], r["ahead_seen"]) for r in rows] == [("a", False, True), ("b", True, True)]
    assert rows[0]["foes"] == [(70.0, 34.0)]


def test_a_clear_sprint_is_listed_and_a_jump_or_a_jog_is_not() -> None:
    scene = _scene(_track(5, 0, 10, 60, vx=8.0), _track(6, 0, 10, 62, vx=5.0), _track(7, 0, 0, 64, vx=14.0))
    found, = sprints(scene)
    assert (found["track"], found["kmh"]) == (5, 28.8)


def test_room_and_the_last_third_go_by_the_way_the_team_attacks() -> None:
    scene = _scene()
    for t in scene["tracks"]:
        t["xy"] = t["xy"] * 2
    flipped = _scene(flip=True)
    for t in flipped["tracks"]:
        t["xy"] = t["xy"] * 2
    for s in (scene, flipped):
        four = next(p for p in players(s, SIZE) if p["track"] == 4)
        assert four["final_third"] == 1.0 and four["room_m"] == pytest.approx(8.5, abs=0.1)
        assert next(p for p in players(s, SIZE) if p["track"] == 2)["final_third"] == 0.0
