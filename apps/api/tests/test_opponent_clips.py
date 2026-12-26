"""Clips of the opponents (app/routers/opponents.py), on an invented league and a few invented bytes."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from tests.test_club_home import SEASON, _season, league  # noqa: F401  (a fixture)
from tests.test_next_match import coming  # noqa: F401  (a fixture)
from tests.test_video_upload import DAY, VIDEO, folder, other_coach  # noqa: F401  (fixtures)


def two_clubs(db, world):
    """An invented league of two: academy A's own club, and the opponent this returns."""
    from app.models.organization import Organization

    for i, key in enumerate(("matrix_own", "matrix_other")):
        club = Organization(id=uuid.uuid4(), name=f"Invented Rival {i}", type="club", sport="football", country="EG",
                            external_ids={"egypt": key})
        db.add(club)
        db.flush()
        _season(db, club, i, SEASON, date(2090, 8, 1))
    world["orgs"]["a"].external_ids = {"egypt_club": "matrix_own"}
    db.flush()
    return club


def invented_mark(db, world, who="coach_a", right=None, organization=None):
    from app.models.video_analysis import VideoAnalysis
    from app.models.video_mark import VideoMark
    from tests.test_video import _replay, _report

    clip = VideoAnalysis(sport="football", title="Invented clip", start_seconds=0.0, duration_seconds=60.0,
                         player_schema_ref="football.video_player.v1", team_schema_ref="football.video_team.v1",
                         report={**_report(), "replay": _replay()}, source="test", external_id=str(uuid.uuid4()),
                         organization_id=organization)
    db.add(clip)
    db.flush()
    user = world["users"][who]
    mark = VideoMark(video_analysis_id=clip.id, user_id=user.id, organization_id=user.organization_id, first_track=4,
                     second_track=1, kick=2.0, arrive=4.0, was_right=right,
                     reading={"kind": "pass", "verdict": "opened", "before": 0.01, "after": 0.06, "metres": 12.0,
                              "forward": 8.0, "xg": None})
    db.add(mark)
    db.flush()
    return mark


@pytest.fixture
def rival(db, world):
    return two_clubs(db, world)


def kept(client, auth) -> str:
    """A video sent only for clips, arrived."""
    made = client.post("/opponents/videos", headers=auth("coach_a"),
                       json={"title": "Rival v somebody", "playedOn": DAY.isoformat(), "sizeBytes": len(VIDEO)})
    assert made.status_code == 201, made.text
    sent = client.put(f"/video/uploads/{made.json()['id']}/file", headers=auth("coach_a"), content=VIDEO)
    assert sent.json()["status"] == "kept"
    return made.json()["id"]


def save(client, auth, club, **body):
    return client.post(f"/opponents/{club.id}/clips", headers=auth("coach_a"),
                       json={"phase": "defence", "note": "Nobody follows the late run."} | body)


def test_the_next_opponent_comes_first_and_your_own_club_never(client, auth, world, coming):  # noqa: F811
    world["orgs"]["a"].external_ids = {"egypt_club": "invented_3"}
    clubs = client.get("/opponents", headers=auth("coach_a")).json()
    assert (clubs[0]["name"], clubs[0]["next"]) == ("Invented Club 7", True)
    assert len(clubs) == 8 and "Invented Club 3" not in [c["name"] for c in clubs]
    assert sum(c["next"] for c in clubs) == 1


def test_a_coach_without_a_league_club_has_no_opponents(client, auth, league):  # noqa: F811
    assert client.get("/opponents", headers=auth("coach_a")).json() == []


def test_a_clip_is_cut_from_a_video_nobody_tracks(client, auth, db, rival):
    upload = kept(client, auth)
    r = save(client, auth, rival, uploadId=upload, start=12.5, end=20, note="  Late run.  ")
    assert r.status_code == 200, r.text
    (clip,) = r.json()
    assert (clip["uploadId"], clip["start"], clip["end"], clip["note"]) == (upload, 12.5, 20, "Late run.")
    assert (clip["videoId"], clip["kind"], clip["title"]) == (None, None, "Rival v somebody")
    # The worker leaves it alone: there is no pitch to measure on.
    from data.pipelines.video.work import take_next

    assert take_next(db) is None


def test_the_video_plays_back_in_parts(client, auth, rival):
    upload = kept(client, auth)
    part = client.get(f"/video/uploads/{upload}/file", headers=auth("coach_a") | {"Range": "bytes=4-7"})
    assert (part.status_code, part.content) == (206, b"ftyp")
    assert part.headers["x-content-type-options"] == "nosniff"


