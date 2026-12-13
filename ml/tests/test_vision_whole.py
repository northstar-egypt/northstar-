"""Tests for whole-clip grading (ml/vision/evaluate_whole.py) on invented boxes."""

from __future__ import annotations

import csv

import numpy as np
import pytest

from ml import figure_tracker
from ml.vision import evaluate as E
from ml.vision import evaluate_whole as W

A = np.array([0.0, 0, 10, 20])
B = np.array([100.0, 0, 110, 20])


def test_minute_one_keeps_the_frame_at_sixty_seconds() -> None:
    assert [E.minute_of(f) for f in (0, 1500, 1505, 3000, 3005)] == [0, 0, 1, 1, 2]


def test_a_switch_at_a_minute_boundary_is_counted_once_in_the_later_minute() -> None:
    truth = {1500: [(1, A)], 1505: [(1, A)]}
    ours = {1500: [(7, A)], 1505: [(8, A)]}
    records = E.match(truth, ours, [1500, 1505])
    minutes = E.per_minute(records)
    assert [m["id_switches"] for m in minutes] == [0, 1]
    assert sum(m["id_switches"] for m in minutes) == E.score(records)["id_switches"]
    assert [m["idf1"] for m in minutes] == [1.0, 1.0]  # each minute is paired on its own
    assert E.score(records)["idf1"] == 0.5


def test_errors_lists_each_kind() -> None:
    truth = {0: [(1, A)], 5: [(1, A), (2, B)]}
    ours = {0: [(7, A)], 5: [(8, A), (9, B + 500)]}
    found = E.errors(E.match(truth, ours, [0, 5]))
    assert sorted(e["kind"] for e in found) == ["false", "missed", "switch"]
    assert next(e for e in found if e["kind"] == "switch")["previous_track"] == 7


def _files(tmp_path):
    truth = tmp_path / "truth.txt"
    truth.write_text("".join(f"{f},1,0,0,10,20\n{f},2,100,0,10,20\n" for f in range(0, 3005, 5)))
    tracks = tmp_path / "tracks.csv"
    with tracks.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["frame", "track", "role", "x1", "y1", "x2", "y2"])
        for f in range(0, 3005, 5):
            writer.writerow([f, 1, "player", 0, 0, 10, 20])
            writer.writerow([f, 2, "official", 100, 0, 110, 20])
    return [("c1", str(truth), str(tracks))]


def test_score_and_sample(tmp_path) -> None:
    clips = _files(tmp_path)
    data = W.score_clips(clips)["clips"]["c1"]
    assert [m["frames"] for m in data["minutes"]] == [301, 300]
    assert data["whole"]["recall"] == 0.5 and data["whole"]["missed"] == 601
    rows = W.sample_errors(clips, size=10, seed=3)
    assert rows == W.sample_errors(clips, size=10, seed=3) and len(rows) == 10
    assert all(r["marked_official"] == "yes" and r["cause"] == "" for r in rows)


def test_count_refuses_a_half_labelled_sheet() -> None:
    rows = [{"n": 1, "kind": "missed", "cause": "bunched", "seed": 0},
            {"n": 2, "kind": "false", "cause": "", "seed": 0}]
    with pytest.raises(ValueError, match="2"):
        W.count_causes(rows)
    rows[1]["cause"] = "other"
    assert W.count_causes(rows)["counts"]["other"]["false"] == 1


def test_sheet_is_refused_inside_the_repository() -> None:
    with pytest.raises(SystemExit):
        W._outside_repo(W.REPO / "ml" / "vision" / "labels")


def test_figures_draw_from_the_results(tmp_path) -> None:
    results = W.score_clips(_files(tmp_path))
    assert "clip c1" in figure_tracker.per_minute(results)
    causes = W.count_causes([{"n": 1, "kind": "missed", "cause": "bunched", "seed": 0}])
    assert "bunched" in figure_tracker.causes({**causes, "errors_total": 601})
