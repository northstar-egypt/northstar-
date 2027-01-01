"""The video report loader refuses numbers the sport module does not allow."""

from __future__ import annotations

from data.pipelines.video.load import problems, row


def _report() -> dict:
    return {
        "step_seconds": 0.2,
        "players": [{"track": 4, "team": 0, "role": "player",
                     "metrics": {"minutes": 1.0, "distance_m": 120.0, "metres_per_minute": 120.0,
                                 "top_speed_ms": 6.0, "sprints": 0},
                     "mean_xy": [50.0, 30.0], "heatmap": [[0]]}],
        "teams": [{"team": 0, "own_goal_x": 0.0,
                   "metrics": {"width": 45.0, "depth": 33.0, "compactness": 16.0, "line_height": 25.0},
                   "timeline": [{"t": 0.0}, {"t": 60.0}], "heatmap": [[0]]}],
    }


def test_a_sound_report_has_no_problems() -> None:
    assert problems(_report()) == []
    assert row(_report(), title="t", source="soccertrack", external_id="x").duration_seconds == 60.0


def test_an_impossible_speed_is_refused() -> None:
    bad = _report()
    bad["players"][0]["metrics"]["top_speed_ms"] = 30.0  # 108 km/h: a tracking glitch
    assert any("top_speed_ms is above" in p for p in problems(bad))


def test_a_missing_number_and_an_unknown_team_are_refused() -> None:
    bad = _report()
    del bad["teams"][0]["metrics"]["line_height"]
    bad["players"][0]["team"] = 3
    found = problems(bad)
    assert any("line_height is missing" in p for p in found)
    assert any("team 3 is not in the report" in p for p in found)


def _ball() -> dict:
    return {"model": "fab_r7.onnx", "searched_frames": 300, "seen_frames": 200,
            "path": [[0.0, 50.0, 30.0], [0.2, 51.0, 30.5]],
            "possession": [{"team": 0, "share": 1.0}],
            "passes": [{"t": 3.0, "team": 0, "complete": True, "from_xy": [50.0, 30.0], "to_xy": [60.0, 31.0]}]}


def test_a_sound_ball_block_has_no_problems() -> None:
    good = _report()
    good["ball"] = _ball()
    assert problems(good) == []


def test_a_ball_block_with_a_bad_share_or_an_unknown_team_is_refused() -> None:
    bad = _report()
    bad["ball"] = _ball()
    bad["ball"]["possession"] = [{"team": 0, "share": 0.7}, {"team": 3, "share": 0.6}]
    found = problems(bad)
    assert any("do not add up to 1" in p for p in found)
    assert any("team 3 is not in the report" in p for p in found)


def test_a_replay_is_checked() -> None:
    track = {"track": 4, "team": 0, "role": "player", "start": 0, "xy": [[50.0, 30.0], None, [51.0, 30.0]]}
    good = _report() | {"replay": {"step": 0.2, "tracks": [track]}}
    assert problems(good) == []
    bad = _report() | {"replay": {"step": 0.2, "tracks": [track | {"team": 3}, track | {"xy": [[900.0, 30.0]]}]}}
    found = problems(bad)
    assert any("team 3 is not in the report" in p for p in found) and any("leaves the pitch" in p for p in found)
    assert problems(_report() | {"replay": {"step": 0, "tracks": []}})
    kit = {"team": 0, "shirt": "#2286ec", "shorts": None, "socks": None, "keeper": {"shirt": "#fc2d6e"}}
    assert problems(_report() | {"replay": {"step": 0.2, "tracks": [track], "kits": [kit]}}) == []
    for wrong in ({"team": 5}, {"shirt": "blue"}, {"shirt": "#2286ec;x"}):
        assert problems(_report() | {"replay": {"step": 0.2, "tracks": [track], "kits": [kit | wrong]}})


def test_a_report_that_arrives_with_names_is_refused() -> None:
    """Names are given in the app by a coach and audited, so a file may not bring its own."""
    assert any("names are given in the app" in p for p in problems(_report() | {"named": {"4": "x"}}))
