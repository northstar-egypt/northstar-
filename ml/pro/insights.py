"""Match insights: short cards on how a team is doing against what was expected of it.

What it is for: after every match, say in one card where a team is clearly better or worse
than expected, and how sure we are, the way a manager would want it said. For example:
"Defence: better than expected. Over the last 5 matches you allowed 4.1 xG; against these
opponents we expected 6.6."

Where the numbers come from
---------------------------
- **Expected** chances for and against come from the walk-forward team rating
  (ml/pro/team_rating.py, half-life 10 matches, no pull between seasons, the settings chosen on
  the tuning seasons in ml/run_team_rating_eval.py). Each match's expectation uses only matches
  played before it, so it knows the opponent's strength and home advantage, nothing later.
- **How sure** is a z score: the gap between what happened and what was expected, divided by
  how big such gaps are by chance. A card is shown at |z| >= 1 ("worth watching") and called
  "clear" at |z| >= 2. These two cut-offs were fixed before any evaluation and are not tuned.
- Whether a card says something about the future is measured, not assumed:
  ml/run_insights_eval.py, results in ml/README.md ("Match insights").

The cards
---------
- defence / attack: chances allowed / created over the last `window` matches against
  expectation. Chance-by-chance noise is the spread of these gaps across the league season.
- finishing: season goals against season xG. A Poisson count around its xG has variance about
  equal to the xG, so z = (goals - xG) / sqrt(xG).
- goals_against: goals conceded against xG allowed (finishing of the opponents, and the
  goalkeeper), the same way.
- points: season points against expected points, where each match's expected points come
  from its own xG (two Poisson goal counts), with the variance of that match's points.
- late_goals: share of goals conceded in the last 15 minutes against the league's share, a
  binomial z; only with at least 8 goals conceded whose minutes are known.

Every card names its sample (matches or goals), and nothing is shown when the data for it is
missing. Pure functions, no database: app/services/insights.py reads the matches.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field

import numpy as np

from ml.pro import team_rating

HALF_LIFE = 10.0
PULL = 0.0
WINDOW = 5
SHOW_Z = 1.0
CLEAR_Z = 2.0
MIN_LATE_GOALS = 8
LATE_MINUTES = 15

# How often a card of each kind was still true afterwards, measured on real Premier League
# matches 2019/20 to 2024/25 (ml/run_insights_eval.py, ml/README.md "Match insights"):
# (carried on, cases) for shown cards and for clear ones. Rerun the evaluation and update these
# together when anything above changes; a card shows its kind's record so it is not oversold.
TRACK_RECORD = {
    "defence": {"worth watching": (139, 250), "clear": (34, 52)},
    "attack": {"worth watching": (128, 236), "clear": (22, 37)},
    "finishing": {"worth watching": (44, 56), "clear": (12, 14)},
    "goals_against": {"worth watching": (30, 44), "clear": (4, 5)},
    "points": {"worth watching": (37, 55), "clear": (8, 11)},
    "late_goals": {"worth watching": (12, 28), "clear": (0, 0)},
}


@dataclass(frozen=True)
class Game:
    """One played match with what the insights need. Team ids are any hashable id."""

    season: str
    kickoff_unix: int
    home: Hashable
    away: Hashable
    home_goals: int
    away_goals: int
    home_xg: float
    away_xg: float
    home_late: int | None = None  # goals the home side scored in the last 15 minutes
    away_late: int | None = None
    ref: Hashable = None  # the caller's id for the match


@dataclass(frozen=True)
class TeamMatch:
    """One match from one team's side, with what was expected of it beforehand."""

    game: Game
    at_home: bool
    opponent: Hashable
    goals_for: int
    goals_against: int
    xg_for: float
    xg_against: float
    expected_for: float
    expected_against: float
    late_against: int | None
    points: int
    expected_points: float
    points_variance: float


@dataclass(frozen=True)
class Card:
    key: str
    verdict: str  # "better" or "worse" than expected
    sureness: str  # "clear" or "worth watching"
    z: float
    actual: float
    expected: float
    sample: int  # matches, or goals for late_goals
    sample_unit: str
    window: str  # "last 5 matches" or "season"
    rank: int | None = None  # 1 = best in the league on this measure, same window
    of: int | None = None
    extra: dict = field(default_factory=dict)

    @property
    def track_record(self) -> tuple[int, int]:
        """(carried on, cases) for cards of this kind and sureness: TRACK_RECORD."""
        return TRACK_RECORD.get(self.key, {}).get(self.sureness, (0, 0))

    @property
    def evidence(self) -> tuple[int, int, str]:
        """(carried on, cases, which cards) behind `past_only`.

        Measurably carrying on means the 95% interval of the carried-on share is above one
        half. A clear card is also a shown card, so when the few clear cases alone cannot tell,
        the record of every shown card of its kind is the evidence."""
        own = (*self.track_record, self.sureness)
        if self.sureness == "clear" and not _measurable(own[0], own[1]):
            shown = TRACK_RECORD.get(self.key, {}).get("worth watching", (0, 0))
            if _measurable(*shown):
                return (*shown, "worth watching")
        return own

    @property
    def past_only(self) -> bool:
        """True when cards like this did not measurably carry on, so the card describes the past."""
        hits, cases, _ = self.evidence
        return not _measurable(hits, cases)