def test_another_academy_finds_nothing(client, auth, db, world, rival, other_coach):  # noqa: F811
    upload = kept(client, auth)
    clip = save(client, auth, rival, uploadId=upload, start=0, end=5).json()[0]
    world["orgs"]["b"].external_ids = {"egypt_club": "matrix_own"}
    with other_coach():
        assert client.get(f"/opponents/{rival.id}/clips", headers=auth("coach_a")).json() == []
        assert client.get(f"/video/uploads/{upload}/file", headers=auth("coach_a")).status_code == 404
        assert client.delete(f"/opponents/{rival.id}/clips/{clip['id']}", headers=auth("coach_a")).status_code == 404
        assert save(client, auth, rival, uploadId=upload, start=0, end=5).status_code == 404
    assert len(client.get(f"/opponents/{rival.id}/clips", headers=auth("coach_a")).json()) == 1


def test_a_saved_moment_becomes_a_clip_once(client, auth, db, world, rival):
    mark = invented_mark(db, world)
    assert save(client, auth, rival, markId=str(mark.id)).status_code == 200
    (clip,) = save(client, auth, rival, markId=str(mark.id), phase="attack", note="Again.").json()
    assert (clip["phase"], clip["note"], clip["kind"], clip["verdict"]) == ("attack", "Again.", "pass", "opened")
    assert (clip["start"], clip["end"], clip["source"]) == (0.0, 7.0, "test")
    # Taking the moment away takes the clip with it.
    client.delete(f"/video/{mark.video_analysis_id}/marks/{mark.id}", headers=auth("coach_a"))
    db.expire_all()
    assert client.get(f"/opponents/{rival.id}/clips", headers=auth("coach_a")).json() == []


def test_a_reading_called_wrong_is_not_repeated(client, auth, db, world, rival):
    mark = invented_mark(db, world, right=False)
    (clip,) = save(client, auth, rival, markId=str(mark.id)).json()
    assert (clip["kind"], clip["verdict"]) == (None, None)


def test_somebody_elses_moment_cannot_be_used(client, auth, db, world, rival):
    theirs = invented_mark(db, world, who="scout")
    assert save(client, auth, rival, markId=str(theirs.id)).status_code == 404
    hidden = invented_mark(db, world, organization=world["orgs"]["b"].id)
    assert save(client, auth, rival, markId=str(hidden.id)).status_code == 404


@pytest.mark.parametrize("times", [(5, 5), (9, 5), (0, 0.5), (0, 181)])
def test_a_clip_has_a_sensible_length(client, auth, rival, times):
    r = save(client, auth, rival, uploadId=kept(client, auth), start=times[0], end=times[1])
    assert r.status_code == 409, r.text


@pytest.mark.parametrize("body", [{}, {"uploadId": str(uuid.uuid4())}, {"uploadId": str(uuid.uuid4()), "start": 1},
                                  {"markId": str(uuid.uuid4()), "uploadId": str(uuid.uuid4()), "start": 1, "end": 5},
                                  {"markId": str(uuid.uuid4()), "note": "   "}, {"markId": str(uuid.uuid4()), "phase": "dance"}])
def test_half_a_clip_is_refused(client, auth, rival, body):
    assert save(client, auth, rival, **body).status_code == 422


def test_only_a_club_of_the_league_can_be_clipped(client, auth, db, world, rival):
    from sqlalchemy import select

    from app.models.organization import Organization

    mark = invented_mark(db, world)
    assert save(client, auth, world["orgs"]["b"], markId=str(mark.id)).status_code == 404
    own = db.scalar(select(Organization).where(Organization.external_ids["egypt"].astext == "matrix_own"))
    assert save(client, auth, own, markId=str(mark.id)).status_code == 404


def test_removing_a_clip_keeps_the_video_and_removing_the_video_takes_the_clips(client, auth, db, rival):
    upload = kept(client, auth)
    first = save(client, auth, rival, uploadId=upload, start=0, end=5).json()[0]
    save(client, auth, rival, uploadId=upload, start=6, end=9)
    left = client.delete(f"/opponents/{rival.id}/clips/{first['id']}", headers=auth("coach_a"))
    assert [c["start"] for c in left.json()] == [6]
    assert client.delete(f"/video/uploads/{upload}", headers=auth("coach_a")).status_code == 204
    assert client.get(f"/opponents/{rival.id}/clips", headers=auth("coach_a")).json() == []


def test_an_academy_keeps_only_so_many_videos(client, auth, monkeypatch, rival):
    from app.services import video_upload

    monkeypatch.setattr(video_upload, "MAX_KEPT", 1)
    kept(client, auth)
    r = client.post("/opponents/videos", headers=auth("coach_a"),
                    json={"title": "One more", "playedOn": DAY.isoformat(), "sizeBytes": 10})
    assert r.status_code == 409 and "already keeps 1" in r.json()["detail"]
