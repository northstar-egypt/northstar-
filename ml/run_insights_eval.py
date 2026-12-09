"""Do match insight cards (ml/pro/insights.py) say anything about the matches that follow?

What it is for: a card such as "defence better than expected over the last 5 matches" is only
useful to a coach if it tends to carry on. This measures, on real FootyStats Premier League
matches, how often each kind of card is still true afterwards.

Written down BEFORE the first run
---------------------------------
- Cut-offs are the ones in insights.py, fixed before this ran: a card shows at |z| >= 1 and is
  "clear" at |z| >= 2. Nothing here is tuned.
- Defence and attack (5-match cards): each team season is cut into back-to-back windows of 5
  matches (1-5, 6-10, ... 31-35). A card in one window "carried on" when the next window's gap
  from expectation has the same sign. With no information, that happens about half the time.
- Finishing, goals against, points, late goals (season cards): the card as it stands after 19
  matches, checked against matches 20 to 38.
- Seasons scored: 2019/20 to 2024/25 (2018/19 only builds the ratings). The rating's settings
  were tuned on 2019/20 to 2022/23 for a different target (match results), so the held-out
  seasons 2023/24 and 2024/25 are also shown on their own.
- Expectation: a card that carries on clearly more than half the time is a signal; one near
  half is a description of the past only, and the card must say so.

How to reproduce:
    python -m ml.run_insights_eval --cache-dir D:/northstar-data/footystats
The cache is outside the repository; nothing is written to the repository.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from data.pipelines.footystats import transform
from ml.pro import insights as ins

SEASONS = {1625: "2018/19", 2012: "2019/20", 4759: "2020/21", 6135: "2021/22", 7704: "2022/23",
           9660: "2023/24", 12325: "2024/25"}  # Premier League only
SCORED = ("2019/20", "2020/21", "2021/22", "2022/23", "2023/24", "2024/25")
HELD_OUT = ("2023/24", "2024/25")
HALF = 19


def load_games(cache_dir: Path) -> list[ins.Game]:
    games = []
    for season_id, label in SEASONS.items():
        path = cache_dir / str(season_id) / "matches.json"
        rows, problems = transform.team_matches(json.loads(path.read_text(encoding="utf-8"))["data"])
        if problems:
            print(f"{label}: {len(problems)} matches set aside", file=sys.stderr)
        for r in rows:
            h, a = r["home"], r["away"]
            games.append(ins.Game(label, r["kickoff_unix"], r["home_id"], r["away_id"], h["goals"],
                                  a["goals"], h["xg"], a["xg"], h.get("goals_last_15"),
                                  a.get("goals_last_15"), r["id"]))
    return games


def _row(label: str, pairs: list[tuple[float, float]]) -> list[str]:
    """pairs: (z now, gap later). Carried on = same sign."""
    out = [label]
    for cut in (ins.SHOW_Z, ins.CLEAR_Z):
        chosen = [(z, later) for z, later in pairs if abs(z) >= cut]
        hits = sum(1 for z, later in chosen if np.sign(z) == np.sign(later))
        low, high = ins.wilson(hits, len(chosen))
        out.append(f"{hits}/{len(chosen)} = {hits / len(chosen):.0%} ({low:.0%} to {high:.0%})"
                   if chosen else "none")
    now = np.array([z for z, _ in pairs])
    later = np.array([g for _, g in pairs])
    r = float(np.corrcoef(now, later)[0, 1]) if len(pairs) > 2 else float("nan")
    out.append(f"{r:+.2f}")
    out.append(str(len(pairs)))
    return out


def window_pairs(games, expected, seasons, side: str) -> list[tuple[float, float]]:
    pairs = []
    for season in seasons:
        by_team = ins.league_rows(games, expected, season)
        noise = ins.chance_noise(by_team, side)
        for rows in by_team.values():
            windows = [rows[i:i + ins.WINDOW] for i in range(0, len(rows) - ins.WINDOW + 1, ins.WINDOW)]
            for now, later in zip(windows, windows[1:]):
                z = ins.window_gap(now, side) / (noise * math.sqrt(len(now)))
                if side == "against":  # same direction as attack: positive = better
                    z = -z
                    pairs.append((z, -ins.window_gap(later, side)))
                else:
                    pairs.append((z, ins.window_gap(later, side)))
    return pairs


def season_pairs(games, expected, seasons, key: str) -> list[tuple[float, float]]:
    """z after HALF matches (positive = better) and the later gap (positive = better)."""
    pairs = []
    for season in seasons:
        by_team = ins.league_rows(games, expected, season)
        league_late = sum(r.late_against or 0 for rs in by_team.values() for r in rs[:HALF])
        league_conceded = sum(r.goals_against for rs in by_team.values() for r in rs[:HALF]
                              if r.late_against is not None)
        share = league_late / league_conceded if league_conceded else float("nan")
        for rows in by_team.values():
            first, second = rows[:HALF], rows[HALF:]
            if len(first) < HALF or not second:
                continue
            if key == "finishing":
                a, e = sum(r.goals_for for r in first), sum(r.xg_for for r in first)
                z = (a - e) / math.sqrt(e)
                later = sum(r.goals_for - r.xg_for for r in second)
            elif key == "goals_against":
                a, e = sum(r.goals_against for r in first), sum(r.xg_against for r in first)
                z = -(a - e) / math.sqrt(e)
                later = -sum(r.goals_against - r.xg_against for r in second)
            elif key == "points":
                a = sum(r.points for r in first)
                e = sum(r.expected_points for r in first)
                z = (a - e) / math.sqrt(sum(r.points_variance for r in first))
                later = sum(r.points - r.expected_points for r in second)
            else:  # late_goals: fewer late goals than the league share is better
                late = sum(r.late_against for r in first if r.late_against is not None)
                conceded = sum(r.goals_against for r in first if r.late_against is not None)
                if conceded < ins.MIN_LATE_GOALS:
                    continue
                z = -(late - conceded * share) / math.sqrt(conceded * share * (1 - share))
                late2 = sum(r.late_against for r in second if r.late_against is not None)
                conceded2 = sum(r.goals_against for r in second if r.late_against is not None)
                later = -(late2 - conceded2 * share)
            pairs.append((z, later))
    return pairs


def evaluate(games: Sequence[ins.Game]) -> str:
    expected = ins.expectations(games)
    out = ["## Match insights: do the cards carry on?", ""]
    headers = ["Card", "Shown (|z| >= 1): carried on", "Clear (|z| >= 2): carried on",
               "Correlation now and later", "Cases"]
    for title, seasons in (("All scored seasons, 2019/20 to 2024/25", SCORED),
                           ("Held-out seasons only, 2023/24 and 2024/25", HELD_OUT)):
        rows = [
            _row("Defence, last 5 -> next 5", window_pairs(games, expected, seasons, "against")),
            _row("Attack, last 5 -> next 5", window_pairs(games, expected, seasons, "for")),
            _row("Finishing, first 19 -> rest", season_pairs(games, expected, seasons, "finishing")),
            _row("Goals against vs xG, first 19 -> rest",
                 season_pairs(games, expected, seasons, "goals_against")),
            _row("Points vs xG points, first 19 -> rest", season_pairs(games, expected, seasons, "points")),
            _row("Late goals conceded, first 19 -> rest",
                 season_pairs(games, expected, seasons, "late_goals")),
        ]
        out += [f"### {title}", "", "| " + " | ".join(headers) + " |",
                "|" + "|".join(" --- " for _ in headers) + "|"]
        out += ["| " + " | ".join(r) + " |" for r in rows]
        out += [""]
    out += ["Carried on = the later gap from expectation has the same sign as the card. "
            "About 50% means the card describes the past only. Intervals are 95% Wilson.", ""]
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    sys.stdout.buffer.write((evaluate(load_games(args.cache_dir)) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
