"""Team rating built from chances created and allowed (xG), updated match by match.

Not the same as ml/pro/team_strength.py, which fits one rating per half season for team gap
analysis. This one walks through a league in time order and says, before every match, what
each side was expected to create and allow. Match insights (ml/pro/insights.py) compare what
happened with that expectation.

What it is for: give every team a rating of how good it is at any point in a season,
built from expected goals (xG) instead of results, and turn two ratings into the
chances of a home win, a draw and an away win. Every match is a test, so the rating
can be graded honestly with log loss and Brier score.

Where it is evaluated: ml/run_team_rating_eval.py (FootyStats Premier League,
2018/19 to 2024/25). Unit tests: ml/tests/test_team_rating.py.

The method in plain English
---------------------------
1. Venue adjustment. Home teams create more chances than away teams. We estimate one
   home advantage number (gamma) from the tuning seasons and remove it from every
   match, so each team's numbers describe play on a neutral pitch.
2. Rating. Each team has an attack (xG it creates per match) and a defence (xG it
   allows per match). Both are a weighted average of the team's previous matches in
   which recent matches count more: a match H matches ago counts half as much as the
   latest one (H is the half-life). Implemented as an exponentially weighted moving
   average, so each new match moves the rating by alpha = 1 - 0.5 ** (1 / H) of the
   gap. A match's own xG is only used after the match has been predicted.
3. Prediction. Home expected goals = gamma * attack(home) * defence(away) / base,
   away expected goals = attack(away) * defence(home) / (base * gamma), where base is
   the league average on a neutral pitch. The chances of a home win, draw and away
   win come from two independent Poisson distributions (goals 0 to 10).
4. New season. A team that played last season keeps its rating pulled towards the
   league average by a factor k (k = 0 keeps it, k = 1 resets it to the average).
   A team that did not play last season (promoted, or back after an absence) starts
   at the average rating promoted teams had in the tuning seasons.
5. Strictly before the match. Matches are processed in time order. All matches that
   kick off at the same moment are predicted first and only then used to update the
   ratings. The first season in the data is the warm-up: everyone starts at average.

The same code runs on goals instead of xG (metric="goals"), which is the baseline
that shows whether using chances helps.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Literal

import numpy as np

Metric = Literal["xg", "goals"]

MAX_GOALS = 10
LAMBDA_MIN = 0.05
LAMBDA_MAX = 8.0
PROB_FLOOR = 1e-15
HOME, DRAW, AWAY = 0, 1, 2

_GOAL_COUNTS = np.arange(MAX_GOALS + 1)
_LOG_FACTORIALS = np.array([math.lgamma(k + 1) for k in range(MAX_GOALS + 1)])


# --------------------------------------------------------------------------- data


@dataclass(frozen=True)
class Match:
    """One completed match with the fields this model needs."""

    season: str
    date_unix: int
    home_id: int
    away_id: int
    home_goals: int
    away_goals: int
    home_xg: float
    away_xg: float
    odds: tuple[float, float, float] | None = None  # decimal odds: home, draw, away

    @property
    def result(self) -> int:
        """0 for a home win, 1 for a draw, 2 for an away win."""
        if self.home_goals > self.away_goals:
            return HOME
        if self.home_goals == self.away_goals:
            return DRAW
        return AWAY


@dataclass(frozen=True)
class ParseReport:
    """How many rows were read and why some were left out. Always report these."""

    rows: int = 0
    not_complete: int = 0
    malformed: int = 0
    missing_xg: int = 0
    kept: int = 0
    kept_without_odds: int = 0

    def plus(self, other: ParseReport) -> ParseReport:
        """Sum two reports (one per season file)."""
        return ParseReport(
            self.rows + other.rows,
            self.not_complete + other.not_complete,
            self.malformed + other.malformed,
            self.missing_xg + other.missing_xg,
            self.kept + other.kept,
            self.kept_without_odds + other.kept_without_odds,
        )


def _number(value: Any) -> float | None:
    """A finite float, or None when the value is missing or not a number."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def parse_matches(
    rows: Iterable[Mapping[str, Any]], season: str
) -> tuple[list[Match], ParseReport]:
    """Turn FootyStats match rows into Match objects.

    Only rows with status "complete" are used. A row is left out (and counted) when a
    needed field is missing, or when its xG is missing: not a number, negative, or
    zero for both teams (the source's way of saying "not computed"). Odds that are
    missing or not above 1.0 leave the match in, with odds set to None.
    """
    matches: list[Match] = []
    n_rows = not_complete = malformed = missing_xg = without_odds = 0
    for row in rows:
        n_rows += 1
        if row.get("status") != "complete":
            not_complete += 1
            continue
        numbers = [
            _number(row.get(key))
            for key in ("date_unix", "homeID", "awayID", "homeGoalCount", "awayGoalCount")
        ]
        if any(value is None for value in numbers):
            malformed += 1
            continue
        date_unix, home_id, away_id, home_goals, away_goals = (
            int(value) for value in numbers if value is not None
        )
        home_xg = _number(row.get("team_a_xg"))
        away_xg = _number(row.get("team_b_xg"))
        if (
            home_xg is None
            or away_xg is None
            or home_xg < 0
            or away_xg < 0
            or (home_xg == 0 and away_xg == 0)
        ):
            missing_xg += 1
            continue
        raw_odds = [_number(row.get(key)) for key in ("odds_ft_1", "odds_ft_x", "odds_ft_2")]
        odds: tuple[float, float, float] | None = None
        if all(value is not None and value > 1.0 for value in raw_odds):
            odds = (float(raw_odds[0]), float(raw_odds[1]), float(raw_odds[2]))  # type: ignore[arg-type]
        else:
            without_odds += 1
        matches.append(
            Match(season, date_unix, home_id, away_id, home_goals, away_goals,
                  home_xg, away_xg, odds)
        )
    report = ParseReport(n_rows, not_complete, malformed, missing_xg, len(matches), without_odds)
    return matches, report


