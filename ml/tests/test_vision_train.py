"""The ball model's training kit (ml/vision/train). No video and no download; the parts that need
PyTorch or OpenCV skip without them."""

from __future__ import annotations

import numpy as np
import pytest

from ml.vision.train import patches


def test_frames_kept_for_grading_are_refused():
    row = {"clip": "118578", "frame": "1749"}
    with pytest.raises(SystemExit, match="118578"):
        patches.refuse_held_out([row])
    patches.refuse_held_out([{**row, "frame": "1750"}, {"clip": "118577", "frame": "10"}])
    assert patches.held_out("132877_2nd_full", 0) and patches.held_out("117092", 99999)


def test_pieces_hold_their_ball_and_val_is_the_latest_part():
    marks = [{"clip": "a", "frame": str(f), "status": "ball", "x": str(5 + 30 * f), "y": "3"} for f in range(20)]
    marks.append({"clip": "a", "frame": "99", "status": "not_visible", "x": "", "y": ""})
    rows = patches.rows_from_marks(marks, {"a": (640, 360)})
    assert len(rows) == 60
    for r in rows:
        assert 0 <= r["x0"] <= 640 - patches.SIZE and 0 <= r["y0"] <= 360 - patches.SIZE
        assert 0 <= r["ball_x"] - r["x0"] < patches.SIZE and 0 <= r["ball_y"] - r["y0"] < patches.SIZE
    last_train = max(r["frame"] for r in rows if r["split"] == "train")
    assert last_train < min(r["frame"] for r in rows if r["split"] == "val")


def test_a_marked_picture_is_judged_like_the_published_numbers():
    from ml.vision.train.grade import judge

    mark = {"x0": "100", "y0": "100", "status": "ball", "x": "300", "y": "200"}
    centres = np.array([[306, 200], [312, 200], [330, 200], [50, 50], [400, 300]], np.float32)
    boxes = np.concatenate([centres - 4, centres + 4], 1)
    # Found at 6 px; 12 px away is neither; 30 px away is a false alarm; outside and weak do not count.
    assert judge(boxes, np.array([0.3, 0.9, 0.9, 0.9, 0.2]), mark) == (True, 1)
    assert judge(boxes[1:], np.array([0.9, 0.9, 0.9, 0.2]), mark) == (False, 1)
    assert judge(boxes, np.array([0.3, 0.9, 0.9, 0.9, 0.2]), {**mark, "status": "not_visible", "x": ""}) == (None, 3)


def test_the_labelled_cells_follow_the_ball_when_the_picture_is_flipped_and_moved():
    pytest.importorskip("torch")
    from ml.vision.ballnet import CELL, MEAN, STD
    from ml.vision.train.fit import sample

    picture = np.zeros((320, 320, 3), np.uint8)
    picture[198:203, 118:123] = 255
    rng = np.random.default_rng(1)
    for _ in range(20):
        x, cells = sample(picture, np.array([120.0, 200.0]), rng)
        light = (x.transpose(1, 2, 0) * STD + MEAN).sum(-1)
        y0, x0 = np.unravel_index(light.argmax(), light.shape)
        assert cells[y0 // CELL, x0 // CELL] == 1 and cells.sum() <= 9
    assert sample(picture, np.array([-1.0, -1.0]), rng)[1].sum() == 0


def test_every_step_runs_on_a_drawn_match(tmp_path):
    for name in ("torch", "cv2", "onnx", "onnxruntime"):
        pytest.importorskip(name)
    from ml.vision.train.practice import practice

    result = practice(tmp_path, epochs=2)
    assert result["loss_last"] < result["loss_first"]
