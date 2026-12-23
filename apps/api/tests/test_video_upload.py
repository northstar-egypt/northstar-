"""A coach's match video: sent in, kept to their academy, processed, and taken back.

The "videos" are a few invented bytes with an MP4 header: the API never decodes video, and the
worker is given a stand-in for the tracker, which has its own tests (ml/tests).
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.config import get_settings
from app.models.audit_log import AuditLog
from app.models.performance_entry import PerformanceEntry
from app.models.video_analysis import VideoAnalysis
from app.models.video_upload import VideoUpload
from app.services import video_upload as uploads
from tests.test_video import _report

VIDEO = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40
DAY = date.today() - timedelta(days=4)
# A pitch seen from beside it: the far side higher and shorter than the near one.
MARKS = {"far_left": [500, 300], "halfway_far": [960, 290], "far_right": [1420, 300],
         "near_right": [1850, 900], "halfway_near": [960, 960], "near_left": [70, 900], "centre": [960, 520]}


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDEO_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("VIDEO_KEEP_FREE_MB", "0")
    get_settings.cache_clear()
    yield tmp_path / "videos"
    get_settings.cache_clear()


@pytest.fixture
def other_coach(db, world):
    """Coach A's account moved to academy B for one request: a coach of another academy."""
    from contextlib import contextmanager

    @contextmanager
    def at_b():
        coach = world["users"]["coach_a"]
        coach.organization_id = world["orgs"]["b"].id
        db.flush()
        yield
        coach.organization_id = world["orgs"]["a"].id
        db.flush()

    return at_b


def body(**changes) -> dict:
    return {"title": "Under 15, home", "playedOn": DAY.isoformat(), "sizeBytes": len(VIDEO), "pitchLength": 100,
            "pitchWidth": 60, "frameWidth": 1920, "frameHeight": 1080, "points": MARKS} | changes


def announce(client, auth, who="coach_a", **changes):
    return client.post("/video/uploads", headers=auth(who), json=body(**changes))


def send(client, auth, upload_id, content=VIDEO, who="coach_a"):
    return client.put(f"/video/uploads/{upload_id}/file", headers=auth(who), content=content)


def sent(client, auth) -> str:
    upload_id = announce(client, auth).json()["id"]
    assert send(client, auth, upload_id).status_code == 200
    return upload_id


def processed(db, upload_id: str, report: dict | None = None) -> VideoUpload:
    """What the worker does with one upload, with a stand-in for the tracker."""
    from data.pipelines.video.work import process

    upload = db.get(VideoUpload, uuid.UUID(upload_id))
    process(db, upload, uploads.path_of(upload.id), lambda video, camera: report or _report(graded=False))
    return upload


# --- sending -----------------------------------------------------------------------------------


def test_a_video_arrives_whole_and_waits(client, auth, folder, db):
    made = announce(client, auth)
    assert made.status_code == 201, made.text
    assert made.json()["status"] == "receiving"
    done = send(client, auth, made.json()["id"])
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "waiting"
    assert [p.read_bytes() for p in folder.iterdir()] == [VIDEO]
    listed = client.get("/video/uploads", headers=auth("coach_a")).json()
    assert listed["enabled"] is True and [u["title"] for u in listed["uploads"]] == ["Under 15, home"]
    assert db.query(AuditLog).filter_by(action="video.upload", entity_id=uuid.UUID(made.json()["id"])).count() == 1
    assert send(client, auth, made.json()["id"]).status_code == 409, "a second file must not replace the first"


@pytest.mark.parametrize(("content", "status"), [
    (VIDEO[:-1], 409), (VIDEO + b"x", 413), (b"MZ" + VIDEO[2:4] + b"nope" + VIDEO[8:], 409), (b"", 409)])
def test_a_broken_long_or_wrong_file_leaves_nothing_behind(client, auth, folder, content, status):
    upload_id = announce(client, auth).json()["id"]
    assert send(client, auth, upload_id, content).status_code == status
    assert list(folder.iterdir()) == []
    # The coach can send the right file for the same upload.
    assert send(client, auth, upload_id).status_code == 200


def test_a_video_over_the_limit_is_refused_before_it_is_sent(client, auth, monkeypatch):
    monkeypatch.setenv("VIDEO_MAX_MB", "1")
    get_settings.cache_clear()
    assert announce(client, auth, sizeBytes=1_000_001).status_code == 413