def blend(matches: Sequence[Match], xg_weight: float) -> list[Match]:
    """Matches whose "xG" is xg_weight * xG + (1 - xg_weight) * goals, to rate on with metric "xg".

    xG measures the chances a team makes and allows; goals also carry finishing and goalkeeping,
    which partly persist. A blend uses both (ml/README.md, "Team rating, match by match")."""
    if not 0.0 <= xg_weight <= 1.0:
        raise ValueError("xg_weight must be between 0 and 1")
    return [
        replace(m, home_xg=xg_weight * m.home_xg + (1 - xg_weight) * m.home_goals,
                away_xg=xg_weight * m.away_xg + (1 - xg_weight) * m.away_goals)
        for m in matches
    ]


def season_label_from_start(first_kickoff_unix: int) -> str:
    """Season label such as "2023/24" from the EARLIEST kickoff of that season.

    Only valid for the first match of a season (August or September). Do not call it
    on later matches: the 2019/20 season ended in July 2020.
    """
    moment = datetime.fromtimestamp(first_kickoff_unix, tz=timezone.utc)
    start = moment.year if moment.month >= 7 else moment.year - 1
    return f"{start}/{(start + 1) % 100:02d}"


def season_order(matches: Sequence[Match]) -> list[str]:
    """Season labels in the order they were played (by earliest kickoff)."""
    first: dict[str, int] = {}
    for match in matches:
        if match.season not in first or match.date_unix < first[match.season]:
            first[match.season] = match.date_unix
    return sorted(first, key=first.__getitem__)


# ----------------------------------------------------------------------- constants


@dataclass(frozen=True)
class Constants:
    """Numbers fitted once on the tuning seasons and then frozen."""

    base: float  # league average per team per match on a neutral pitch
    home_advantage: float  # gamma: multiplier on home expected goals
    promoted_attack: float  # starting attack of a team new to the league
    promoted_defence: float  # starting defence of a team new to the league
    n_promoted: int  # how many promoted teams the two numbers above came from


def _pair(match: Match, metric: Metric) -> tuple[float, float]:
    """(home value, away value) of the chosen metric for one match."""
    if metric == "xg":
        return match.home_xg, match.away_xg
    return float(match.home_goals), float(match.away_goals)


