"""Reading the next opponent from results alone: the chance of each result, and what stands out.

Made for a league whose scores are the only thing published (decision 0021). A club's attack and
defence are its goals for and against per match, pulled towards the league's average while matches
are few; last season's table, pulled half-way in, is where it starts. The two meet as two
independent Poisson counts, the usual simple model of a score. The settings were chosen before
looking and are not tuned. Graded walk-forward by ml/run_next_match_eval.py: `GRADED`.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from datetime import date

PRIOR_MATCHES = 10  # a club's own matches count as much as its starting point after this many
LEAST_PLAYED = 40  # league matches before any chance is given
LEAST_EACH = 4  # and matches of each of the two clubs
MOST_GOALS = 10

# ml/run_next_match_eval.py on the real league of 2026/27 to 2026-12-24; the screen shows these.
GRADED = {"matches": 80, "right": 0.5, "always_home": 0.35}


@dataclass(frozen=True)
class Result:
    day: date
    home: str
    away: str
    home_goals: int
    away_goals: int

    def side(self, club: str) -> tuple[int, int]:
        """(scored, conceded) for one of its two clubs."""
        return (self.home_goals, self.away_goals) if club == self.home else (self.away_goals, self.home_goals)


@dataclass(frozen=True)
class PastSeason:
    matches: int
    goals_for: int
    goals_against: int


def of_club(results: list[Result], club: str) -> list[Result]:
    """Its matches, newest first."""
    return sorted((r for r in results if club in (r.home, r.away)), key=lambda r: r.day, reverse=True)


def _strength(results: list[Result], past: dict[str, PastSeason], club: str, average: float) -> tuple[float, float]:
    """(attack, defence) against a league average of 1. A lower defence concedes less."""
    attack = defence = 1.0
    if club in past:
        usual = sum(p.goals_for for p in past.values()) / sum(p.matches for p in past.values())
        attack = (1 + past[club].goals_for / past[club].matches / usual) / 2
        defence = (1 + past[club].goals_against / past[club].matches / usual) / 2
    sides = [r.side(club) for r in of_club(results, club)]
    weight = len(sides) + PRIOR_MATCHES
    return ((sum(s for s, _ in sides) / average + PRIOR_MATCHES * attack) / weight,
            (sum(c for _, c in sides) / average + PRIOR_MATCHES * defence) / weight)


def chances(results: list[Result], past: dict[str, PastSeason], home: str, away: str) -> tuple[float, float, float] | None:
    """(home win, draw, away win) from the results so far, or None when there are too few."""
    if len(results) < LEAST_PLAYED or min(len(of_club(results, c)) for c in (home, away)) < LEAST_EACH:
        return None
    at_home = sum(r.home_goals for r in results) / len(results)
    away_from_home = sum(r.away_goals for r in results) / len(results)
    average = (at_home + away_from_home) / 2
    if not at_home or not away_from_home:
        return None
    (home_attack, home_defence), (away_attack, away_defence) = (_strength(results, past, c, average) for c in (home, away))

    def goals(expected: float) -> list[float]:
        return [math.exp(-expected) * expected**k / math.factorial(k) for k in range(MOST_GOALS + 1)]

    h, a = goals(at_home * home_attack * away_defence), goals(away_from_home * away_attack * home_defence)
    win = sum(p * q for i, p in enumerate(h) for j, q in enumerate(a) if i > j)
    draw = sum(p * q for p, q in zip(h, a, strict=True))
    lost = sum(p * q for i, p in enumerate(h) for j, q in enumerate(a) if i < j)
    total = win + draw + lost
    return win / total, draw / total, lost / total


@dataclass(frozen=True)
class Fact:
    """One thing that stands out about the opponent: `n` of `of`, or a run of `n`."""

    key: str
    good: bool  # for whoever plays them
    n: int
    of: int | None = None


OFTEN = 0.4  # of their matches
RUNS = (("winning", 3, False, lambda s, c: s > c), ("losing", 3, True, lambda s, c: s < c),
        ("unbeaten", 4, False, lambda s, c: s >= c), ("winless", 4, True, lambda s, c: s <= c))


def facts(results: list[Result], club: str) -> list[Fact]:
    """Runs they are on, and how often they fail to score or keep the other side out."""
    sides = [r.side(club) for r in of_club(results, club)]
    out: list[Fact] = []
    for good in (True, False):
        runs = [Fact(key, good, next((i for i, s in enumerate(sides) if not holds(*s)), len(sides)))
                for key, least, for_you, holds in RUNS if for_you == good]
        long_enough = [f for f in runs if f.n >= next(r[1] for r in RUNS if r[0] == f.key)]
        # The longer run says more. On a tie the first in RUNS, which says more about each match.
        if long_enough:
            out.append(max(long_enough, key=lambda f: f.n))
    if len(out) == 2:  # a row of draws is both unbeaten and without a win: only the longer is told
        out = [max(out, key=lambda f: f.n)]
    if len(sides) >= LEAST_EACH:
        for key, good, n in (("no_goal", True, sum(s == 0 for s, _ in sides)), ("clean_sheet", False, sum(c == 0 for _, c in sides))):
            if n >= OFTEN * len(sides):
                out.append(Fact(key, good, n, len(sides)))
    return out


def shared(results: list[Result], one: str, other: str) -> list[tuple[str, list[Result], list[Result]]]:
    """Clubs both have played: (club, the first's matches against it, the second's), newest first."""
    met: dict[str, dict[str, list[Result]]] = {}
    for who in (one, other):
        for r in of_club(results, who):
            against = r.away if r.home == who else r.home
            if against not in (one, other):
                met.setdefault(against, {}).setdefault(who, []).append(r)
    both = [(k, v[one], v[other]) for k, v in met.items() if len(v) == 2]
    return sorted(both, key=lambda b: max(b[1][0].day, b[2][0].day), reverse=True)


def outcome(r: Result) -> int:
    """0 home win, 1 draw, 2 away win."""
    return 0 if r.home_goals > r.away_goals else 1 if r.home_goals == r.away_goals else 2


def walk_forward(results: list[Result], past: dict[str, PastSeason]) -> dict:
    """Every match forecast from the days before it, against the simple guesses."""
    rows = []
    for r in sorted(results, key=lambda r: r.day):
        before = [x for x in results if x.day < r.day]
        p = chances(before, past, r.home, r.away)
        if p is None:
            continue
        seen = Counter(map(outcome, before))
        usual = [(seen[k] + 1) / (len(before) + 3) for k in range(3)]
        rows.append((p, usual, outcome(r)))
    n = len(rows)
    if not n:
        return {"matches": 0}
    gains = [math.log(p[o]) - math.log(1 / 3) for p, _, o in rows]
    mean = sum(gains) / n
    return {
        "matches": n,
        "right": sum(max(range(3), key=p.__getitem__) == o for p, _, o in rows) / n,
        "always_home": sum(o == 0 for *_, o in rows) / n,
        "log_loss": -sum(math.log(p[o]) for p, _, o in rows) / n,
        "log_loss_even": math.log(3),
        "log_loss_usual": -sum(math.log(u[o]) for _, u, o in rows) / n,
        "gain_over_even": mean,
        "gain_error": math.sqrt(sum((g - mean) ** 2 for g in gains) / n / n),
    }