def _measurable(hits: int, cases: int) -> bool:
    return bool(cases) and wilson(hits, cases)[0] > 0.5


@dataclass(frozen=True)
class TeamInsights:
    team: Hashable
    season: str
    matches: list[TeamMatch]  # the season to date, oldest first
    cards: list[Card]


def wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval of a share."""
    if n == 0:
        return float("nan"), float("nan")
    p = hits / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return centre - half, centre + half


# ------------------------------------------------------------------------- expectations


def expectations(games: Sequence[Game], half_life: float = HALF_LIFE,
                 pull: float = PULL) -> dict[int, tuple[float, float]]:
    """Index in `games` -> (expected home xG, expected away xG), each from earlier matches only.

    The league constants (average, home advantage, promoted-team start) are fitted on the
    seasons before the latest one when there are any, otherwise on the only season there is.
    """
    if not games:
        return {}
    matches = [
        team_rating.Match(g.season, g.kickoff_unix, g.home, g.away, g.home_goals, g.away_goals,
                          max(g.home_xg, 0.0), max(g.away_xg, 0.0))
        for g in games
    ]
    order = team_rating.season_order(matches)
    fitted_on = set(order[:-1]) or set(order)
    constants = team_rating.fit_constants(matches, fitted_on, "xg")
    predictions, _ = team_rating.walk_forward(matches, half_life, pull, constants, "xg")
    index = {id(m): i for i, m in enumerate(matches)}
    return {index[id(p.match)]: (p.lambda_home, p.lambda_away) for p in predictions}


def _points_distribution(xg_for: float, xg_against: float) -> tuple[float, float]:
    """Expected points and their variance for a side that created xg_for and allowed xg_against."""
    win, draw, _ = team_rating.outcome_probabilities(max(xg_for, 0.05), max(xg_against, 0.05))
    mean = 3 * win + draw
    return mean, 9 * win + draw - mean * mean


def team_matches(games: Sequence[Game], expected: dict[int, tuple[float, float]],
                 team: Hashable, season: str, as_of: int | None = None) -> list[TeamMatch]:
    """The team's matches in `season` up to `as_of` (unix, inclusive), oldest first."""
    out = []
    for i, g in sorted(enumerate(games), key=lambda item: item[1].kickoff_unix):
        if g.season != season or (as_of is not None and g.kickoff_unix > as_of):
            continue
        if team not in (g.home, g.away) or i not in expected:
            continue
        home = g.home == team
        exp_home, exp_away = expected[i]
        gf, ga = (g.home_goals, g.away_goals) if home else (g.away_goals, g.home_goals)
        xf, xa = (g.home_xg, g.away_xg) if home else (g.away_xg, g.home_xg)
        mean, var = _points_distribution(xf, xa)
        out.append(TeamMatch(
            game=g, at_home=home, opponent=g.away if home else g.home,
            goals_for=gf, goals_against=ga, xg_for=xf, xg_against=xa,
            expected_for=exp_home if home else exp_away,
            expected_against=exp_away if home else exp_home,
            late_against=g.away_late if home else g.home_late,
            points=3 if gf > ga else 1 if gf == ga else 0,
            expected_points=mean, points_variance=var,
        ))
    return out


# ------------------------------------------------------------------------------- cards


def _sureness(z: float) -> str | None:
    if abs(z) >= CLEAR_Z:
        return "clear"
    if abs(z) >= SHOW_Z:
        return "worth watching"
    return None


def _rank(values: dict[Hashable, float], team: Hashable, lower_is_better: bool) -> tuple[int, int]:
    ordered = sorted(values, key=lambda t: values[t] if lower_is_better else -values[t])
    return ordered.index(team) + 1, len(ordered)


def window_gap(rows: Sequence[TeamMatch], side: str) -> float:
    """Sum over the rows of what happened minus what was expected, for 'for' or 'against'."""
    if side == "for":
        return float(sum(r.xg_for - r.expected_for for r in rows))
    return float(sum(r.xg_against - r.expected_against for r in rows))


def chance_noise(by_team: dict[Hashable, list[TeamMatch]], side: str) -> float:
    """Spread (standard deviation) of one match's gap from expectation across the league."""
    gaps = [
        (r.xg_for - r.expected_for) if side == "for" else (r.xg_against - r.expected_against)
        for rows in by_team.values() for r in rows
    ]
    return float(np.std(gaps, ddof=1)) if len(gaps) > 2 else float("nan")


