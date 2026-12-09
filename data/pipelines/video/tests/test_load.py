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
