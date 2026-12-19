"""ml/vision/ball.py on made-up candidates: no video, no model."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("cv2")
pytest.importorskip("scipy")

from ml.vision.ball import (  # noqa: E402
    BallPoint, Pass, Touch, ball_path, drop_on_bodies, drop_spares, passes, possession, sure_passes, team_spells,
    touches,
)
from ml.vision.pitch import PitchMap  # noqa: E402

# 10 pixels to the metre, pitch drawn flat from (0, 0): an easy map to reason about.
CORNERS_PX = np.array([[0, 0], [1050, 0], [0, 680], [1050, 680], [525, 340], [525, 0], [0, 340], [1050, 340]], float)
MAP = PitchMap(CORNERS_PX, CORNERS_PX / 10.0)


def _frames(n: int, ball=None, spare=(30.0, 30.0), extra=None) -> dict:
    out = {}
    for f in range(n):
        c, s = [list(spare)], [0.8]
        if ball is not None:
            c.append(list(ball(f)))
            s.append(0.6)
        if extra and f in extra:
            c.append(list(extra[f]))
            s.append(0.9)
        out[f] = (np.array(c, float), np.array(s, float))
    return out


def test_a_ball_that_never_moves_is_a_spare():
    kept = drop_spares(_frames(20, ball=lambda f: (100 + 20 * f, 300)))
    assert all(len(c) == 1 and c[0][0] != 30.0 for c, _ in kept.values())


def test_a_candidate_on_a_shirt_or_head_is_dropped_but_one_at_the_feet_is_kept():
    cache = {"b0": np.array([[100, 100, 120, 160]], float)}  # one person, 60 px tall
    cands = {0: (np.array([[110, 110], [110, 150], [300, 300]], float), np.array([0.9, 0.8, 0.7]))}
    kept, scores = drop_on_bodies(cands, cache)[0]
    assert kept.tolist() == [[110, 150], [300, 300]] and scores.tolist() == [0.8, 0.7]


def test_the_path_follows_the_moving_ball_and_ignores_an_impossible_jump():
    # The ball rolls 0.4 m a frame at 25 frames a second (10 m/s). On one frame a brighter blob
    # appears 60 m away, which no ball could reach in 0.04 s.
    path = ball_path(drop_spares(_frames(30, ball=lambda f: (100 + 4 * f, 300), extra={15: (900, 600)})),
                     MAP, fps=25.0)
    xs = [round(p.x_m, 1) for p in path]
    assert len(path) >= 28 and max(xs) < 25, xs


def _row(frame, track, team, x):
    return {"frame": frame, "track": track, "team": team, "role": "player",
            "x1": x - 10, "y1": 250, "x2": x + 10, "y2": 300}


def test_possession_passes_and_turnovers():
    fps = 25.0
    ball = [BallPoint(f, x, 300, x / 10, 30, 0.6) for f, x in [(0, 100), (5, 100), (20, 300), (25, 300), (40, 500)]]
    players = {f: [_row(f, 1, 0, 100), _row(f, 2, 0, 300), _row(f, 3, 1, 500)] for f in (0, 5, 20, 25, 40)}
    stretches = touches(possession(ball, players), fps)
    assert [(t.track, t.first_frame, t.last_frame) for t in stretches] == [(1, 0, 5), (2, 20, 25), (3, 40, 40)]
    found = passes(stretches, ball, fps)
    assert [(p.from_track, p.to_track, p.complete) for p in found] == [(1, 2, True), (2, 3, False)]
    assert found[0].frame == 5 and found[0].received_frame == 20


def test_a_long_silence_is_not_a_pass():
    stretches = [Touch(1, 0, 0, 10), Touch(2, 0, 200, 210)]  # 7.6 s apart at 25 fps
    assert passes(stretches, [], 25.0) == []


def test_ballnet_peaks_are_local_maxima_in_region_pixels():
    from ml.vision.ballnet import peaks

    prob = np.zeros((10, 20), np.float32)
    prob[2, 3] = 0.9       # a clear ball
    prob[2, 4] = 0.5       # its shoulder, not a peak
    prob[7, 15] = 0.2      # a weaker separate peak
    prob[5, 10] = 0.01     # below the floor
    centres, scores = peaks(prob, low=0.05)
    assert scores.tolist() == pytest.approx([0.9, 0.2])
    # cell (row 2, col 3) covers pixels 12..15 x 8..11: centre (13.5, 9.5)
    assert centres[0].tolist() == pytest.approx([13.5, 9.5])
    assert centres[1].tolist() == pytest.approx([61.5, 29.5])


def test_team_spells_ignore_a_defender_nearest_for_an_instant():
    frames = list(range(0, 55, 5))
    ball = [BallPoint(f, 100, 300, 10, 30, 0.6) for f in frames]
    # track 1 (team 0) has the ball throughout, except at frame 25 where defender 3 (team 1) is nearest
    players = {f: [_row(f, 1, 0, 100 if f != 25 else 130), _row(f, 3, 1, 115 if f == 25 else 400)] for f in frames}
    assert {o[1] for o in possession(ball, players)} == {1, 3}
    spells = team_spells(ball, players)
    assert {o[1] for o in spells} == {1} and len(spells) == len(frames) - 1
    assert passes(touches(spells, 25.0), ball, 25.0) == []


def test_sure_passes_keep_only_clear_passes():
    fps = 25.0
    owned = [(f, 1, 0) for f in (0, 5)] + [(f, 2, 0) for f in (30, 35)] + [(f, 4, 0) for f in (40, 45)] + [(60, 5, 0)]
    stretches = touches(owned, fps)  # 1: 0-5, 2: 30-35, 4: 40-45, 5: 60
    found = [Pass(1, 2, 0, 5, 30, True, (10.0, 30.0), (20.0, 30.0)),   # 1.0 s, 10 m: kept
             Pass(2, 4, 0, 35, 40, True, (20.0, 30.0), (30.0, 30.0)),  # 0.2 s: two players trading the label
             Pass(4, 5, 0, 45, 60, True, (30.0, 30.0), (40.0, 30.0))]  # receiver seen once
    kept = sure_passes(found, stretches, owned, fps=fps)
    assert [(p.from_track, p.to_track) for p in kept] == [(1, 2)]
    short = [Pass(1, 2, 0, 5, 30, True, (10.0, 30.0), (12.0, 30.0))]  # the ball moved 2 m
    assert sure_passes(short, stretches, owned, fps=fps) == []
    turnover = [Pass(1, 2, 0, 5, 30, False, (10.0, 30.0), (20.0, 30.0))]
    assert sure_passes(turnover, stretches, owned, fps=fps) == []
