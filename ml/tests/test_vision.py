"""Tests for ml/vision (detection maths and the tracker) on invented boxes; no model, no video."""

from __future__ import annotations

import numpy as np
import pytest

from ml.vision.detect import nms, tiles
from ml.vision.tracker import Tracker
from ml.vision.track import shirt_colour, two_teams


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


def test_two_teams_by_hue_not_brightness() -> None:
    # Lab: 1 and 2 are red, one in sun and one in shade; 3 is a grey shirt in the sun.
    colours = {1: np.array([140.0, 165, 145]), 2: np.array([60.0, 160, 140]), 3: np.array([140.0, 126, 128])}
    teams = two_teams(colours)
    assert teams[1] == teams[2] != teams[3]


def test_two_teams_is_not_taken_over_by_a_goalkeeper() -> None:
    # Lab, from SoccerTrack clip 118578: white shirts, blue shirts and one red goalkeeper.
    white = {i: np.array([240.0, 123 + i % 3, 122 + i % 2]) for i in range(1, 11)}
    blue = {i: np.array([110.0, 135 + i % 4, 80 + 3 * (i % 5)]) for i in range(11, 21)}
    keeper = {21: np.array([134.0, 181, 138])}
    teams = two_teams({**white, **blue, **keeper})
    assert len({teams[i] for i in white}) == 1 and len({teams[i] for i in blue}) == 1
    assert teams[1] != teams[11]


def test_two_teams_sets_aside_a_keeper_whose_shirt_is_far_from_both() -> None:
    # Lab, from SoccerTrack clip 132877: blue and white differ mostly in brightness, only a
    # little in hue, so a yellow goalkeeper is the most different shirt by hue.
    blue = {i: np.array([90.0, 135 + i % 3, 95 + i % 4]) for i in range(1, 11)}
    white = {i: np.array([180.0, 133 + i % 2, 109 + i % 2]) for i in range(11, 21)}
    teams = two_teams({**blue, **white, 21: np.array([149.0, 122, 174])})
    assert len({teams[i] for i in blue}) == 1 and len({teams[i] for i in white}) == 1
    assert teams[1] != teams[11]


def test_shirt_colour_ignores_grass() -> None:
    cv2 = pytest.importorskip("cv2")  # optional: ml/vision/requirements.txt, not installed in CI

    frame = np.zeros((40, 20, 3), np.uint8)
    frame[:] = (40, 160, 40)  # grass (BGR)
    frame[8:20, 8:12] = (30, 30, 200)  # a thin red shirt
    lab = shirt_colour(frame, np.array([0, 0, 20, 40.0]))
    red = cv2.cvtColor(np.uint8([[[30, 30, 200]]]), cv2.COLOR_BGR2LAB)[0, 0]
    assert np.allclose(lab, red, atol=2)


def test_evaluate_counts_misses_false_boxes_and_switches() -> None:
    from ml.vision.evaluate import evaluate

    a, b = np.array([0, 0, 10, 20.0]), np.array([100, 0, 110, 20.0])
    truth = {f: [(1, a), (2, b)] for f in range(4)}
    ours = {
        0: [(7, a), (8, b)],
        1: [(7, a), (8, b), (9, np.array([300, 0, 310, 20.0]))],  # one false box
        2: [(7, a)],  # player 2 missed
        3: [(7, a), (5, b)],  # player 2 now on another track: one switch
    }
    r = evaluate(truth, ours, range(4))
    assert r["true_boxes"] == 8 and r["our_boxes"] == 8
    assert r["recall"] == 7 / 8 and r["precision"] == 7 / 8
    assert r["id_switches"] == 1
    assert r["mota"] == 1 - (1 + 1 + 1) / 8
    assert r["idf1"] == 2 * (4 + 2) / 16  # player 1 on track 7 four times, player 2 on 8 twice


def test_shirt_colour_keeps_the_track_on_the_same_shirt() -> None:
    red, white = np.array([50.0, 170, 150]), np.array([230.0, 128, 128])

    def box(x: float) -> np.ndarray:
        return np.array([x - 5, 0, x + 5, 20.0])

    for weight, follows_red in ((0.0, False), (0.5, True)):
        tracker = Tracker(colour_weight=weight)
        (first, _, _), = tracker.update(np.array([box(10)]), np.array([0.9]), np.array([red]))
        # Next frame: a white shirt slightly nearer the red player's last spot than the red one.
        out = tracker.update(np.array([box(11), box(14)]), np.array([0.9, 0.9]), np.array([white, red]))
        same = {round(float(b[0]) + 5): t for t, b, _ in out}
        assert (same[14] == first) == follows_red


def test_roles_find_keepers_and_officials() -> None:
    from ml.vision.track import roles

    # Lab shirts: red team on the left half, white team on the right half.
    rng = np.random.default_rng(0)
    colours, mean_x = {}, {}
    for t in range(1, 11):
        colours[t] = np.array([65.0, 160, 138]) + rng.normal(0, 2, 3)
        mean_x[t] = 0.35 + 0.02 * t
    for t in range(11, 21):
        colours[t] = np.array([235.0, 124, 122]) + rng.normal(0, 2, 3)
        mean_x[t] = 0.45 + 0.02 * t
    colours[21], mean_x[21] = np.array([140.0, 115, 160]), 0.05  # keeper by the left goal
    colours[22], mean_x[22] = np.array([150.0, 180, 150]), 0.95  # keeper by the right goal
    colours[23], mean_x[23] = np.array([40.0, 126, 124]), 0.50  # referee in black, midfield
    teams = {t: (0 if t <= 10 else 1) for t in range(1, 21)} | {21: 0, 22: 1, 23: 1}
    out = roles(colours, {t: 300.0 for t in colours}, mean_x, teams)
    assert out[21] == ("keeper", 0) and out[22] == ("keeper", 1)
    assert out[23] == ("official", -1)
    assert all(out[t][0] == "player" for t in range(1, 21))