def _chance_card(key: str, by_team: dict, team: Hashable, window: int) -> Card | None:
    side = "for" if key == "attack" else "against"
    rows = by_team[team][-window:]
    noise = chance_noise(by_team, side)
    if len(rows) < window or not math.isfinite(noise) or noise <= 0:
        return None
    gap = window_gap(rows, side)
    z = gap / (noise * math.sqrt(len(rows)))
    sureness = _sureness(z)
    if sureness is None:
        return None
    lower_is_better = side == "against"
    better = (gap < 0) if lower_is_better else (gap > 0)
    gaps = {t: window_gap(r[-window:], side) for t, r in by_team.items() if len(r) >= window}
    rank, of = _rank(gaps, team, lower_is_better)
    actual = sum(r.xg_for if side == "for" else r.xg_against for r in rows)
    expected = sum(r.expected_for if side == "for" else r.expected_against for r in rows)
    return Card(key, "better" if better else "worse", sureness, round(z, 2), round(actual, 2),
                round(expected, 2), len(rows), "matches", f"last {window} matches", rank, of)


def _count_card(key: str, actual: float, expected: float, n: int, higher_is_better: bool,
                rank: tuple[int, int] | None = None, extra: dict | None = None) -> Card | None:
    if expected <= 0 or n == 0:
        return None
    z = (actual - expected) / math.sqrt(expected)
    sureness = _sureness(z)
    if sureness is None:
        return None
    better = (actual > expected) if higher_is_better else (actual < expected)
    return Card(key, "better" if better else "worse", sureness, round(z, 2), round(actual, 2),
                round(expected, 2), n, "matches", "season", *(rank or (None, None)), extra or {})


def _points_card(by_team: dict, team: Hashable) -> Card | None:
    rows = by_team[team]
    if not rows:
        return None
    actual = sum(r.points for r in rows)
    expected = sum(r.expected_points for r in rows)
    variance = sum(r.points_variance for r in rows)
    if variance <= 0:
        return None
    z = (actual - expected) / math.sqrt(variance)
    sureness = _sureness(z)
    if sureness is None:
        return None
    gaps = {t: sum(r.points - r.expected_points for r in rs) for t, rs in by_team.items() if rs}
    rank, of = _rank(gaps, team, lower_is_better=False)
    return Card("points", "better" if actual > expected else "worse", sureness, round(z, 2),
                actual, round(expected, 1), len(rows), "matches", "season", rank, of)


def _late_card(by_team: dict, team: Hashable) -> Card | None:
    def late(rows):
        known = [r for r in rows if r.late_against is not None]
        return sum(r.late_against for r in known), sum(r.goals_against for r in known)

    late_t, conceded_t = late(by_team[team])
    if conceded_t < MIN_LATE_GOALS:
        return None
    league_late, league_conceded = (sum(x) for x in zip(*(late(r) for r in by_team.values())))
    if league_conceded == 0:
        return None
    share = league_late / league_conceded
    expected = conceded_t * share
    spread = math.sqrt(conceded_t * share * (1 - share))
    if spread <= 0:
        return None
    z = (late_t - expected) / spread
    sureness = _sureness(z)
    if sureness is None:
        return None
    return Card("late_goals", "better" if late_t < expected else "worse", sureness, round(z, 2),
                late_t, round(expected, 1), conceded_t, "goals conceded", "season",
                extra={"league_share": round(share, 3), "minutes": LATE_MINUTES})


def league_rows(games: Sequence[Game], expected: dict[int, tuple[float, float]], season: str,
                as_of: int | None = None) -> dict[Hashable, list[TeamMatch]]:
    teams = {t for g in games if g.season == season for t in (g.home, g.away)}
    return {t: team_matches(games, expected, t, season, as_of) for t in teams}


def team_insights(games: Sequence[Game], team: Hashable, season: str | None = None,
                  as_of: int | None = None, window: int = WINDOW,
                  expected: dict[int, tuple[float, float]] | None = None) -> TeamInsights:
    """Every card worth showing for `team` in `season` (default: its latest), clearest first."""
    if season is None:
        played = [g for g in games if team in (g.home, g.away)]
        if not played:
            raise ValueError("the team has no matches")
        season = max(played, key=lambda g: g.kickoff_unix).season
    expected = expectations(games) if expected is None else expected
    by_team = league_rows(games, expected, season, as_of)
    rows = by_team.get(team, [])
    if not rows:
        return TeamInsights(team, season, [], [])

    finishing = {t: sum(r.goals_for - r.xg_for for r in rs) for t, rs in by_team.items() if rs}
    keeping = {t: sum(r.goals_against - r.xg_against for r in rs) for t, rs in by_team.items() if rs}
    cards = [
        _chance_card("defence", by_team, team, window),
        _chance_card("attack", by_team, team, window),
        _count_card("finishing", sum(r.goals_for for r in rows), sum(r.xg_for for r in rows),
                    len(rows), higher_is_better=True, rank=_rank(finishing, team, False)),
        _count_card("goals_against", sum(r.goals_against for r in rows),
                    sum(r.xg_against for r in rows), len(rows), higher_is_better=False,
                    rank=_rank(keeping, team, True)),
        _points_card(by_team, team),
        _late_card(by_team, team),
    ]
    shown = sorted((c for c in cards if c is not None), key=lambda c: -abs(c.z))
    return TeamInsights(team, season, rows, shown)
