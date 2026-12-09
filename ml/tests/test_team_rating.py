"""Tests for ml/pro/team_rating.py, on small invented leagues (no real data).

What it is for: prove the rating logic, the strictly-before-the-match rule, the
season carry-over and the scores behave as described, so a break in any of them fails
a test. The model itself is evaluated in ml/run_team_rating_eval.py.

The invented league has four teams where team 1 is clearly the strongest and team 4
clearly the weakest.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from ml.pro.team_rating import (
    AWAY,
    DRAW,
    HOME,
    Constants,
    Match,
    TeamStrengthModel,
    bootstrap_mean_difference,
    brier_score,
    calibration_bins,
    class_shares,
    fit_constants,
    home_advantage_by_season,
    log_loss,
    odds_to_probabilities,
    outcome_array,
    outcome_probabilities,
    parse_matches,
    per_match_log_loss,
    probability_matrix,
    season_label_from_start,
    season_order,
    tune,
    walk_forward,
)

ATTACK = {1: 2.2, 2: 1.5, 3: 1.2, 4: 0.8}
DEFENCE = {1: 0.7, 2: 1.2, 3: 1.4, 4: 2.0}
HOME_BOOST = 1.2
DAY = 86_400


def make_league(season: str = "S1", rounds: int = 6, start: int = 1_600_000_000) -> list[Match]:
    """Every ordered pair of the four teams plays once per round, one match per day."""
    matches: list[Match] = []
    kickoff = start
    for _ in range(rounds):
        for home, attack_home in ATTACK.items():
            for away, attack_away in ATTACK.items():
                if home == away:
                    continue
                home_xg = attack_home * DEFENCE[away] / 1.35 * HOME_BOOST
                away_xg = attack_away * DEFENCE[home] / 1.35
                matches.append(Match(season, kickoff, home, away, round(home_xg),
                                     round(away_xg), home_xg, away_xg))
                kickoff += DAY
    return matches


def league_constants(matches: list[Match], metric: str = "xg") -> Constants:
    return fit_constants(matches, {matches[0].season}, metric)  # type: ignore[arg-type]


# ------------------------------------------------------------------ ratings and prediction


def test_stronger_team_is_rated_higher_and_predicted_to_win() -> None:
    matches = make_league()
    constants = league_constants(matches)
    predictions, model = walk_forward(matches, 10, 0.3, constants, "xg")
    strengths = model.strengths()
    assert strengths[1] > strengths[2] > strengths[3] > strengths[4]
    home_win, _, _ = outcome_probabilities(*model.expected_goals(1, 4))
    _, _, away_win = outcome_probabilities(*model.expected_goals(4, 1))
    assert home_win > 0.7
    assert away_win > 0.5
    for prediction in predictions:
        assert sum(prediction.probs) == pytest.approx(1.0)


def test_equal_teams_without_home_advantage_get_symmetric_chances() -> None:
    home, draw, away = outcome_probabilities(1.4, 1.4)
    assert home == pytest.approx(away)
    assert home + draw + away == pytest.approx(1.0)
    assert draw > 0.2


def test_higher_expected_goals_raise_the_win_chance() -> None:
    low_home, _, _ = outcome_probabilities(1.0, 1.0)
    high_home, _, _ = outcome_probabilities(2.0, 1.0)
    assert high_home > low_home


def test_outcome_probabilities_reject_non_positive_goals() -> None:
    with pytest.raises(ValueError):
        outcome_probabilities(0.0, 1.0)


def test_half_life_means_old_matches_count_half_as_much() -> None:
    constants = Constants(base=1.0, home_advantage=1.0, promoted_attack=1.0,
                          promoted_defence=1.0, n_promoted=0)
    model = TeamStrengthModel(half_life=4, pull=0.0, constants=constants, metric="xg")
    model.start_season([1, 2])
    for day in range(4):  # team 1 creates 3.0 and allows 0.0, four times
        model.update(Match("S1", day, 1, 2, 3, 0, 3.0, 0.0))
    attack, defence = model.rating(1)
    # after H = 4 updates the starting value 1.0 keeps half its weight
    assert attack == pytest.approx(3.0 + (1.0 - 3.0) * 0.5)
    assert defence == pytest.approx(0.0 + (1.0 - 0.0) * 0.5)


def test_first_season_everyone_starts_at_the_league_average() -> None:
    constants = Constants(base=1.3, home_advantage=1.1, promoted_attack=1.0,
                          promoted_defence=1.7, n_promoted=3)
    model = TeamStrengthModel(5, 0.2, constants, "xg")
    model.start_season([1, 2])
    assert model.rating(1) == pytest.approx((1.3, 1.3))
    assert model.rating(2) == pytest.approx((1.3, 1.3))


# ------------------------------------------------------------------ strictly before the match


def test_prediction_ignores_the_matches_own_result_and_everything_later() -> None:
    matches = make_league()
    constants = league_constants(matches)
    full, _ = walk_forward(matches, 10, 0.3, constants, "xg")

    shortened, _ = walk_forward(matches[:40], 10, 0.3, constants, "xg")
    for before, after in zip(full[:40], shortened, strict=True):
        assert before.probs == pytest.approx(after.probs)

    altered = list(matches)
    altered[30] = dataclasses.replace(matches[30], home_xg=9.0, away_xg=0.1,
                                      home_goals=7, away_goals=0)
    changed, _ = walk_forward(altered, 10, 0.3, constants, "xg")
    assert changed[30].probs == pytest.approx(full[30].probs)
    for before, after in zip(full[:30], changed[:30], strict=True):
        assert before.probs == pytest.approx(after.probs)


def test_matches_with_the_same_kickoff_do_not_inform_each_other() -> None:
    base = make_league(rounds=2)
    kickoff = base[-1].date_unix + DAY
    first = Match("S1", kickoff, 1, 2, 3, 0, 3.0, 0.2)
    second = Match("S1", kickoff, 1, 3, 0, 0, 0.1, 0.1)  # same team 1, same moment
    constants = league_constants(base)
    with_first, _ = walk_forward(base + [first, second], 10, 0.3, constants, "xg")
    without_first, _ = walk_forward(base + [second], 10, 0.3, constants, "xg")
    assert with_first[-1].probs == pytest.approx(without_first[-1].probs)


def test_seasons_split_by_another_season_are_rejected() -> None:
    a = make_league("S1", rounds=1, start=1_600_000_000)
    b = make_league("S2", rounds=1, start=1_700_000_000)
    c = make_league("S1", rounds=1, start=1_800_000_000)
    constants = league_constants(a)
    with pytest.raises(ValueError):
        walk_forward(a + b + c, 10, 0.3, constants, "xg")


# --------------------------------------------------------------------- season carry-over


@pytest.mark.parametrize("pull", [0.0, 0.5, 1.0])
def test_new_season_pulls_returning_teams_and_places_promoted_teams(pull: float) -> None:
    constants = Constants(base=1.4, home_advantage=1.1, promoted_attack=1.0,
                          promoted_defence=1.8, n_promoted=3)
    model = TeamStrengthModel(5, pull, constants, "xg")
    model.start_season([1, 2])
    model.update(Match("S1", 1, 1, 2, 3, 0, 4.0, 0.2))
    attack, defence = model.rating(1)
    model.start_season([1, 3])  # team 2 relegated, team 3 promoted
    expected = ((1 - pull) * attack + pull * 1.4, (1 - pull) * defence + pull * 1.4)
    assert model.rating(1) == pytest.approx(expected)
    assert model.rating(3) == pytest.approx((1.0, 1.8))
    with pytest.raises(KeyError):
        model.rating(2)


def test_fit_constants_home_advantage_and_base() -> None:
    matches = [Match("S1", i, 1, 2, 2, 1, 2.0, 1.0) for i in range(4)]
    constants = fit_constants(matches, {"S1"}, "xg")
    assert constants.home_advantage == pytest.approx(math.sqrt(2.0))
    assert constants.base == pytest.approx(math.sqrt(2.0))
    assert constants.n_promoted == 0
    assert (constants.promoted_attack, constants.promoted_defence) == (constants.base,) * 2


def test_fit_constants_promoted_start_uses_only_the_promoted_team() -> None:
    matches = [
        Match("S1", 1, 1, 2, 1, 1, 1.5, 1.0),
        Match("S1", 2, 2, 1, 1, 1, 1.5, 1.0),
        Match("S2", 1_000_000, 1, 9, 3, 0, 3.0, 0.5),  # team 9 promoted, away
        Match("S2", 1_000_001, 9, 1, 1, 1, 1.0, 1.0),  # team 9 at home
    ]
    constants = fit_constants(matches, {"S2"}, "xg")
    assert constants.n_promoted == 1
    assert constants.home_advantage == pytest.approx(math.sqrt(2.0 / 0.75))
    assert constants.promoted_attack == pytest.approx(0.714434, abs=1e-4)
    assert constants.promoted_defence == pytest.approx(1.735055, abs=1e-4)


def test_fit_constants_ignores_seasons_outside_the_tuning_set() -> None:
    tuning = make_league("S1", rounds=2, start=1_600_000_000)
    later = [dataclasses.replace(m, season="S2", date_unix=m.date_unix + 100_000_000,
                                 home_xg=50.0, away_xg=50.0) for m in tuning]
    only = fit_constants(tuning, {"S1"}, "xg")
    both = fit_constants(tuning + later, {"S1"}, "xg")
    assert both.base == pytest.approx(only.base)
    assert both.home_advantage == pytest.approx(only.home_advantage)


def test_goals_metric_uses_goals_not_xg() -> None:
    matches = [Match("S1", i, 1, 2, 3, 1, 1.0, 1.0) for i in range(3)]
    constants = fit_constants(matches, {"S1"}, "goals")
    assert constants.home_advantage == pytest.approx(math.sqrt(3.0))


# ------------------------------------------------------------------------ edge cases


def test_empty_inputs() -> None:
    constants = Constants(1.3, 1.1, 1.0, 1.7, 3)
    predictions, _ = walk_forward([], 10, 0.3, constants, "xg")
    assert predictions == []
    assert probability_matrix([]).shape == (0, 3)
    with pytest.raises(ValueError):
        fit_constants([], {"S1"}, "xg")
    with pytest.raises(ValueError):
        log_loss(np.zeros((0, 3)), [])
    with pytest.raises(ValueError):
        class_shares([])
    with pytest.raises(ValueError):
        calibration_bins(np.zeros((0, 3)), [])


def test_a_league_of_two_teams_runs() -> None:
    matches = [Match("S1", i * DAY, 1 + i % 2, 2 - i % 2, 2, 1, 1.8, 0.9) for i in range(10)]
    constants = fit_constants(matches, {"S1"}, "xg")
    predictions, model = walk_forward(matches, 5, 0.3, constants, "xg")
    assert len(predictions) == 10
    assert set(model.strengths()) == {1, 2}


def test_model_rejects_bad_settings() -> None:
    constants = Constants(1.3, 1.1, 1.0, 1.7, 3)
    with pytest.raises(ValueError):
        TeamStrengthModel(0, 0.3, constants, "xg")
    with pytest.raises(ValueError):
        TeamStrengthModel(5, 1.5, constants, "xg")
    with pytest.raises(ValueError):
        TeamStrengthModel(5, 0.3, constants, "shots")  # type: ignore[arg-type]


def test_parse_matches_counts_every_exclusion() -> None:
    good = {"status": "complete", "date_unix": 1_600_000_000, "homeID": 1, "awayID": 2,
            "homeGoalCount": 2, "awayGoalCount": 1, "team_a_xg": 1.7, "team_b_xg": 0.9,
            "odds_ft_1": 2.0, "odds_ft_x": 3.4, "odds_ft_2": 4.0}
    rows = [
        good,
        {**good, "status": "incomplete"},
        {**good, "homeID": None},
        {**good, "team_a_xg": None},
        {**good, "team_a_xg": 0, "team_b_xg": 0},
        {**good, "team_a_xg": -1},
        {**good, "odds_ft_1": 0},
    ]
    matches, report = parse_matches(rows, "2023/24")
    assert len(matches) == 2
    assert matches[0].odds == (2.0, 3.4, 4.0)
    assert matches[1].odds is None
    assert (report.rows, report.not_complete, report.malformed, report.missing_xg) == (7, 1, 1, 3)
    assert (report.kept, report.kept_without_odds) == (2, 1)
    assert report.plus(report).rows == 14


def test_season_label_and_order() -> None:
    assert season_label_from_start(1_565_000_000) == "2019/20"  # 5 August 2019
    assert season_label_from_start(1_599_900_000) == "2020/21"  # 12 September 2020
    matches = [Match("B", 200, 1, 2, 0, 0, 1.0, 1.0), Match("A", 100, 1, 2, 0, 0, 1.0, 1.0),
               Match("B", 150, 1, 2, 0, 0, 1.0, 1.0)]
    assert season_order(matches) == ["A", "B"]


# ------------------------------------------------------------------------------ scores


def test_log_loss_and_brier_on_known_values() -> None:
    probs = [[0.5, 0.3, 0.2], [0.2, 0.3, 0.5]]
    outcomes = [HOME, AWAY]
    assert log_loss(probs, outcomes) == pytest.approx(-math.log(0.5))
    assert brier_score(probs, outcomes) == pytest.approx(0.38)
    assert brier_score([[0.0, 0.0, 1.0]], [HOME]) == pytest.approx(2.0)
    assert brier_score([[1.0, 0.0, 0.0]], [HOME]) == pytest.approx(0.0)


def test_log_loss_stays_finite_when_the_outcome_got_zero_chance() -> None:
    loss = per_match_log_loss([[0.0, 0.5, 0.5]], [HOME])
    assert np.isfinite(loss).all()
    assert loss[0] > 30


def test_scores_reject_bad_shapes() -> None:
    with pytest.raises(ValueError):
        log_loss([[0.5, 0.5]], [0])
    with pytest.raises(ValueError):
        log_loss([[0.2, 0.3, 0.5]], [0, 1])


def test_class_shares() -> None:
    results = [(2, 0), (1, 1), (0, 1), (3, 1)]
    matches = [Match("S1", i, 1, 2, h, a, 1.0, 1.0) for i, (h, a) in enumerate(results)]
    assert class_shares(matches) == pytest.approx((0.5, 0.25, 0.25))
    assert [m.result for m in matches] == [HOME, DRAW, AWAY, HOME]


def test_odds_to_probabilities_removes_the_margin() -> None:
    probs = odds_to_probabilities((1.8, 3.6, 4.5))
    assert probs is not None
    assert sum(probs) == pytest.approx(1.0)
    assert probs == pytest.approx((0.52632, 0.26316, 0.21053), abs=1e-4)
    assert odds_to_probabilities((None, 3.0, 3.0)) is None
    assert odds_to_probabilities((1.0, 3.0, 3.0)) is None
    assert odds_to_probabilities(None) is None


def test_bootstrap_interval() -> None:
    mean, low, high = bootstrap_mean_difference([1, 2, 3], [0, 1, 2], n_boot=200)
    assert (mean, low, high) == pytest.approx((1.0, 1.0, 1.0))
    a = np.linspace(0.5, 1.5, 50)
    b = np.full(50, 1.0)
    mean, low, high = bootstrap_mean_difference(a, b, n_boot=500, seed=3)
    assert low <= mean <= high
    assert bootstrap_mean_difference(a, b, n_boot=500, seed=3) == (mean, low, high)
    with pytest.raises(ValueError):
        bootstrap_mean_difference([], [])
    with pytest.raises(ValueError):
        bootstrap_mean_difference([1.0], [1.0, 2.0])


def test_calibration_bins_keep_every_point_and_the_overall_average() -> None:
    n = 100
    probs = np.tile([0.5, 0.25, 0.25], (n, 1))
    outcomes = np.array([HOME] * 50 + [DRAW] * 25 + [AWAY] * 25)
    bins = calibration_bins(probs, outcomes, n_bins=7)
    assert sum(b.n for b in bins) == 3 * n
    overall_predicted = sum(b.mean_predicted * b.n for b in bins) / (3 * n)
    overall_observed = sum(b.observed * b.n for b in bins) / (3 * n)
    assert overall_predicted == pytest.approx(1 / 3)
    assert overall_observed == pytest.approx(1 / 3)
    for b in bins:
        assert 0 <= b.low <= b.observed <= b.high <= 1
    single = calibration_bins(probs, outcomes, n_bins=1)
    assert len(single) == 1 and single[0].n == 3 * n


def test_home_advantage_by_season() -> None:
    results = [(2, 0), (1, 1), (0, 1), (3, 1)]
    matches = [Match("S1", i, 1, 2, h, a, 1.5, 0.75) for i, (h, a) in enumerate(results)]
    (row,) = home_advantage_by_season(matches)
    assert row["n"] == 4
    assert row["home_goals"] == pytest.approx(1.5)
    assert row["away_goals"] == pytest.approx(0.75)
    assert row["goal_ratio"] == pytest.approx(2.0)
    assert row["xg_ratio"] == pytest.approx(2.0)
    assert (row["home_share"], row["draw_share"], row["away_share"]) == pytest.approx(
        (0.5, 0.25, 0.25)
    )


# ------------------------------------------------------------------------------ tuning


def test_tune_returns_the_best_setting_on_the_grid() -> None:
    matches = make_league(rounds=4)
    constants = league_constants(matches)
    result = tune(matches, constants, "xg", ["S1"], (2.0, 50.0), (0.0, 1.0))
    assert len(result.grid) == 4
    assert result.log_loss == min(loss for _, _, loss in result.grid)
    assert (result.half_life, result.pull) in {(h, k) for h, k, _ in result.grid}
    with pytest.raises(ValueError):
        tune(matches, constants, "xg", ["S9"], (2.0,), (0.0,))
    with pytest.raises(ValueError):
        tune(matches, constants, "xg", ["S1"], (), (0.0,))


def test_tune_never_touches_seasons_after_the_scored_ones() -> None:
    first = make_league("S1", rounds=3, start=1_600_000_000)
    later = [dataclasses.replace(m, season="S2", date_unix=m.date_unix + 100_000_000)
             for m in make_league("S1", rounds=3)]
    constants = league_constants(first)
    alone = tune(first, constants, "xg", ["S1"], (5.0, 20.0), (0.0, 0.5))
    with_later = tune(first + later, constants, "xg", ["S1"], (5.0, 20.0), (0.0, 0.5))
    assert alone.grid == with_later.grid


def test_outcome_array_matches_results() -> None:
    matches = make_league(rounds=1)
    constants = league_constants(matches)
    predictions, _ = walk_forward(matches, 10, 0.3, constants, "xg")
    assert outcome_array(predictions).tolist() == [p.match.result for p in predictions]


def test_blend_mixes_xg_and_goals() -> None:
    from ml.pro.team_rating import blend

    m = Match("S1", 1, 1, 2, 3, 0, 1.0, 0.5)
    (half,) = blend([m], 0.5)
    assert (half.home_xg, half.away_xg) == pytest.approx((2.0, 0.25))
    assert blend([m], 1.0)[0] == m
    assert (blend([m], 0.0)[0].home_xg, blend([m], 0.0)[0].away_xg) == (3, 0)
    with pytest.raises(ValueError):
        blend([m], 1.5)
