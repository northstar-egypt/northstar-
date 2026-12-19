"""Pitch metres and stats from tracks (ml/vision/pitch.py, ml/vision/stats.py)."""

from __future__ import annotations

import numpy as np
import pytest

from ml.vision.stats import Series, own_goal, player_stats, team_shape


def test_pitch_map_recovers_a_perspective_view() -> None:
    cv2 = pytest.importorskip("cv2")  # optional: ml/vision/requirements.txt
    from ml.vision.pitch import PitchMap

    # A camera's view of the pitch is a homography; mark points on the lines, check a point inside.
    h = np.array([[8.0, -3.0, 400], [0.5, 4.0, 200], [0.0005, -0.004, 1.0]])
    metres = np.array([(x, y) for x in (0, 16.5, 52.5, 88.5, 105) for y in (0, 13.84, 54.16, 68)], float)
    pixels = cv2.perspectiveTransform(metres.reshape(-1, 1, 2), h).reshape(-1, 2)
    inside = np.array([[30.0, 40.0], [70.0, 20.0]])
    seen = cv2.perspectiveTransform(inside.reshape(-1, 1, 2), h).reshape(-1, 2)
    assert np.allclose(PitchMap(pixels, metres).to_metres(seen), inside, atol=0.05)


def test_distance_and_speed_of_a_steady_run() -> None:
    t = np.arange(0, 30, 0.2)  # 30 s at 5 frames a second, running at 4 m/s along the pitch
    s = Series(t, np.stack([10 + 4 * t, np.full_like(t, 30.0)], axis=1))
    stats = player_stats(1, s, step=0.2)
    assert stats.distance_m == pytest.approx(4 * t[-1], rel=0.01)
    assert stats.top_speed_ms == pytest.approx(4.0, abs=0.05)
    assert stats.sprints == 0


def test_a_sprint_is_counted_once() -> None:
    t = np.arange(0, 20, 0.2)
    speed = np.where((t >= 8) & (t < 12), 8.0, 2.0)  # 4 s at 8 m/s inside a jog
    x = np.concatenate([[0.0], np.cumsum(speed[:-1] * 0.2)])
    stats = player_stats(1, Series(t, np.stack([x, np.full_like(x, 34.0)], axis=1)), step=0.2)
    assert stats.sprints == 1
    assert 7.0 < stats.top_speed_ms <= 8.05


def test_a_gap_in_the_track_adds_no_distance() -> None:
    t = np.concatenate([np.arange(0, 10, 0.2), np.arange(20, 30, 0.2)])  # unseen from 10 to 20 s
    x = np.where(t < 15, 10.0, 60.0)  # reappears 50 m away: not a 50 m run
    stats = player_stats(1, Series(t, np.stack([x, np.full_like(x, 34.0)], axis=1)), step=0.2)
    assert stats.distance_m < 1.0


def test_team_shape_and_own_goal() -> None:
    back_four = np.array([[20.0, 10], [18.0, 25], [18.0, 43], [20.0, 58]])
    shape = team_shape(np.vstack([back_four, [[40.0, 34]]]), goal_x=0.0)
    assert shape["width"] == 48.0 and shape["depth"] == 22.0 and shape["line_height"] == 18.0
    keeper = Series(np.arange(3.0), np.array([[100.0, 34]] * 3), role="keeper", team=1)
    player = Series(np.arange(3.0), np.array([[30.0, 34]] * 3), role="player", team=1)
    assert own_goal({1: keeper, 2: player}, team=1) == 105.0


def test_ball_block_shares_possession_by_time_held() -> None:
    from ml.vision.stats import ball_block

    ball = [{"frame": f, "x_px": 0, "y_px": 0, "x_m": 50.0, "y_m": 30.0, "score": 0.9} for f in range(0, 250, 5)]
    found = {
        "frames": 60, "ball_seen": len(ball), "ball": ball,
        # team 0 holds it 0 to 4 s, team 1 from 5 to 6 s, an unassigned track is left out
        "touches": [{"track": 1, "team": 0, "first_frame": 0, "last_frame": 95},
                    {"track": 2, "team": 1, "first_frame": 125, "last_frame": 145},
                    {"track": 9, "team": -1, "first_frame": 150, "last_frame": 200}],
        "passes": [{"from_track": 1, "to_track": 2, "team": 0, "frame": 95, "received_frame": 125,
                    "complete": False, "from_xy": (50.0, 30.0), "to_xy": (60.0, 30.0)}],
    }
    block = ball_block(found, "fab_r7.onnx")
    shares = {p["team"]: p["share"] for p in block["possession"]}
    assert shares[0] == pytest.approx(4.0 / 5.0, abs=0.01)  # 3.8 + 0.2 s against 0.8 + 0.2 s
    assert sum(shares.values()) == pytest.approx(1.0, abs=0.002)
    assert block["path"][1] == [0.2, 50.0, 30.0]
    assert block["passes"] == [{"t": 3.8, "team": 0, "complete": False, "from_xy": [50.0, 30.0], "to_xy": [60.0, 30.0]}]
    assert block["seen_frames"] == 50 and block["searched_frames"] == 60
    assert block["sure_passes_only"] is False  # older ball.py output has no flag
