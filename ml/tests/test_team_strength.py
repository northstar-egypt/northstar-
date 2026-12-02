"""ml/pro/team_strength.py on made-up matches (no real data in tests)."""

import math

from ml.pro import team_strength as ts


def _match(i, home, away, hxg, axg, hg, ag):
    return {"id": i, "status": "complete", "date_unix": 1_600_000_000 + i * 86400, "homeID": home,
            "awayID": away, "team_a_xg": hxg, "team_b_xg": axg, "homeGoalCount": hg, "awayGoalCount": ag}


def _league():
    out, i = [], 0
    for _ in range(3):
        for h in (1, 2, 3):
            for a in (1, 2, 3):
                if h != a:
                    strong_h, strong_a = h == 1, a == 1
                    out.append(_match(i, h, a, 2.5 if strong_h else 1.0, 2.5 if strong_a else 0.8,
                                      2 if strong_h else 1, 2 if strong_a else 0))
                    i += 1
    return out


def test_the_strong_team_is_rated_strongest_and_favoured():
    r = ts.fit(ts.completed(_league()))
    assert max((1, 2, 3), key=r.strength) == 1
    win, draw, loss = ts.outcome(*r.expected(1, 2))
    assert math.isclose(win + draw + loss, 1.0) and win > loss


def test_bookmaker_margin_is_removed():
    p = ts.bookmaker({"odds_ft_1": 2.0, "odds_ft_x": 3.4, "odds_ft_2": 3.8})
    assert math.isclose(sum(p), 1.0) and p[0] > p[2]
    assert ts.bookmaker({"odds_ft_1": 0, "odds_ft_x": 3.4, "odds_ft_2": 3.8}) is None


def test_player_context_shares_and_mid_season_movers():
    matches = _league()
    player = {"club_team_id": 1, "club_team_2_id": -1, "minutes_played_overall": 540,
              "goals_overall": 4, "assists_overall": 2}
    c = ts.player_context(player, matches)
    team_goals = sum(m["homeGoalCount"] if m["homeID"] == 1 else m["awayGoalCount"]
                     for m in matches if 1 in (m["homeID"], m["awayID"]))
    assert c["club_matches"] == 12 and math.isclose(c["minutes_share"], 0.5)
    assert math.isclose(c["goal_share"], 6 / team_goals)
    assert ts.player_context({**player, "club_team_2_id": 2}, matches) is None


def test_season_totals_rank_the_strong_team_first_and_skip_clubs_without_xg():
    totals = {c: {"matches": 10, "xg_for": f, "xg_against": a}
              for c, f, a in (("a", 20, 8), ("b", 12, 12), ("c", 10, 14), ("d", 8, 16))}
    totals["e"] = {"matches": 10, "xg_for": None, "xg_against": 9}
    s = ts.season_strength(totals)
    assert set(s) == {"a", "b", "c", "d"}
    assert (s["a"]["rank"], s["d"]["rank"], s["a"]["of"]) == (1, 4, 4)
    assert ts.season_strength({"a": totals["a"]}) == {}
