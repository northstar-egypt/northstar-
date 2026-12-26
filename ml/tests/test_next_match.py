"""The next opponent's reading (ml/pro/next_match.py), on invented results."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from ml.pro.next_match import PastSeason, Result, chances, facts, shared, walk_forward

START = date(2090, 8, 1)


def _league(rounds: int = 10) -> list[Result]:
    """Ten clubs; a club always scores as many as its number divided by three, whoever it plays."""
    clubs = [str(i) for i in range(10)]
    out = []
    for n in range(rounds):
        for k in range(5):
            a, b = clubs[k], clubs[9 - (k + n) % 5]
            home, away = (a, b) if n % 2 else (b, a)
            out.append(Result(START + timedelta(days=7 * n), home, away, int(home) // 3, int(away) // 3))
    return out


def _run(*scores: tuple[int, int]) -> list[Result]:
    """Club x's matches, oldest first, each at home to somebody new."""
    return [Result(START + timedelta(days=i), "x", f"o{i}", s, c) for i, (s, c) in enumerate(scores)]


def test_the_chances_add_up_and_favour_the_stronger_club():
    win, draw, loss = chances(_league(), {}, "9", "0")
    assert win + draw + loss == pytest.approx(1) and win > 0.6 > loss
    assert chances(_league(), {}, "0", "9")[2] > 0.6


def test_last_season_moves_the_start_but_not_far():
    past = {str(i): PastSeason(30, 30, 30) for i in range(10)} | {"9": PastSeason(30, 90, 10)}
    assert chances(_league(), past, "9", "8")[0] > chances(_league(), {}, "9", "8")[0]


def test_too_few_matches_give_no_chances():
    assert chances(_league(7), {}, "9", "0") is None  # 35 league matches
    assert chances(_league(), {}, "9", "newcomer") is None


def test_a_run_is_counted_back_from_the_last_match():
    assert [(f.key, f.good, f.n) for f in facts(_run((0, 1), (2, 1), (2, 1), (3, 1)), "x")] == [("winning", False, 3)]
    # The longer run is told, and a winning run is only told when it is as long as the unbeaten one.
    assert [(f.key, f.n) for f in facts(_run((0, 1), (1, 1), (2, 1), (2, 1), (3, 1)), "x")] == [("unbeaten", 4)]
    assert [(f.key, f.good) for f in facts(_run((1, 2), (1, 2), (1, 3)), "x")] == [("losing", True)]


def test_a_row_of_draws_is_told_once():
    assert [(f.key, f.n) for f in facts(_run((0, 1), (1, 1), (1, 1), (1, 1), (1, 1)), "x")] == [("winless", 5)]


def test_blanks_and_clean_sheets_need_to_be_often():
    found = {f.key: (f.n, f.of, f.good) for f in facts(_run((0, 0), (0, 1), (2, 1), (0, 1), (2, 1)), "x")}
    assert found == {"no_goal": (3, 5, True)}


def test_only_clubs_both_have_met_are_shared():
    results = [Result(START, "a", "c", 1, 0), Result(START, "d", "b", 0, 0), Result(START + timedelta(1), "c", "b", 2, 2),
               Result(START + timedelta(2), "a", "b", 1, 1)]
    (club, first, second), = shared(results, "a", "b")
    assert (club, first[0].side("a"), second[0].side("b")) == ("c", (1, 0), (2, 2))


def test_a_match_is_graded_only_on_the_days_before_it():
    results = _league()
    graded = walk_forward(results, {})
    # Forty matches come first, and changing the last round's scores changes no forecast before it.
    assert graded["matches"] == 10
    assert walk_forward(results[:45], {})["matches"] == 5
    assert graded["log_loss"] < graded["log_loss_even"]
