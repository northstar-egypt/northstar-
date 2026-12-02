"""Team strength from real match data, and the context a player's numbers come from.

A goal for a weak club against a strong one is not the same as a goal for the champions, and a
forward who takes a big part of a weak team's goals may be doing more than one on the bench of a
strong team. FootyStats gives every league match with both teams' expected goals (xG); from that:

1. **Ratings.** A Poisson model of each team's xG in each match:
   log E[xG of team i against team j] = base + home (if i is at home) + attack_i + weakness_j.
   Fitted with a small ridge penalty (sklearn PoissonRegressor), so a team with few matches is
   pulled towards average. Expected goals rather than goals, because goals are mostly chance
   over a few matches; the evaluation runs both.
2. **Match chances.** Two independent Poisson goal counts give home win, draw and away win.
3. **Player context.** For a player's season with a club: share of the club's league minutes,
   and share of the club's goals they scored or set up.

Graded on real outcomes by ml/run_context_eval.py (no simulation): ratings from the first half of
each season predict the second half's results, against base rates and the bookmakers.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timezone

MAX_GOALS = 10


def completed(matches: list[dict]) -> list[dict]:
    """Played matches with both teams' xG known, oldest first."""
    out = [m for m in matches if m.get("status") == "complete"
           and (m.get("team_a_xg") or -1) >= 0 and (m.get("team_b_xg") or -1) >= 0]
    return sorted(out, key=lambda m: m["date_unix"])


def match_day(m: dict) -> date:
    return datetime.fromtimestamp(m["date_unix"], tz=timezone.utc).date()


@dataclass
class Ratings:
    base: float
    home: float
    attack: dict[int, float]
    weakness: dict[int, float]

    def expected(self, home_id: int, away_id: int) -> tuple[float, float]:
        a, w = self.attack, self.weakness
        lh = math.exp(self.base + self.home + a.get(home_id, 0.0) + w.get(away_id, 0.0))
        la = math.exp(self.base + a.get(away_id, 0.0) + w.get(home_id, 0.0))
        return lh, la

    def strength(self, team_id: int) -> float:
        """Attack minus weakness, on the log scale: 0 is an average team in this league."""
        return self.attack.get(team_id, 0.0) - self.weakness.get(team_id, 0.0)


def fit(matches: list[dict], on: str = "xg", alpha: float = 0.01) -> Ratings:
    """Ratings from completed matches; `on` is "xg" or "goals"."""
    import numpy as np
    from sklearn.linear_model import PoissonRegressor

    teams = sorted({m["homeID"] for m in matches} | {m["awayID"] for m in matches})
    col = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    x, y = [], []
    for m in matches:
        h, a = m["homeID"], m["awayID"]
        yh = m["team_a_xg"] if on == "xg" else m["homeGoalCount"]
        ya = m["team_b_xg"] if on == "xg" else m["awayGoalCount"]
        for att, dfn, home, goals in ((h, a, 1.0, yh), (a, h, 0.0, ya)):
            row = np.zeros(2 * n + 1)
            row[col[att]] = 1.0
            row[n + col[dfn]] = 1.0
            row[2 * n] = home
            x.append(row)
            y.append(goals)
    model = PoissonRegressor(alpha=alpha, max_iter=1000).fit(np.array(x), np.array(y))
    coef = model.coef_
    attack = {t: float(coef[col[t]]) for t in teams}
    weakness = {t: float(coef[n + col[t]]) for t in teams}
    # Centre both so 0 is the league average; the shift moves into the base.
    ma, mw = sum(attack.values()) / n, sum(weakness.values()) / n
    attack = {t: v - ma for t, v in attack.items()}
    weakness = {t: v - mw for t, v in weakness.items()}
    return Ratings(float(model.intercept_) + ma + mw, float(coef[2 * n]), attack, weakness)


def _poisson(lam: float) -> list[float]:
    p = [math.exp(-lam)]
    for k in range(1, MAX_GOALS + 1):
        p.append(p[-1] * lam / k)
    return p


def outcome(lh: float, la: float) -> tuple[float, float, float]:
    """(home win, draw, away win) from two independent Poisson goal counts, renormalised."""
    ph, pa = _poisson(lh), _poisson(la)
    win = sum(ph[i] * pa[j] for i in range(len(ph)) for j in range(len(pa)) if i > j)
    draw = sum(ph[i] * pa[i] for i in range(len(ph)))
    loss = sum(ph[i] * pa[j] for i in range(len(ph)) for j in range(len(pa)) if i < j)
    s = win + draw + loss
    return win / s, draw / s, loss / s


def bookmaker(m: dict) -> tuple[float, float, float] | None:
    """The bookmakers' pre-match chances, with their margin taken out; None if not published."""
    odds = (m.get("odds_ft_1"), m.get("odds_ft_x"), m.get("odds_ft_2"))
    if not all(o and o > 1.0 for o in odds):
        return None
    inv = [1 / o for o in odds]
    return tuple(v / sum(inv) for v in inv)


def result(m: dict) -> int:
    """0 home win, 1 draw, 2 away win."""
    h, a = m["homeGoalCount"], m["awayGoalCount"]
    return 0 if h > a else 1 if h == a else 2


def player_context(player: dict, matches: list[dict]) -> dict | None:
    """Share of the club's league minutes and of its goals, for one FootyStats player season.

    None when the player moved club during the season (a second club id): the shares would mix
    two teams. Goals include penalties on both sides of the share."""
    club = player.get("club_team_id")
    if not club or (player.get("club_team_2_id") or -1) > 0:
        return None
    played = [m for m in matches if m.get("status") == "complete" and club in (m["homeID"], m["awayID"])]
    if not played:
        return None
    team_goals = sum(m["homeGoalCount"] if m["homeID"] == club else m["awayGoalCount"] for m in played)
    minutes = max(0, player.get("minutes_played_overall") or 0)
    involved = max(0, player.get("goals_overall") or 0) + max(0, player.get("assists_overall") or 0)
    return {
        "club_matches": len(played),
        "minutes_share": minutes / (90 * len(played)),
        "goal_share": involved / team_goals if team_goals else None,
    }


MIN_TEAMS = 4


def season_strength(totals: dict[str, dict]) -> dict[str, dict]:
    """Strength from completed season totals, for the app (the database keeps season totals, not
    matches). `totals` is {club: team season metrics} for one league season. Over a full season
    every team meets every other, so the match model's opponent adjustment washes out and its
    ratings reduce to xG for and against per match against the league average (the evaluation
    checks this on real seasons). Clubs without xG are left out; too few clubs gives nothing."""
    rows = {c: (m["xg_for"] / m["matches"], m["xg_against"] / m["matches"]) for c, m in totals.items()
            if m.get("matches") and m.get("xg_for") is not None and m.get("xg_against") is not None
            and m["xg_for"] > 0 and m["xg_against"] > 0}
    if len(rows) < MIN_TEAMS:
        return {}
    mean_f = sum(f for f, _ in rows.values()) / len(rows)
    mean_a = sum(a for _, a in rows.values()) / len(rows)
    score = {c: math.log(f / mean_f) - math.log(a / mean_a) for c, (f, a) in rows.items()}
    order = sorted(score, key=lambda c: -score[c])
    return {c: {"strength": round(score[c], 3), "rank": order.index(c) + 1, "of": len(order),
                "xg_for": round(rows[c][0], 2), "xg_against": round(rows[c][1], 2)} for c in rows}
