"""Tests for ml/pro/insights.py on small invented leagues (no real data).

Six teams of equal strength play a double round robin each season, so what each side is
expected to create is known; a test then changes one team's recent matches and checks the
card that comes out.
"""

from __future__ import annotations

import dataclasses
import math

import pytest

from ml.pro import insights as ins

DAY = 86_400
TEAMS = ["A", "B", "C", "D", "E", "F"]


def league(season: str = "S1", start: int = 1_600_000_000, xg: float = 1.4, goals: int = 1,
           late: int | None = 0) -> list[ins.Game]:
    games, kickoff = [], start
    for home in TEAMS:
        for away in TEAMS:
            if home != away:
                games.append(ins.Game(season, kickoff, home, away, goals, goals, xg, xg, late, late))
                kickoff += DAY
    return games


def two_seasons() -> list[ins.Game]:
    return league("S1") + league("S2", start=1_700_000_000)


def last_matches_of(games: list[ins.Game], team: str, season: str, n: int) -> list[int]:
    idx = [i for i, g in enumerate(games) if g.season == season and team in (g.home, g.away)]
    return idx[-n:]


def test_expectations_use_only_earlier_matches() -> None:
    games = two_seasons()
    before = ins.expectations(games)
    changed = list(games)
    changed[-1] = dataclasses.replace(games[-1], home_xg=6.0, away_xg=0.1)
    after = ins.expectations(changed)
    for i in range(len(games)):
        assert before[i] == pytest.approx(after[i])


def test_points_and_expected_points() -> None:
    games = [ins.Game("S1", 1, "A", "B", 2, 0, 1.0, 1.0), ins.Game("S1", 2, "B", "A", 1, 1, 1.0, 1.0)]
    rows = ins.team_matches(games, ins.expectations(games), "A", "S1")
    assert [r.points for r in rows] == [3, 1]
    assert [r.at_home for r in rows] == [True, False]
    # equal xG: same chance to win as to lose, so expected points are 3*w + d with w = l
    for r in rows:
        assert 0 < r.expected_points < 3 and r.points_variance > 0


def test_a_team_that_suddenly_allows_far_less_gets_a_better_defence_card() -> None:
    games = two_seasons()
    for i in last_matches_of(games, "A", "S2", ins.WINDOW):
        g = games[i]
        games[i] = dataclasses.replace(g, away_xg=0.2) if g.home == "A" else dataclasses.replace(g, home_xg=0.2)
    result = ins.team_insights(games, "A")
    assert result.season == "S2"
    defence = next(c for c in result.cards if c.key == "defence")
    assert defence.verdict == "better" and defence.sureness == "clear"
    assert defence.actual == pytest.approx(1.0)
    assert defence.rank == 1 and defence.of == 6
    assert defence.sample == ins.WINDOW and defence.window == f"last {ins.WINDOW} matches"


def test_a_league_that_plays_to_expectation_shows_no_chance_cards() -> None:
    result = ins.team_insights(two_seasons(), "C")
    assert not [c for c in result.cards if c.key in ("defence", "attack")]


def test_finishing_card_uses_the_poisson_spread() -> None:
    games = two_seasons()
    for i, g in enumerate(games):
        if g.season == "S2" and g.home == "B":
            games[i] = dataclasses.replace(g, home_goals=3)
    card = next(c for c in ins.team_insights(games, "B").cards if c.key == "finishing")
    rows = ins.team_insights(games, "B").matches
    goals, xg = sum(r.goals_for for r in rows), sum(r.xg_for for r in rows)
    assert card.z == pytest.approx(round((goals - xg) / math.sqrt(xg), 2))
    assert card.verdict == "better" and card.rank == 1


def test_late_goals_needs_enough_goals_with_known_minutes() -> None:
    unknown = league(late=None)
    assert all(c.key != "late_goals" for c in ins.team_insights(unknown, "A").cards)
    games = league(goals=1, late=0)
    for i, g in enumerate(games):
        if "D" in (g.home, g.away):  # D concedes every goal late
            games[i] = dataclasses.replace(g, home_late=1) if g.away == "D" else dataclasses.replace(g, away_late=1)
    card = next(c for c in ins.team_insights(games, "D").cards if c.key == "late_goals")
    assert card.verdict == "worse" and card.actual == 10 and card.sample == 10
    assert card.sample_unit == "goals conceded"


def test_cards_come_clearest_first_and_none_below_the_cut_off() -> None:
    games = two_seasons()
    for i, g in enumerate(games):
        if g.season == "S2" and g.home == "E":
            games[i] = dataclasses.replace(g, home_goals=4, away_goals=0)
    cards = ins.team_insights(games, "E").cards
    assert cards and [abs(c.z) for c in cards] == sorted((abs(c.z) for c in cards), reverse=True)
    assert all(abs(c.z) >= ins.SHOW_Z for c in cards)


def test_as_of_ignores_later_matches() -> None:
    games = two_seasons()
    cutoff = games[len(games) // 2 + 10].kickoff_unix
    later = [dataclasses.replace(g, home_xg=5.0) if g.kickoff_unix > cutoff else g for g in games]
    a = ins.team_insights(games, "A", "S2", as_of=cutoff)
    b = ins.team_insights(later, "A", "S2", as_of=cutoff)
    assert [r.xg_for for r in a.matches] == [r.xg_for for r in b.matches]
    assert a.cards == b.cards


def test_track_record_decides_whether_a_card_only_describes_the_past() -> None:
    clear_defence = ins.Card("defence", "better", "clear", -2.5, 1, 2, 5, "matches", "last 5")
    loose_defence = dataclasses.replace(clear_defence, sureness="worth watching", z=-1.2)
    late = ins.Card("late_goals", "worse", "worth watching", 1.5, 8, 5, 20, "goals conceded", "season")
    assert not clear_defence.past_only
    assert loose_defence.past_only
    assert late.past_only
    assert ins.Card("nothing", "better", "clear", 3, 1, 1, 1, "", "").past_only


def test_a_team_with_no_matches() -> None:
    with pytest.raises(ValueError):
        ins.team_insights(league(), "Z")
    assert ins.expectations([]) == {}


def test_wilson() -> None:
    low, high = ins.wilson(50, 100)
    assert low < 0.5 < high
    assert all(math.isnan(x) for x in ins.wilson(0, 0))


def test_a_clear_card_with_few_cases_leans_on_all_shown_cards_of_its_kind() -> None:
    points = ins.Card("points", "better", "clear", 2.5, 60, 45, 38, "matches", "season")
    assert points.evidence == (*ins.TRACK_RECORD["points"]["worth watching"], "worth watching")
    defence = ins.Card("defence", "better", "clear", -2.5, 1, 2, 5, "matches", "last 5")
    assert defence.evidence == (*ins.TRACK_RECORD["defence"]["clear"], "clear")
