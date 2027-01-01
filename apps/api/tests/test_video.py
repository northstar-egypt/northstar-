"""Match video analysis endpoints (app/routers/video.py).

One invented report of our own, so the tests mean the same on CI's empty database and on a
local one with SoccerTrack clips loaded.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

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


# ---------------------------------------------------------------------------
# The replay, and reading a marked moment
# ---------------------------------------------------------------------------


def _replay() -> dict:
    """Ten seconds at 5 samples a second: a runner (team 0) going up the pitch at 7 m/s, a defender
    (team 1) 2 m beside them at 4 m/s, and the passer (team 0) with a second defender 5 m away."""
    def line(x, y, v):
        return [[round(x + v * i / 5, 1), y] for i in range(51)]

    def track(n, team, xy):
        return {"track": n, "team": team, "role": "player", "start": 0, "xy": xy}

    return {"step": 0.2, "tracks": [track(1, 0, line(20.0, 30.0, 7.0)), track(2, 1, line(20.0, 32.0, 4.0)),
                                    track(3, 1, line(15.0, 10.0, 0.0)), track(4, 0, line(10.0, 10.0, 0.0))]}


PASS = "first=4&second=1&kick=2&arrive=4"


def test_a_marked_pass_is_explained(client, auth, clip, db):
    clip.report = {**_report(), "replay": _replay()}
    db.flush()
    assert client.get(f"/video/{clip.id}", headers=auth("coach_a")).json()["hasReplay"] is True
    body = client.get(f"/video/{clip.id}/moment?{PASS}", headers=auth("coach_a")).json()
    assert body["kind"] == "pass" and body["metres"] is not None
    # Two defenders are not a team: no verdict is made up from them.
    assert body["verdict"] is None and body["options"] == []
    assert body["pressure"] == {"track": 3, "metres": 5.0, "free": True}
    assert body["pace"]["track"] == 1 and body["pace"]["defender"] == 2 and body["pace"]["faster"] is True
    assert body["pace"]["kmh"] == pytest.approx(25.2, abs=0.4)
    assert body["pace"]["defenderKmh"] == pytest.approx(14.4, abs=0.4)


def test_the_replay_comes_in_the_part_asked_for(client, auth, clip, db):
    clip.report = {**_report(), "replay": _replay()}
    db.flush()
    body = client.get(f"/video/{clip.id}/replay?start=4&seconds=2", headers=auth("scout")).json()
    assert body["tracks"][0]["start"] == 20 and len(body["tracks"][0]["xy"]) == 11
    assert 0 < body["grade"]["verdictRight"] <= 1
    assert client.get(f"/video/{clip.id}/replay?seconds=9999", headers=auth("scout")).status_code == 422


def test_the_second_player_says_what_the_action_was(client, auth, clip, db):
    clip.report = {**_report(), "replay": _replay()}
    db.flush()

    def kind(query: str) -> str:
        return client.get(f"/video/{clip.id}/moment?{query}", headers=auth("scout")).json()["kind"]

    assert kind("first=4&second=4&kick=2&arrive=4") == "carry"
    assert kind("first=4&second=2&kick=2&arrive=4") == "lost"
    assert kind("first=4&kick=2") == "shot"
    backwards = client.get(f"/video/{clip.id}/moment?first=1&second=4&kick=4&arrive=2", headers=auth("scout")).json()
    assert (backwards["first"], backwards["second"], backwards["kick"]) == (4, 1, 2)


def test_a_moment_that_cannot_be_or_has_no_replay_is_refused(client, auth, clip, db):
    assert client.get(f"/video/{clip.id}", headers=auth("scout")).json()["hasReplay"] is False
    for path in (f"moment?{PASS}", "freeze?t=2", "movement"):
        assert client.get(f"/video/{clip.id}/{path}", headers=auth("scout")).status_code == 404
    clip.report = {**_report(), "replay": _replay()}
    db.flush()
    for wrong in ("moment?first=4&second=99&kick=2&arrive=4", "moment?first=4&second=1&kick=2",
                  "moment?first=4&second=1&kick=2&arrive=90", "freeze?t=2&holder=99", "freeze?t=nan"):
        assert client.get(f"/video/{clip.id}/{wrong}", headers=auth("scout")).status_code == 422, wrong


def test_a_paused_moment_and_the_movement_are_read(client, auth, clip, db):
    line = [{"track": 20 + k, "team": 1, "role": "player", "start": 0, "xy": [[80.0, 6.0 + 7 * k]] * 200} for k in range(8)]
    holder = {"track": 50, "team": 0, "role": "player", "start": 0, "xy": [[50.0, 30.0]] * 200}
    free = {"track": 51, "team": 0, "role": "player", "start": 0, "xy": [[60.0, 40.0]] * 200}
    clip.report = {**_report(), "replay": {"step": 0.2, "tracks": [*line, holder, free]}}
    db.flush()
    body = client.get(f"/video/{clip.id}/freeze?t=5&holder=50", headers=auth("coach_a")).json()
    assert [t["team"] for t in body["teams"]] == [1] and body["teams"][0]["gap"]["metres"] == 7.0
    assert body["options"][0]["track"] == 51 and body["options"][0]["on"] is True
    moved = client.get(f"/video/{clip.id}/movement", headers=auth("coach_a")).json()
    assert {p["track"] for p in moved["players"]} == {*range(20, 28), 50, 51} and moved["sprints"] == []
    assert next(p for p in moved["players"] if p["track"] == 51)["roomM"] == pytest.approx(20.0, abs=0.1)


def test_who_owns_the_space_is_read_over_time(client, auth, clip, db):
    left = {"track": 1, "team": 0, "role": "player", "start": 0, "xy": [[20.0, 34.0]] * 20}
    right = {"track": 2, "team": 1, "role": "player", "start": 0, "xy": [[85.0, 34.0]] * 10}
    clip.report = {**_report(), "replay": {"step": 0.2, "tracks": [left, right]}}
    db.flush()
    body = client.get(f"/video/{clip.id}/space?start=1&seconds=60", headers=auth("coach_a")).json()
    assert (body["cols"], body["rows"], body["first"]) == (35, 23, 5) and len(body["frames"]) == 15
    grid = body["frames"][0]
    # Each owns the half they stand in, and once one of them is lost there is nothing to compare.
    assert len(grid) == 35 * 23 and grid[0] == "z" and grid[34] == "0" and body["frames"][-1] is None
    assert client.get(f"/video/{clip.id}/space?seconds=1000", headers=auth("coach_a")).status_code == 422


VIEW = {"frame": [4096, 1080], "x": [0.0, 105.0, 2], "y": [0.0, 68.0, 2],
        "pixels": [[0.0, 0.0], [4096.0, 0.0], None, [4096.0, 1080.0]]}


@pytest.fixture
def video_file(clip, db, tmp_path, monkeypatch):
    from app.config import get_settings
    from app.services.video import file_name

    monkeypatch.setenv("VIDEO_DIR", str(tmp_path))
    get_settings.cache_clear()
    clip.report = {**_report(), "replay": _replay(), "view": VIEW}
    db.flush()
    path = tmp_path / file_name(clip.source, clip.external_id)
    path.parent.mkdir(parents=True)
    path.write_bytes(bytes(range(200)))
    yield path
    monkeypatch.undo()
    get_settings.cache_clear()


def test_the_video_plays_in_parts_with_where_the_grass_is(client, auth, clip, video_file):
    assert client.get(f"/video/{clip.id}", headers=auth("coach_a")).json()["hasVideo"] is True
    part = client.get(f"/video/{clip.id}/file", headers={**auth("coach_a"), "Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == bytes(range(10, 20))
    assert part.headers["content-type"] == "video/mp4" and "private" in part.headers["cache-control"]
    view = client.get(f"/video/{clip.id}/replay", headers=auth("coach_a")).json()["view"]
    assert view["frame"] == [4096, 1080] and view["pixels"][2] is None


@pytest.mark.parametrize("who", ["player_self", "admin"])
def test_the_video_is_closed_to_players_and_admins(client, auth, clip, video_file, who):
    assert client.get(f"/video/{clip.id}/file", headers=auth(who)).status_code == 403


def test_a_video_this_server_does_not_have_is_404(client, auth, clip, video_file):
    video_file.unlink()
    assert client.get(f"/video/{clip.id}", headers=auth("scout")).json()["hasVideo"] is False
    assert client.get(f"/video/{clip.id}/file", headers=auth("scout")).status_code == 404


def test_a_clips_file_name_cannot_leave_the_video_folder():
    from app.services.video import file_name

    assert file_name("test", "../../etc/passwd") == "clips/test-_etc_passwd.mp4"
    assert file_name("academy_video", "../secret") is None and file_name("test", None) is None


def test_another_academys_clip_keeps_its_replay_to_itself(client, auth, clip, db, world, video_file):
    clip.report = {**_report(), "replay": _replay()}
    clip.organization_id = world["orgs"]["b"].id
    db.flush()
    assert client.get(f"/video/{clip.id}/replay", headers=auth("coach_a")).status_code == 404
    assert client.get(f"/video/{clip.id}/file", headers=auth("coach_a")).status_code == 404
    for path in (f"moment?{PASS}", "freeze?t=2", "movement"):
        assert client.get(f"/video/{clip.id}/{path}", headers=auth("coach_a")).status_code == 404


# ---------------------------------------------------------------------------
# Naming a tracked player
# ---------------------------------------------------------------------------

DAY = (date.today() - timedelta(days=20)).isoformat()


def _name(client, auth, clip, player, *, who="coach_a", track=7, day=DAY):
    return client.put(f"/video/{clip.id}/tracks/{track}/player", headers=auth(who),
                      json={"playerId": str(player.id), "playedOn": day})


def _on_video(client, auth, player, who="scout"):
    return client.get(f"/players/{player.id}/video", headers=auth(who))


def _two_teams(clip, db):
    """The invented clip with a second track on the same team and a third on the other one."""
    report = _report()
    first, team = report["players"][0], report["teams"][0]
    report["players"] += [{**first, "track": 8}, {**first, "track": 9, "team": 1}]
    report["teams"].append({**team, "team": 1})
    clip.report = report
    db.flush()


def test_a_named_track_shows_in_the_players_file(client, auth, clip, world):
    player = world["players"]["adult_a"]
    named = _name(client, auth, clip, player)
    assert named.status_code == 200, named.text
    assert named.json()["playedOn"] == DAY
    assert named.json()["players"][0]["name"] == {
        "playerId": str(player.id), "fullName": player.full_name, "removable": True}

    [seen] = _on_video(client, auth, player).json()
    assert (seen["title"], seen["playedOn"], seen["player"]["track"]) == ("Video test clip", DAY, 7)
    assert seen["player"]["metrics"]["distance_m"] == 60.0 and seen["accuracy"]["idf1"] == 0.85
    # A scout reads the name on the clip and cannot change it.
    clip_for_scout = client.get(f"/video/{clip.id}", headers=auth("scout")).json()
    assert clip_for_scout["canName"] is False
    assert clip_for_scout["players"][0]["name"]["removable"] is False


def test_the_numbers_are_an_ordinary_record_and_naming_is_audited(client, auth, clip, db, world):
    from app.models.audit_log import AuditLog
    from app.models.performance_entry import PerformanceEntry

    player = world["players"]["adult_a"]
    before = client.get(f"/players/{player.id}/profile", headers=auth("coach_a")).json()["performance"]
    _name(client, auth, clip, player)
    entry = db.query(PerformanceEntry).filter_by(player_id=player.id, schema_ref="football.video_player.v1").one()
    assert entry.metrics == _report()["players"][0]["metrics"]
    assert entry.is_validated and entry.source == "test" and entry.period_start.isoformat() == DAY
    # The clip has a card of its own, so the tables of match records do not change.
    after = client.get(f"/players/{player.id}/profile", headers=auth("coach_a")).json()["performance"]
    assert after == before
    assert db.query(AuditLog).filter_by(action="video.name", entity_id=player.id).count() == 1


def test_taking_the_name_off_takes_the_numbers_with_it(client, auth, clip, db, world):
    from app.models.audit_log import AuditLog
    from app.models.performance_entry import PerformanceEntry

    player = world["players"]["adult_a"]
    _name(client, auth, clip, player)
    gone = client.delete(f"/video/{clip.id}/tracks/7/player", headers=auth("coach_a"))
    assert gone.status_code == 200 and gone.json()["players"][0]["name"] is None
    assert _on_video(client, auth, player).json() == []
    assert db.query(AuditLog).filter_by(action="video.unname", entity_id=player.id).count() == 1
    assert db.query(PerformanceEntry).filter_by(schema_ref="football.video_player.v1", source="test").count() == 0
    # Free to be named again, and now on another day.
    assert _name(client, auth, clip, player, day=date.today().isoformat()).status_code == 200


def test_a_coach_names_only_their_own_players(client, auth, clip, world):
    other = world["players"]["adult_b"]
    assert _name(client, auth, clip, other).status_code == 404
    for who in ("scout", "federation", "player_self"):
        assert _name(client, auth, clip, world["players"]["adult_a"], who=who).status_code == 403


def test_another_academys_name_is_not_shown_or_removable(client, auth, clip, db, world):
    """Coach A learns that somebody is named, not who, and can neither replace nor remove it."""
    from app.models.performance_entry import PerformanceEntry

    other = world["players"]["adult_b"]
    entry = PerformanceEntry(player_id=other.id, sport="football", period_type="video_player",
                             period_start=date.today(), metrics=_report()["players"][0]["metrics"],
                             schema_ref="football.video_player.v1", source="test", is_validated=True)
    db.add(entry)
    db.flush()
    clip.report = _report() | {"named": {"7": str(entry.id)}}
    db.flush()
    body = client.get(f"/video/{clip.id}", headers=auth("coach_a"))
    assert body.json()["players"][0]["name"] == {"playerId": None, "fullName": None, "removable": False}
    assert other.full_name not in body.text and str(other.id) not in body.text
    refused = _name(client, auth, clip, world["players"]["adult_a"], day=date.today().isoformat())
    assert refused.status_code == 409 and other.full_name not in refused.text
    assert client.delete(f"/video/{clip.id}/tracks/7/player", headers=auth("coach_a")).status_code == 404


def test_a_name_goes_when_guardians_withdraw_consent(client, auth, clip, world):
    """The clip stays; a scout can no longer tell who the child on it is."""
    child = world["players"]["minor_ok_a"]
    assert _name(client, auth, clip, child).status_code == 200
    assert child.full_name in client.get(f"/video/{clip.id}", headers=auth("scout")).text
    done = client.post(f"/players/{child.id}/consent/withdraw", headers=auth("coach_a"),
                       json={"purposes": ["scouting_visibility"], "guardianName": "Invented Guardian"})
    assert done.status_code < 300, done.text
    assert child.full_name not in client.get(f"/video/{clip.id}", headers=auth("scout")).text
    assert _on_video(client, auth, child).status_code == 404


def test_names_that_cannot_be_right_are_refused(client, auth, clip, db, world):
    _two_teams(clip, db)
    player, other = world["players"]["adult_a"], world["players"]["minor_ok_a"]
    assert _name(client, auth, clip, player, track=99).status_code == 404
    assert _name(client, auth, clip, player, day=(date.today() + timedelta(days=1)).isoformat()).status_code == 409
    assert _name(client, auth, clip, player).status_code == 200
    # The tracker can lose a player and pick them up again as a new track, on the same team.
    assert _name(client, auth, clip, player, track=8).status_code == 200
    assert len(_on_video(client, auth, player).json()) == 2
    assert "other team" in _name(client, auth, clip, player, track=9).json()["detail"]
    assert "already has a name" in _name(client, auth, clip, other).json()["detail"]
    assert "already dated" in _name(client, auth, clip, other, track=9, day=date.today().isoformat()).json()["detail"]
    other.primary_sport = "table_tennis"
    db.flush()
    assert "another sport" in _name(client, auth, clip, other, track=9).json()["detail"]


def test_the_name_follows_a_merged_record(client, auth, clip, db, world):
    from app.models.performance_entry import PerformanceEntry

    first, second = world["players"]["adult_a"], world["players"]["minor_ok_a"]
    _name(client, auth, clip, first)
    # What a merge does to the row (services/merge.py, _move_performance).
    db.query(PerformanceEntry).filter_by(schema_ref="football.video_player.v1", source="test").update(
        {"player_id": second.id})
    db.expire_all()
    assert _on_video(client, auth, first).json() == []
    assert len(_on_video(client, auth, second).json()) == 1


def test_loading_a_new_analysis_takes_the_old_names_and_their_numbers(client, auth, clip, db, world):
    """New tracks have new numbers, so an old name could land on the wrong player."""
    from app.models.performance_entry import PerformanceEntry
    from app.models.video_analysis import VideoAnalysis
    from data.pipelines.video.load import remove

    _name(client, auth, clip, world["players"]["adult_a"])
    assert remove(db, "test", clip.external_id) == 1
    assert db.query(VideoAnalysis).filter_by(external_id=clip.external_id).count() == 0
    assert db.query(PerformanceEntry).filter_by(schema_ref="football.video_player.v1", source="test").count() == 0
    assert remove(db, "test", "never loaded") == 0


def test_a_season_starts_in_august():
    from app.services.video import season_start

    assert season_start(date(2026, 8, 1)) == date(2026, 8, 1)
    assert season_start(date(2027, 7, 31)) == date(2026, 8, 1)


def test_oversight_counts_an_academys_own_measured_videos(client, auth, db, world, clip):
    """Its own analysed videos this season, the latest match day and the players named. Outside footage
    (`clip` belongs to nobody), another sport, a video kept only for clips and last season's match do
    not count."""
    from app.services.video import season_start
    from app.models.video_analysis import VideoAnalysis
    from app.models.video_upload import VideoUpload

    academy = world["orgs"]["a"]

    def rows(sport="football"):
        body = client.get(f"/oversight?sport={sport}", headers=auth("federation")).json()
        return {r["organization"]["id"]: r for r in body["academies"]}

    before = rows()
    assert before[str(academy.id)]["matchVideos"] == 0 and before[str(academy.id)]["lastFilmedOn"] is None

    def filmed(day, status="done"):
        v = None
        if status == "done":
            v = VideoAnalysis(sport="football", title="Own match", start_seconds=0.0, duration_seconds=60.0,
                              player_schema_ref=clip.player_schema_ref, team_schema_ref=clip.team_schema_ref,
                              report=_report(), source="academy_video", external_id=str(uuid.uuid4()),
                              organization_id=academy.id)
            db.add(v)
            db.flush()
        db.add(VideoUpload(organization_id=academy.id, video_analysis_id=v.id if v else None, sport="football",
                           title="Own match", played_on=day, size_bytes=1, status=status))
        db.flush()
        return v

    start = season_start(date.today())
    filmed(start - timedelta(days=1))
    assert rows()[str(academy.id)]["matchVideos"] == 0
    old, new = start, max(start, date.today() - timedelta(days=5))
    first, second = filmed(new), filmed(old)
    filmed(date.today(), status="kept")
    player = world["players"]["adult_a"]
    # The same player on both videos is one player.
    for v, day in ((first, new), (second, old)):
        done = _name(client, auth, v, player, day=day.isoformat())
        assert done.status_code in (200, 204), done.text

    after = rows()
    mine = after[str(academy.id)]
    assert (mine["matchVideos"], mine["lastFilmedOn"], mine["playersNamedOnVideo"]) == (2, new.isoformat(), 1)
    assert all(r["matchVideos"] == before[k]["matchVideos"] for k, r in after.items() if k != str(academy.id))
    assert all(r["matchVideos"] == 0 for r in rows("table_tennis").values() if r["organization"]["id"] == str(academy.id))
