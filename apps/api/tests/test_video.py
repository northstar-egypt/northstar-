"""Match video analysis endpoints (app/routers/video.py).

One invented report of our own, so the tests mean the same on CI's empty database and on a
local one with SoccerTrack clips loaded.
"""

from __future__ import annotations

import uuid

import pytest


def _report(graded: bool = True) -> dict:
    grid = [[0] * 21 for _ in range(14)]
    point = {"t": 0.0, "width": 45.0, "depth": 33.0, "compactness": 16.0, "line_height": 25.0,
             "centre_x": 40.0, "centre_y": 34.0}
    report = {
        "pitch": {"length": 105.0, "width": 68.0, "cell": 5.0},
        "step_seconds": 0.2,
        "players": [{"track": 7, "team": 0, "role": "keeper",
                     "metrics": {"minutes": 1.0, "distance_m": 60.0, "metres_per_minute": 60.0,
                                 "top_speed_ms": 3.0, "sprints": 0},
                     "mean_xy": [5.0, 34.0], "heatmap": grid}],
        "teams": [{"team": 0, "own_goal_x": 0.0,
                   "metrics": {"width": 45.0, "depth": 33.0, "compactness": 16.0, "line_height": 25.0},
                   "timeline": [point, {**point, "t": 1.0}], "heatmap": grid}],
    }
    if graded:
        report["accuracy"] = {"graded_against": "hand-drawn boxes", "recall": 0.95, "precision": 0.99,
                              "mota": 0.9, "idf1": 0.85, "distance_error_median": 0.02,
                              "top_speed_error_median_ms": 0.1, "line_height_error_median_m": 0.05}
    return report


@pytest.fixture
def clip(db, world):
    from app.models.video_analysis import VideoAnalysis

    v = VideoAnalysis(sport="football", title="Video test clip", start_seconds=0.0, duration_seconds=60.0,
                      player_schema_ref="football.video_player.v1", team_schema_ref="football.video_team.v1",
                      report=_report(), source="test", external_id=str(uuid.uuid4()))
    db.add(v)
    db.flush()
    return v


@pytest.mark.parametrize("who", ["player_self", "admin"])
def test_players_and_admins_cannot_read_it(client, auth, clip, who):
    assert client.get("/video", headers=auth(who)).status_code == 403
    assert client.get(f"/video/{clip.id}", headers=auth(who)).status_code == 403


def test_signed_out_is_refused(client, clip):
    assert client.get("/video").status_code == 401


@pytest.mark.parametrize("who", ["coach_a", "scout", "federation"])
def test_the_list_shows_the_clip_with_its_team_shape(client, auth, clip, who):
    body = client.get("/video", headers=auth(who)).json()
    item = next(v for v in body if v["id"] == str(clip.id))
    assert item["graded"] is True and item["players"] == 1
    assert item["teams"][0]["metrics"]["line_height"] == 25.0


def test_the_detail_names_every_number_from_the_sport_module(client, auth, clip):
    body = client.get(f"/video/{clip.id}", headers=auth("scout")).json()
    titles = {f["key"]: (f["title"], f["unit"]) for f in body["playerFields"]}
    assert titles["top_speed_ms"] == ("Top speed", "m/s")
    assert {f["key"] for f in body["teamFields"]} == {"width", "depth", "compactness", "line_height"}
    assert body["players"][0]["role"] == "keeper" and body["players"][0]["meanXy"] == [5.0, 34.0]
    assert body["teams"][0]["timeline"][1]["lineHeight"] == 25.0
    assert body["accuracy"]["idf1"] == 0.85


def test_an_ungraded_clip_says_so_and_an_unknown_id_is_404(client, auth, clip, db):
    clip.report = _report(graded=False)
    db.flush()
    assert client.get(f"/video/{clip.id}", headers=auth("scout")).json()["accuracy"] is None
    assert client.get(f"/video/{uuid.uuid4()}", headers=auth("scout")).status_code == 404


def test_the_ball_block_comes_through_with_its_grade(client, auth, clip, db):
    clip.report = {**_report(), "ball": {
        "model": "fab_r7.onnx", "sure_passes_only": True, "searched_frames": 300, "seen_frames": 200,
        "path": [[0.0, 50.0, 30.0], [0.2, 51.0, 30.5]],
        "possession": [{"team": 0, "share": 1.0}],
        "passes": [{"t": 3.0, "team": 0, "complete": True, "from_xy": [50.0, 30.0], "to_xy": [60.0, 31.0]}],
        "accuracy": {"graded_against": "annotated events", "events": 40, "ball_seen_at_events": 0.69,
                     "ball_error_median_m": 2.79, "possession_team_right": 0.7, "true_passes": 13,
                     "our_passes": 11, "matched": 7, "precision": 0.636, "recall": 0.538},
    }}
    db.flush()
    ball = client.get(f"/video/{clip.id}", headers=auth("scout")).json()["ball"]
    assert ball["path"][1] == [0.2, 51.0, 30.5]
    assert ball["passes"][0]["fromXy"] == [50.0, 30.0] and ball["passes"][0]["complete"] is True
    assert ball["accuracy"]["matched"] == 7 and ball["accuracy"]["truePasses"] == 13
    assert ball["surePassesOnly"] is True


def test_a_clip_without_a_ball_block_has_none(client, auth, clip):
    assert client.get(f"/video/{clip.id}", headers=auth("scout")).json()["ball"] is None