def _neutral_pair(
    match: Match, metric: Metric, gamma: float, for_home_team: bool
) -> tuple[float, float]:
    """(created, allowed) for one team in a match, with home advantage removed."""
    home_value, away_value = _pair(match, metric)
    if for_home_team:
        return home_value / gamma, away_value * gamma
    return away_value * gamma, home_value / gamma


def fit_constants(
    matches: Sequence[Match], tuning_seasons: Iterable[str], metric: Metric
) -> Constants:
    """Fit home advantage, league average and the promoted-team start on tuning seasons.

    `matches` may include earlier seasons (the warm-up), which are needed only to know
    who was promoted. Nothing from seasons outside `tuning_seasons` enters a number.
    Promoted teams are the teams of a tuning season that did not play the season
    before; their start is the mean of their neutral xG created and allowed over that
    first season, averaged across those teams. With no promoted team the league
    average is used.
    """
    tuning_set = set(tuning_seasons)
    tuning = [m for m in matches if m.season in tuning_set]
    if not tuning:
        raise ValueError("no matches in the tuning seasons")
    mean_home = float(np.mean([_pair(m, metric)[0] for m in tuning]))
    mean_away = float(np.mean([_pair(m, metric)[1] for m in tuning]))
    if mean_home <= 0 or mean_away <= 0:
        raise ValueError("home and away averages must be positive")
    gamma = math.sqrt(mean_home / mean_away)
    base = math.sqrt(mean_home * mean_away)

    order = season_order(matches)
    by_season: dict[str, list[Match]] = {season: [] for season in order}
    for match in matches:
        by_season[match.season].append(match)
    teams = {
        season: {t for m in games for t in (m.home_id, m.away_id)}
        for season, games in by_season.items()
    }
    created_means: list[float] = []
    allowed_means: list[float] = []
    for index, season in enumerate(order):
        if season not in tuning_set or index == 0:
            continue
        for team in sorted(teams[season] - teams[order[index - 1]]):
            created: list[float] = []
            allowed: list[float] = []
            for match in by_season[season]:
                if match.home_id == team:
                    made, conceded = _neutral_pair(match, metric, gamma, True)
                elif match.away_id == team:
                    made, conceded = _neutral_pair(match, metric, gamma, False)
                else:
                    continue
                created.append(made)
                allowed.append(conceded)
            created_means.append(float(np.mean(created)))
            allowed_means.append(float(np.mean(allowed)))
    if created_means:
        return Constants(base, gamma, float(np.mean(created_means)),
                         float(np.mean(allowed_means)), len(created_means))
    return Constants(base, gamma, base, base, 0)


# ---------------------------------------------------------------------------- model


def outcome_probabilities(lambda_home: float, lambda_away: float) -> tuple[float, float, float]:
    """Chances of (home win, draw, away win) from two independent Poisson goal counts.

    Goals 0 to 10 are used and the grid is rescaled to add up to 1.
    """
    if lambda_home <= 0 or lambda_away <= 0:
        raise ValueError("expected goals must be positive")
    home = np.exp(-lambda_home + _GOAL_COUNTS * math.log(lambda_home) - _LOG_FACTORIALS)
    away = np.exp(-lambda_away + _GOAL_COUNTS * math.log(lambda_away) - _LOG_FACTORIALS)
    grid = np.outer(home, away)
    grid /= grid.sum()
    return (
        float(np.tril(grid, -1).sum()),  # rows are home goals: row > column is a home win
        float(np.trace(grid)),
        float(np.triu(grid, 1).sum()),
    )


