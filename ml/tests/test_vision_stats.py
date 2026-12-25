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


def _camera(points: np.ndarray, bend: float = 0.0) -> np.ndarray:
    """An invented camera beside the pitch, 1920 pixels wide, with a lens that may bend lines."""
    h = np.array([[9.0, -6.0, 700.0], [0.2, 3.5, 250.0], [0.0004, -0.0065, 1.0]])
    seen = np.c_[points, np.ones(len(points))] @ h.T
    seen = seen[:, :2] / seen[:, 2:]
    off = (seen - seen.mean(axis=0)) / 1000
    return seen + bend * off * (off ** 2).sum(axis=1, keepdims=True) * 1000


MARKED = np.array([(0, 0), (52.5, 0), (105, 0), (105, 68), (52.5, 68), (0, 68), (52.5, 34), (52.5, 24.85),
                   (52.5, 43.15), (16.5, 13.84), (16.5, 54.16), (88.5, 13.84), (88.5, 54.16)], float)


@pytest.mark.parametrize("bend", [0.0, -0.05])
def test_a_camera_map_beats_the_spline_on_a_few_shaky_marks(bend: float) -> None:
    pytest.importorskip("cv2")
    pytest.importorskip("scipy")
    from ml.vision.pitch import CameraMap, PitchMap

    grid = np.array([(x, y) for x in range(5, 105, 10) for y in range(4, 68, 10)], float)
    rng = np.random.default_rng(3)
    wins, errors = 0, []
    for _ in range(10):
        clicks = _camera(MARKED, bend) + rng.normal(0, 3, MARKED.shape)
        new, old = (np.median(np.linalg.norm(m(clicks, MARKED).to_metres(_camera(grid, bend)) - grid, axis=1))
                    for m in (CameraMap, PitchMap))
        wins += new < old
        errors.append(new)
    assert wins >= 9 and np.median(errors) < 1.0


def test_a_camera_map_says_when_the_marks_are_not_a_flat_pitch() -> None:
    pytest.importorskip("cv2")
    pytest.importorskip("scipy")
    from ml.vision.pitch import CameraMap

    good = _camera(MARKED)
    assert CameraMap(good, MARKED).error_m < 0.05
    muddled = good.copy()
    muddled[[7, 9, 11]] = muddled[[9, 11, 7]]  # three marks on the wrong points
    assert CameraMap(muddled, MARKED).error_m > 4
    with pytest.raises(ValueError):
        CameraMap(good[:6], MARKED[:6])


def test_a_smaller_pitch_keeps_its_own_goal_lines_and_grid() -> None:
    from ml.vision.stats import report

    t = np.arange(0, 40, 0.2)
    tracks = {i: Series(t, np.stack([np.full_like(t, x), 10.0 * i + 0 * t], axis=1), "player", team)
              for i, (x, team) in enumerate([(60, 0), (70, 0), (20, 1), (30, 1)], start=1)}
    out = report(tracks, 0.2, size=(80.0, 50.0))
    assert out["pitch"]["length"] == 80.0
    assert {team["team"]: team["own_goal_x"] for team in out["teams"]} == {0: 80.0, 1: 0.0}
    assert (len(out["players"][0]["heatmap"]), len(out["players"][0]["heatmap"][0])) == (10, 16)


def _panorama(points: np.ndarray) -> np.ndarray:
    """An invented stitched camera 8 m up, 16 m behind the near touchline, 1,500 pixels a radian."""
    from ml.vision.pitch import _panorama_pixels

    return _panorama_pixels(np.array([51.0, -84.0, 8.0, 0.3, 0.02, 0.01, 1500.0, 2000.0, 500.0]), points, False)


ALL_MARKS = np.array([(x, y) for x in np.linspace(0, 105, 11) for y in (0, 13.84, 34, 54.16, 68)], float)


def test_a_panorama_map_is_right_between_the_marks() -> None:
    pytest.importorskip("cv2")
    pytest.importorskip("scipy")
    from ml.vision.pitch import PanoramaMap, PitchMap

    clicks = _panorama(ALL_MARKS) + np.random.default_rng(3).normal(0, 2, ALL_MARKS.shape)
    between = np.array([(x, y) for x in range(5, 105, 9) for y in range(5, 66, 6)], float)
    new, old = (np.linalg.norm(m(clicks, ALL_MARKS).to_metres(_panorama(between)) - between, axis=1)
                for m in (PanoramaMap, PitchMap))
    assert np.median(new) < 0.3 and new.max() < 2  # the far corners
    assert np.median(new) < np.median(old) / 2


def test_a_panorama_map_keeps_the_sky_off_the_pitch_and_refuses_few_marks() -> None:
    pytest.importorskip("cv2")
    pytest.importorskip("scipy")
    from ml.vision.pitch import PanoramaMap

    pitch = PanoramaMap(_panorama(ALL_MARKS), ALL_MARKS)
    sky = pitch.to_metres(np.array([[2000.0, 0.0], [500.0, 100.0]]))
    assert np.isfinite(sky).all()
    assert (np.abs(sky - [52.5, 34.0]).max(axis=1) > 100).all()
    assert pitch.to_metres(np.zeros((0, 2))).shape == (0, 2)
    with pytest.raises(ValueError):
        PanoramaMap(_panorama(ALL_MARKS)[:12], ALL_MARKS[:12])


def test_the_picture_grid_finds_the_pixel_of_each_piece_of_grass() -> None:
    from ml.vision.pitch import PanoramaMap, picture_grid

    x, y = np.meshgrid(np.linspace(0, 105, 9), np.linspace(0, 68, 6))
    marks = np.stack([x.ravel(), y.ravel()], axis=1)
    pitch = PanoramaMap(_panorama(marks), marks)
    grid = picture_grid(pitch, (4096, 1080), (105.0, 68.0))
    (x0, dx, nx), (y0, dy, ny) = grid["x"], grid["y"]
    assert len(grid["pixels"]) == nx * ny and x0 == -5.0 and x0 + dx * (nx - 1) == pytest.approx(110, abs=0.01)
    inside = [(x0 + dx * (k % nx), y0 + dy * (k // nx), p) for k, p in enumerate(grid["pixels"])
              if 0 <= x0 + dx * (k % nx) <= 105 and 0 <= y0 + dy * (k // nx) <= 68]
    assert all(p is not None for *_, p in inside)
    off = pitch.to_metres(np.array([p for *_, p in inside])) - np.array([[a, b] for a, b, _ in inside])
    assert np.linalg.norm(off, axis=1).max() < 0.1
