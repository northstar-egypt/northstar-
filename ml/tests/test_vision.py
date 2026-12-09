"""Tests for ml/vision (detection maths and the tracker) on invented boxes; no model, no video."""

from __future__ import annotations

import numpy as np

from ml.vision.detect import nms, tiles
from ml.vision.tracker import Tracker
from ml.vision.track import two_teams


def test_tiles_cover_the_frame_with_overlap() -> None:
    corners = tiles(1500, 700)
    assert (0, 0) in corners and max(x for x, _ in corners) + 640 == 1500
    assert max(y for _, y in corners) + 640 == 700
    assert tiles(600, 400) == [(0, 0)]


def test_nms_keeps_the_best_of_overlapping_boxes() -> None:
    boxes = np.array([[0, 0, 10, 20], [1, 1, 11, 21], [50, 50, 60, 70]], dtype=float)
    assert sorted(nms(boxes, np.array([0.9, 0.8, 0.7])).tolist()) == [0, 2]


def _box(x: float, y: float) -> list[float]:
    return [x - 5, y - 10, x + 5, y + 10]


def test_two_players_crossing_keep_their_ids() -> None:
    tracker = Tracker()
    ids = []
    for t in range(10):
        a, b = _box(10 + 4 * t, 50), _box(50 - 4 * t, 56)
        out = tracker.update(np.array([a, b]), np.array([0.9, 0.9]))
        ids.append({round(float(box[0])): tid for tid, box, _ in out})
    first = ids[0]
    assert first[5] != first[45]
    assert ids[-1][41] == first[5] and ids[-1][9] == first[45]


def test_a_player_missed_for_a_few_frames_keeps_the_same_id() -> None:
    tracker = Tracker(patience=3)
    (tid, _, _), = tracker.update(np.array([_box(10, 10)]), np.array([0.9]))
    tracker.update(np.zeros((0, 4)), np.zeros(0))
    tracker.update(np.zeros((0, 4)), np.zeros(0))
    (again, _, _), = tracker.update(np.array([_box(12, 10)]), np.array([0.9]))
    assert again == tid


def test_a_weak_box_continues_a_track_but_never_starts_one() -> None:
    tracker = Tracker()
    assert tracker.update(np.array([_box(10, 10)]), np.array([0.3])) == []
    (tid, _, _), = tracker.update(np.array([_box(10, 10)]), np.array([0.9]))
    (same, _, _), = tracker.update(np.array([_box(11, 10)]), np.array([0.3]))
    assert same == tid


def test_two_teams_by_colour() -> None:
    colours = {1: np.array([20.0, 0, 0]), 2: np.array([25.0, 0, 0]), 3: np.array([200.0, 0, 0])}
    teams = two_teams(colours)
    assert teams[1] == teams[2] != teams[3]