class TeamStrengthModel:
    """Attack and defence ratings that update match by match.

    half_life: matches after which a match counts half as much (H, must be > 0).
    pull: how far a returning team is pulled to the league average between seasons,
        from 0 (keep the rating) to 1 (reset it).
    """

    def __init__(
        self, half_life: float, pull: float, constants: Constants, metric: Metric
    ) -> None:
        if half_life <= 0:
            raise ValueError("half_life must be positive")
        if not 0.0 <= pull <= 1.0:
            raise ValueError("pull must be between 0 and 1")
        if metric not in ("xg", "goals"):
            raise ValueError("metric must be 'xg' or 'goals'")
        self.half_life = half_life
        self.pull = pull
        self.constants = constants
        self.metric: Metric = metric
        self._alpha = 1.0 - 0.5 ** (1.0 / half_life)
        self._ratings: dict[int, list[float]] = {}
        self._last_season_teams: set[int] = set()
        self._started = False

    def start_season(self, teams: Iterable[int]) -> None:
        """Set ratings for a new season's teams (see the module docstring, point 4)."""
        c = self.constants
        new: dict[int, list[float]] = {}
        for team in set(teams):
            if team in self._last_season_teams and team in self._ratings:
                attack, defence = self._ratings[team]
                new[team] = [
                    (1.0 - self.pull) * attack + self.pull * c.base,
                    (1.0 - self.pull) * defence + self.pull * c.base,
                ]
            elif not self._started:
                new[team] = [c.base, c.base]
            else:
                new[team] = [c.promoted_attack, c.promoted_defence]
        self._ratings = new
        self._last_season_teams = set(new)
        self._started = True

    def rating(self, team: int) -> tuple[float, float]:
        """(attack, defence) of a team now. Raises KeyError for a team not in the season."""
        attack, defence = self._ratings[team]
        return attack, defence

    def strength(self, team: int) -> float:
        """Attack minus defence: expected neutral-pitch goal difference against an average team."""
        attack, defence = self._ratings[team]
        return attack - defence

    def strengths(self) -> dict[int, float]:
        """Strength of every team in the current season."""
        return {team: self.strength(team) for team in self._ratings}

    def expected_goals(self, home_id: int, away_id: int) -> tuple[float, float]:
        """Expected goals (home, away) for a match between two rated teams."""
        attack_home, defence_home = self._ratings[home_id]
        attack_away, defence_away = self._ratings[away_id]
        c = self.constants
        lam_home = c.home_advantage * attack_home * defence_away / c.base
        lam_away = attack_away * defence_home / (c.base * c.home_advantage)
        return (
            min(max(lam_home, LAMBDA_MIN), LAMBDA_MAX),
            min(max(lam_away, LAMBDA_MIN), LAMBDA_MAX),
        )

    def update(self, match: Match) -> None:
        """Learn from a finished match. Call only after it has been predicted."""
        gamma = self.constants.home_advantage
        for team, is_home in ((match.home_id, True), (match.away_id, False)):
            created, allowed = _neutral_pair(match, self.metric, gamma, is_home)
            rating = self._ratings[team]
            rating[0] += self._alpha * (created - rating[0])
            rating[1] += self._alpha * (allowed - rating[1])


@dataclass(frozen=True)
class Prediction:
    """What the model said about one match before it was played."""

    match: Match
    lambda_home: float
    lambda_away: float
    probs: tuple[float, float, float]


def walk_forward(
    matches: Sequence[Match],
    half_life: float,
    pull: float,
    constants: Constants,
    metric: Metric,
) -> tuple[list[Prediction], TeamStrengthModel]:
    """Predict every match using only earlier matches, then learn from it.

    Returns the predictions in time order and the model as it stands at the end.
    Raises ValueError if the matches of one season are split by another season.
    """
    ordered = sorted(matches, key=lambda m: m.date_unix)
    model = TeamStrengthModel(half_life, pull, constants, metric)
    teams_by_season: dict[str, set[int]] = {}
    for match in ordered:
        teams_by_season.setdefault(match.season, set()).update((match.home_id, match.away_id))

    predictions: list[Prediction] = []
    seen: set[str] = set()
    current: str | None = None
    start = 0
    while start < len(ordered):
        end = start
        while end < len(ordered) and ordered[end].date_unix == ordered[start].date_unix:
            end += 1
        group = ordered[start:end]
        for match in group:
            if match.season != current:
                if match.season in seen:
                    raise ValueError(f"season {match.season} is not contiguous in time")
                model.start_season(teams_by_season[match.season])
                seen.add(match.season)
                current = match.season
        for match in group:  # predict everything that kicks off now ...
            lam_home, lam_away = model.expected_goals(match.home_id, match.away_id)
            predictions.append(
                Prediction(match, lam_home, lam_away, outcome_probabilities(lam_home, lam_away))
            )
        for match in group:  # ... and only then learn from it
            model.update(match)
        start = end
    return predictions, model