def test_a_full_disk_and_too_many_at_once_are_refused(client, auth, monkeypatch):
    monkeypatch.setattr(uploads.shutil, "disk_usage", lambda _: SimpleNamespace(free=len(VIDEO) - 1))
    assert "disk space" in announce(client, auth).json()["detail"]
    monkeypatch.undo()
    monkeypatch.setattr(uploads.shutil, "disk_usage", lambda _: SimpleNamespace(free=10**15))
    monkeypatch.setattr(uploads, "folder", lambda: uploads.Path(__file__).parent)
    for _ in range(uploads.MAX_OPEN):
        assert announce(client, auth).status_code == 201
    assert "on their way" in announce(client, auth).json()["detail"]


def test_uploading_can_be_off(client, auth, monkeypatch):
    monkeypatch.delenv("VIDEO_DIR")
    get_settings.cache_clear()
    if get_settings().video_dir:
        pytest.skip("this machine's .env sets VIDEO_DIR")
    assert client.get("/video/uploads", headers=auth("coach_a")).json()["enabled"] is False
    assert announce(client, auth).status_code == 503


# --- the marks ---------------------------------------------------------------------------------


def swapped(a: str, b: str) -> dict:
    return MARKS | {a: MARKS[b], b: MARKS[a]}


@pytest.mark.parametrize(("points", "says"), [
    ({k: v for k, v in MARKS.items() if k != "near_left"}, "Near left corner"),
    (MARKS | {"far_left": [2000, 300]}, "outside the picture"),
    (MARKS | {"centre": MARKS["halfway_far"]}, "same spot"),
    (swapped("far_left", "far_right"), "mixed up"),
    (swapped("far_left", "near_left"), "mixed up"),
    ({"far_left": MARKS["far_right"], "far_right": MARKS["far_left"], "near_left": MARKS["near_right"],
      "near_right": MARKS["near_left"], "halfway_far": MARKS["halfway_far"],
      "halfway_near": MARKS["halfway_near"], "centre": MARKS["centre"]}, "mixed up"),
    (MARKS | {"corner_flag": [5, 5]}, "Unknown pitch point"),
])
def test_marks_that_are_not_a_pitch_are_refused_with_the_reason(client, auth, points, says):
    answer = announce(client, auth, points=points)
    assert answer.status_code == 409 and says in answer.json()["detail"]


def test_marks_become_metres_on_the_coachs_own_pitch_size():
    from data.pipelines.video.work import keypoints, region

    camera = {"length": 100.0, "width": 60.0, "frame": [1920, 1080], "points": MARKS | {"right_spot": [1500, 500]}}
    found = keypoints(camera)
    assert found["(100.0,60.0)"] == [1850, 900] and found["(89.0,30.0)"] == [1500, 500]
    x1, y1, x2, y2 = region(camera)
    assert 0 <= x1 < 70 and y1 < 290 and 1850 < x2 <= 1920 and 960 < y2 <= 1080


# --- whose it is -------------------------------------------------------------------------------


def test_another_academy_sees_nothing_of_it(client, auth, db, other_coach):
    upload_id = sent(client, auth)
    clip = str(processed(db, upload_id).video_analysis_id)
    assert client.get(f"/video/{clip}", headers=auth("coach_a")).status_code == 200
    with other_coach():
        assert client.get("/video/uploads", headers=auth("coach_a")).json()["uploads"] == []
        assert clip not in client.get("/video", headers=auth("coach_a")).text
        assert client.get(f"/video/{clip}", headers=auth("coach_a")).status_code == 404
        assert send(client, auth, upload_id).status_code == 404
        assert client.delete(f"/video/uploads/{upload_id}", headers=auth("coach_a")).status_code == 404
        assert client.delete(f"/video/{clip}/tracks/7/player", headers=auth("coach_a")).status_code == 404
    assert client.get(f"/video/{clip}", headers=auth("scout")).status_code == 200


def test_another_academy_cannot_name_a_player_on_it(client, auth, db, world, other_coach):
    clip = str(processed(db, sent(client, auth)).video_analysis_id)
    with other_coach():
        answer = client.put(f"/video/{clip}/tracks/7/player", headers=auth("coach_a"),
                            json={"playerId": str(world["players"]["adult_b"].id), "playedOn": DAY.isoformat()})
    assert answer.status_code == 404 and answer.json()["detail"] == "No such video analysis."


# --- processing and taking back ----------------------------------------------------------------


