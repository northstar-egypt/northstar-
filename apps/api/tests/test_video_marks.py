"""Saved moments (app/services/video_marks.py): who sees them, who may change them, and the totals."""

from __future__ import annotations

import uuid

import pytest

from tests.test_video import _replay, _report

MARK = {"first": 4, "second": 1, "kick": 2, "arrive": 4}


@pytest.fixture
def clip(db, world):
    from app.models.video_analysis import VideoAnalysis

    v = VideoAnalysis(sport="football", title="Marks test clip", start_seconds=0.0, duration_seconds=60.0,
                      player_schema_ref="football.video_player.v1", team_schema_ref="football.video_team.v1",
                      report={**_report(), "replay": _replay()}, source="test", external_id=str(uuid.uuid4()))
    db.add(v)
    db.flush()
    return v


def test_a_moment_is_kept_once_and_the_server_reads_it_itself(client, auth, clip):
    url = f"/video/{clip.id}/marks"
    kept = client.post(url, json={**MARK, "verdict": "opened", "xg": 1}, headers=auth("coach_a")).json()
    said = client.get(f"/video/{clip.id}/moment?first=4&second=1&kick=2&arrive=4", headers=auth("coach_a")).json()
    [mark] = kept["marks"]
    assert (mark["kind"], mark["verdict"], mark["xg"]) == ("pass", said["verdict"], None)
    assert mark["mine"] is True and mark["wasRight"] is None
    again = client.post(url, json={**MARK, "wasRight": True}, headers=auth("coach_a")).json()
    assert [(m["id"], m["wasRight"]) for m in again["marks"]] == [(mark["id"], True)]
    # Marked backwards it is still the same moment.
    back = client.post(url, json={"first": 1, "second": 4, "kick": 4, "arrive": 2}, headers=auth("coach_a")).json()
    assert len(back["marks"]) == 1
    shot = client.post(url, json={"first": 1, "kick": 5, "arrive": 9}, headers=auth("coach_a")).json()["marks"][-1]
    assert (shot["kind"], shot["second"], shot["arrive"]) == ("shot", None, None)


def test_marks_are_shared_in_the_organisation_and_changed_only_by_their_author(client, auth, clip, world, db):
    from app.models.enums import UserRole
    from app.models.user import User

    a = world["users"]["coach_a"]
    mate = User(email=f"mate.{uuid.uuid4().hex[:8]}@test.invalid", password_hash=a.password_hash, full_name="Test mate",
                role=UserRole.COACH.value, organization_id=a.organization_id, is_active=True)
    db.add(mate)
    db.flush()
    world["users"]["mate"] = mate
    url = f"/video/{clip.id}/marks"
    mark = client.post(url, json=MARK, headers=auth("coach_a")).json()["marks"][0]
    seen = client.get(url, headers=auth("mate")).json()["marks"]
    assert [(m["id"], m["mine"]) for m in seen] == [(mark["id"], False)]
    for stranger in ("coach_b", "scout", "federation"):
        assert client.get(url, headers=auth(stranger)).json() == {"marks": [], "totals": []}
    for other in ("mate", "coach_b", "scout"):
        assert client.put(f"{url}/{mark['id']}", json={"wasRight": False}, headers=auth(other)).status_code == 404
        assert client.delete(f"{url}/{mark['id']}", headers=auth(other)).status_code == 404
    assert client.put(f"{url}/{mark['id']}", json={"wasRight": False}, headers=auth("coach_a")).json()["marks"][0]["wasRight"] is False
    assert client.delete(f"{url}/{mark['id']}", headers=auth("coach_a")).json() == {"marks": [], "totals": []}


def test_what_is_not_a_moment_is_not_kept(client, auth, clip, monkeypatch):
    from app.services import video_marks

    url = f"/video/{clip.id}/marks"
    for wrong in ({**MARK, "second": 99}, {**MARK, "arrive": None}, {**MARK, "arrive": 2}, {**MARK, "kick": -1}):
        assert client.post(url, json=wrong, headers=auth("coach_a")).status_code == 422, wrong
    monkeypatch.setattr(video_marks, "MOST", 1)
    assert client.post(url, json=MARK, headers=auth("coach_a")).status_code == 200
    assert client.post(url, json={**MARK, "arrive": 5}, headers=auth("coach_a")).status_code == 409


def _mark(first, second, kick, arrive=None, was_right=None, **said):
    from app.models.video_mark import VideoMark

    kind = "shot" if second is None else "carry" if second == first else said.pop("kind", "pass")
    reading = {"kind": kind, "verdict": None, "before": None, "after": None, "metres": None, "forward": None, "xg": None}
    return VideoMark(first_track=first, second_track=second, kick=kick, arrive=arrive, was_right=was_right,
                     reading=reading | said)


def _row(rows, track):
    return next(r for r in rows if r["track"] == track)


def test_a_pass_gets_the_shot_it_made_even_after_a_run():
    from app.services.video_marks import totals

    rows = totals([_mark(1, 2, 10, 11, verdict="opened", before=0.01, after=0.05, forward=20.0),
                   _mark(2, 2, 11, 14), _mark(2, None, 14.2, xg=0.3)])
    one, two = _row(rows, 1), _row(rows, 2)
    assert (one["passes"], one["opened"], one["xa"], one["danger_added"], one["forward_m"]) == (1, 1, 0.3, 0.04, 20.0)
    assert (two["runs"], two["shots"], two["xg"], two["xa"]) == (1, 1, 0.3, 0.0)


@pytest.mark.parametrize("marks", [
    [(1, 2, 10, 11), (2, None, 25)],  # too long after
    [(1, 2, 10, 11), (3, None, 12)],  # somebody else shot
    [(1, 2, 10, 11), (2, 5, 12, 13, None, "lost"), (2, None, 15)],  # the ball was lost in between
])
def test_a_shot_the_pass_did_not_make_gives_nothing(marks):
    from app.services.video_marks import totals

    made = [_mark(*m[:4], **({"kind": m[5]} if len(m) > 5 else {}), **({"xg": 0.3} if m[1] is None else {})) for m in marks]
    assert _row(totals(made), 1)["xa"] == 0.0


def test_twice_saved_counts_once_wrong_counts_nothing_and_one_name_is_one_row():
    from app.services.video_marks import totals

    assert _row(totals([_mark(1, 2, 10.0, 11), _mark(1, 2, 10.4, 11)]), 1)["passes"] == 1
    assert totals([_mark(1, 2, 10.0, 11), _mark(1, 2, 10.4, 11, was_right=False)]) == []
    [row] = totals([_mark(1, 2, 10, 11), _mark(7, 2, 30, 31)], {1: 1, 7: 1})
    assert (row["track"], row["passes"]) == (1, 2)