def probability_matrix(predictions: Sequence[Prediction]) -> np.ndarray:
    """Predicted (home, draw, away) chances as an n by 3 array."""
    return np.array([p.probs for p in predictions], dtype=float).reshape(-1, 3)


def outcome_array(predictions: Sequence[Prediction]) -> np.ndarray:
    """What happened (0 home, 1 draw, 2 away) for each prediction."""
    return np.array([p.match.result for p in predictions], dtype=int)


# ----------------------------------------------------------------------- scoring


def _validated(probs: Any, outcomes: Any) -> tuple[np.ndarray, np.ndarray]:
    p = np.asarray(probs, dtype=float)
    y = np.asarray(outcomes, dtype=int)
    if p.ndim != 2 or p.shape[1] != 3 or p.shape[0] != y.shape[0]:
        raise ValueError("probs must be n by 3 and outcomes length n")
    if p.shape[0] == 0:
        raise ValueError("no matches to score")
    return p, y


def per_match_log_loss(probs: Any, outcomes: Any) -> np.ndarray:
    """Minus the log of the chance given to what happened, for each match."""
    p, y = _validated(probs, outcomes)
    return -np.log(np.maximum(p[np.arange(len(y)), y], PROB_FLOOR))


def per_match_brier(probs: Any, outcomes: Any) -> np.ndarray:
    """Multiclass Brier score per match: sum over the three outcomes of (chance - happened)^2.

    Ranges from 0 (perfect) to 2 (all the chance on the wrong outcome).
    """
    p, y = _validated(probs, outcomes)
    happened = np.zeros_like(p)
    happened[np.arange(len(y)), y] = 1.0
    return ((p - happened) ** 2).sum(axis=1)


def log_loss(probs: Any, outcomes: Any) -> float:
    """Mean log loss (the main score, lower is better)."""
    return float(per_match_log_loss(probs, outcomes).mean())


def brier_score(probs: Any, outcomes: Any) -> float:
    """Mean multiclass Brier score (lower is better)."""
    return float(per_match_brier(probs, outcomes).mean())


def class_shares(matches: Sequence[Match]) -> tuple[float, float, float]:
    """Share of home wins, draws and away wins: the no-skill baseline."""
    if not matches:
        raise ValueError("no matches")
    counts = np.bincount([m.result for m in matches], minlength=3).astype(float)
    shares = counts / counts.sum()
    return float(shares[0]), float(shares[1]), float(shares[2])


def odds_to_probabilities(
    odds: Sequence[float | None] | None,
) -> tuple[float, float, float] | None:
    """Bookmaker probabilities: each 1/odds divided by their sum (removes the margin).

    Returns None when odds are missing or not above 1.0.
    """
    if odds is None or len(odds) != 3:
        return None
    if any(value is None or value <= 1.0 for value in odds):
        return None
    inverse = [1.0 / float(value) for value in odds]  # type: ignore[arg-type]
    total = sum(inverse)
    return inverse[0] / total, inverse[1] / total, inverse[2] / total


def bootstrap_mean_difference(
    a: Sequence[float], b: Sequence[float], n_boot: int = 10_000, seed: int = 0,
    level: float = 0.95,
) -> tuple[float, float, float]:
    """Mean of (a - b) with a percentile interval, resampling matches with replacement."""
    x = np.asarray(a, dtype=float)
    z = np.asarray(b, dtype=float)
    if x.shape != z.shape or x.ndim != 1:
        raise ValueError("a and b must be one-dimensional and the same length")
    if x.size == 0:
        raise ValueError("nothing to resample")
    diff = x - z
    rng = np.random.default_rng(seed)
    means = diff[rng.integers(0, diff.size, size=(n_boot, diff.size))].mean(axis=1)
    tail = (1.0 - level) / 2.0
    low, high = np.quantile(means, [tail, 1.0 - tail])
    return float(diff.mean()), float(low), float(high)