def test_a_processed_clip_knows_its_day_and_its_players_file(client, auth, db, world):
    upload = processed(db, sent(client, auth))
    assert upload.status == "done"
    clip = client.get(f"/video/{upload.video_analysis_id}", headers=auth("coach_a")).json()
    assert clip["playedOn"] == DAY.isoformat() and clip["accuracy"] is None
    player = world["players"]["adult_a"]
    named = client.put(f"/video/{clip['id']}/tracks/7/player", headers=auth("coach_a"),
                       json={"playerId": str(player.id), "playedOn": DAY.isoformat()})
    assert named.status_code == 200, named.text
    [seen] = client.get(f"/players/{player.id}/video", headers=auth("scout")).json()
    assert seen["canOpen"] is True and seen["title"] == "Under 15, home"


def test_a_player_who_moved_keeps_their_part_and_not_the_whole_clip(client, auth, db, world):
    """The new academy's coach reads the player's own numbers and cannot open the old academy's clip."""
    upload = processed(db, sent(client, auth))
    player = world["players"]["adult_a"]
    client.put(f"/video/{upload.video_analysis_id}/tracks/7/player", headers=auth("coach_a"),
               json={"playerId": str(player.id), "playedOn": DAY.isoformat()})
    db.get(VideoAnalysis, upload.video_analysis_id).organization_id = world["orgs"]["b"].id
    db.flush()
    [seen] = client.get(f"/players/{player.id}/video", headers=auth("coach_a")).json()
    assert seen["canOpen"] is False and seen["player"]["track"] == 7


def test_a_video_that_cannot_be_used_says_why(client, auth, db):
    bent = _report(graded=False)
    bent["pitch"]["map_error_m"] = 8.0
    upload = processed(db, sent(client, auth), bent)
    assert upload.status == "failed" and "miss by about 8 m" in upload.problem and upload.video_analysis_id is None
    empty = _report(graded=False) | {"players": []}
    assert "followed for 30 seconds" in processed(db, sent(client, auth), empty).problem
    impossible = _report(graded=False)
    impossible["players"][0]["metrics"]["top_speed_ms"] = 30.0
    assert "impossible" in processed(db, sent(client, auth), impossible).problem


def test_a_missing_file_fails_and_does_not_stop_the_queue(client, auth, db):
    upload_id = sent(client, auth)
    uploads.path_of(uuid.UUID(upload_id)).unlink()
    assert "missing" in processed(db, upload_id).problem


def test_the_oldest_waiting_video_is_next(client, auth, db):
    from data.pipelines.video.work import take_next

    first, second = sent(client, auth), sent(client, auth)
    db.get(VideoUpload, uuid.UUID(second)).created_at -= timedelta(days=9000)
    db.flush()
    assert str(take_next(db).id) == second
    assert client.delete(f"/video/uploads/{second}", headers=auth("coach_a")).status_code == 409, "in the worker's hands"
    assert client.delete(f"/video/uploads/{first}", headers=auth("coach_a")).status_code == 204


def test_taking_it_back_takes_everything_made_from_it(client, auth, db, world, folder):
    upload_id = sent(client, auth)
    clip = processed(db, upload_id).video_analysis_id
    client.put(f"/video/{clip}/tracks/7/player", headers=auth("coach_a"),
               json={"playerId": str(world["players"]["adult_a"].id), "playedOn": DAY.isoformat()})
    assert db.query(PerformanceEntry).filter_by(source="academy_video").count() == 1
    assert client.delete(f"/video/uploads/{upload_id}", headers=auth("coach_a")).status_code == 204
    db.expire_all()
    assert db.query(PerformanceEntry).filter_by(source="academy_video").count() == 0
    assert db.get(VideoAnalysis, clip) is None and db.get(VideoUpload, uuid.UUID(upload_id)) is None
    assert list(folder.iterdir()) == []
    assert db.query(AuditLog).filter_by(action="video.remove", entity_id=uuid.UUID(upload_id)).count() == 1


def test_a_refused_nul_check_lets_only_the_file_route_past(client, auth):
    """Video is full of zero bytes; every other body with one is still refused."""
    nul = b'{"title": "a\x00b"}'
    assert client.post("/video/uploads", headers=auth("coach_a"), content=nul).status_code == 422
    assert client.put(f"/video/{uuid.uuid4()}/tracks/7/player", headers=auth("coach_a"), content=nul).status_code == 422