@dataclass(frozen=True)
class CalibrationBin:
    """One bin of a calibration curve."""

    mean_predicted: float
    observed: float
    n: int
    low: float  # 95% Wilson interval on the observed frequency
    high: float


def _wilson(successes: float, n: int, z: float = 1.96) -> tuple[float, float]:
    p = successes / n
    denominator = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def calibration_bins(probs: Any, outcomes: Any, n_bins: int = 10) -> list[CalibrationBin]:
    """Predicted chance against how often it happened.

    The three outcome chances of every match are pooled (3 points per match) and cut
    into bins holding equal numbers of points.
    """
    p, y = _validated(probs, outcomes)
    happened = np.zeros_like(p)
    happened[np.arange(len(y)), y] = 1.0
    flat_p = p.ravel()
    flat_hit = happened.ravel()
    order = np.argsort(flat_p, kind="stable")
    bins: list[CalibrationBin] = []
    for chunk in np.array_split(order, min(n_bins, flat_p.size)):
        hits = float(flat_hit[chunk].sum())
        low, high = _wilson(hits, chunk.size)
        bins.append(CalibrationBin(float(flat_p[chunk].mean()), hits / chunk.size,
                                   int(chunk.size), low, high))
    return bins


def home_advantage_by_season(matches: Sequence[Match]) -> list[dict[str, Any]]:
    """Per season: matches, mean goals and xG for home and away, and result shares."""
    rows: list[dict[str, Any]] = []
    for season in season_order(matches):
        games = [m for m in matches if m.season == season]
        home_goals = float(np.mean([m.home_goals for m in games]))
        away_goals = float(np.mean([m.away_goals for m in games]))
        home_xg = float(np.mean([m.home_xg for m in games]))
        away_xg = float(np.mean([m.away_xg for m in games]))
        home_share, draw_share, away_share = class_shares(games)
        rows.append({
            "season": season,
            "n": len(games),
            "home_goals": home_goals,
            "away_goals": away_goals,
            "goal_ratio": home_goals / away_goals if away_goals > 0 else float("nan"),
            "xg_ratio": home_xg / away_xg if away_xg > 0 else float("nan"),
            "home_share": home_share,
            "draw_share": draw_share,
            "away_share": away_share,
        })
    return rows


# ---------------------------------------------------------------------------- tuning


@dataclass(frozen=True)
class TuningResult:
    """Best settings found on the tuning seasons, and every setting tried."""

    half_life: float
    pull: float
    log_loss: float
    grid: list[tuple[float, float, float]] = field(default_factory=list)  # (H, k, loss)


def tune(
    matches: Sequence[Match],
    constants: Constants,
    metric: Metric,
    scored_seasons: Iterable[str],
    half_life_grid: Sequence[float],
    pull_grid: Sequence[float],
) -> TuningResult:
    """Pick the half-life H and pull k with the lowest log loss on `scored_seasons`.

    Seasons before the scored ones are the warm-up (used to build ratings, not scored).
    Seasons after the last scored season are never touched.
    """
    if not half_life_grid or not pull_grid:
        raise ValueError("both grids need at least one value")
    order = season_order(matches)
    scored = set(scored_seasons)
    unknown = scored - set(order)
    if unknown:
        raise ValueError(f"seasons not in the data: {sorted(unknown)}")
    allowed = set(order[: max(order.index(s) for s in scored) + 1])
    usable = [m for m in matches if m.season in allowed]
    grid: list[tuple[float, float, float]] = []
    for half_life in half_life_grid:
        for pull in pull_grid:
            predictions, _ = walk_forward(usable, half_life, pull, constants, metric)
            chosen = [p for p in predictions if p.match.season in scored]
            loss = log_loss(probability_matrix(chosen), outcome_array(chosen))
            grid.append((float(half_life), float(pull), loss))
    best = min(grid, key=lambda row: row[2])
    return TuningResult(best[0], best[1], best[2], grid)
