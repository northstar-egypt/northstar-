"""League seasons on the profile: finishing against expected goals, trends, and breakouts.

This file holds no analysis of its own. It reads the player's league seasons
(`football.season_aggregate.v2`) and runs `ml/pro`, the code `python -m ml.run_pro_eval` scores
against the synthetic league's answer key (ml/README.md, "Pro tier"). So what the profile shows
is exactly what was evaluated.

- **Analytics consent.** Judging a player's seasons is analytics on their data, so a player
  without analytics consent in effect gets a note and nothing else.
- **The team's totals.** The breakout detector measures a player's share of their team's
  chances, so it reads every league season of the player's clubs. Only the club's sum is used,
  and the typical change of the player's teammates: team figures of the kind `team_season_stat`
  publishes, never another player's row. Players without analytics consent are left out of both,
  here, on the scout's home and in the flags, so the three always agree.
"""

from __future__ import annotations

import re

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ConsentPurpose
from app.models.organization import Organization
from app.models.performance_entry import PerformanceEntry
from app.models.player import Player
from app.services import forecast  # noqa: F401  (puts ml/ on the path)
from app.services.access import consent_subquery, has_consent
from app.services.flags import doubted_players

from ml.pro import breakout, sustainability, trends  # noqa: E402
from ml.pro.seasons import SeasonRow, first_years  # noqa: E402

SCHEMA = "football.season_aggregate.v2"
# Seasons from a source with no event data (FootyStats): appearances, minutes, goals, assists,
# cards. The profile's performance table shows them; nothing here can be computed from them.
BASIC = "football.season_basic.v1"
NO_SEASONS = "No league seasons on record."
BASIC_ONLY = ("This player's league seasons come from a source that publishes only appearances, minutes, "
              "goals, assists and cards, shown in the performance table. This view needs shots, expected "
              "goals and passing, which that source does not have.")


def no_seasons_note(db: Session, player: Player) -> str:
    """Why there is nothing to judge: no league seasons at all, or only basic ones."""
    basic = db.execute(select(PerformanceEntry.id).where(
        PerformanceEntry.player_id == player.id, PerformanceEntry.schema_ref == BASIC).limit(1)).first()
    return BASIC_ONLY if basic else NO_SEASONS


def _competition(event: str | None, season: str) -> str:
    """"Egyptian Premier League 2025/26" -> "Egyptian Premier League"."""
    text = (event or "").strip()
    return text[: -len(season)].strip() if text.endswith(season) else text or "League"


def _label(start: date, end: date) -> str:
    """"2025/26" for a league season; "2018" for a tournament played within one year."""
    if start.year == end.year:
        return str(start.year)
    return f"{start.year}/{str(end.year)[-2:]}"


# A season named at the end of an entry's event: "... 2025/26" or "... 2023".
_SEASON_AT_END = re.compile(r"(\d{4}(?:/\d{2})?)$")


def _season(event: str | None, start: date, end: date) -> str:
    """The season an entry names, else one made from its dates. A tournament's name wins over
    its dates: the 2023 African Cup of Nations was played in January and February 2024."""
    found = _SEASON_AT_END.search((event or "").strip())
    return found.group(1) if found else _label(start, end)


def _rows(db: Session, player_ids: list | None = None, club_ids: list | None = None,
          consented: bool = False) -> list[SeasonRow]:
    query = (
        select(PerformanceEntry, Player.position, Player.date_of_birth)
        .join(Player, Player.id == PerformanceEntry.player_id)
        .where(PerformanceEntry.schema_ref == SCHEMA)
    )
    if player_ids is not None:
        query = query.where(PerformanceEntry.player_id.in_(player_ids))
    if club_ids is not None:
        query = query.where(PerformanceEntry.organization_id.in_(club_ids))
    if consented:
        query = query.where(PerformanceEntry.player_id.in_(consent_subquery(ConsentPurpose.ANALYTICS.value)))
    out = []
    for entry, position, dob in db.execute(query).all():
        season = _season(entry.event, entry.period_start, entry.period_end)
        out.append(SeasonRow(
            player_id=str(entry.player_id), season=season, end=entry.period_end,
            competition=_competition(entry.event, season),
            club=str(entry.organization_id) if entry.organization_id else None,
            position=position, date_of_birth=dob, metrics=entry.metrics, source=entry.source,
        ))
    return out


def _latest_season_to_judge(rows: list[SeasonRow]) -> str:
    """The latest season with enough players to judge: at least half as many with the detector's
    minimum minutes as the same competition's season before. A new season's first rounds are not a
    season yet, and until they are, last season's breakouts stand."""
    ready: dict[tuple[str, int], int] = {}
    for r in rows:
        if r.minutes >= breakout.MIN_MINUTES:
            ready[(r.competition, r.end.year)] = ready.get((r.competition, r.end.year), 0) + 1
    enough = [r for r in rows if 0 < ready.get((r.competition, r.end.year - 1), 0)
              <= 2 * ready.get((r.competition, r.end.year), 0)]
    return max(enough or rows, key=lambda r: r.end).season


def latest_breakouts(db: Session, sources: frozenset[str] | None = None
                     ) -> tuple[list[breakout.Assessment], str | None]:
    """The latest judged league season's breakouts, clearest first, and the season's name (None when
    there are no league seasons). The scout's home and `ml/write_flags.py` both read this; the flags
    only from the `sources` the detector has been measured on. A player whose record is in doubt is
    left out: a statistic that cannot be true looks like a breakout."""
    rows = [r for r in _rows(db, consented=True) if sources is None or r.source in sources]
    if not rows:
        return [], None
    latest = _latest_season_to_judge(rows)
    doubted = {str(player_id) for player_id in db.execute(doubted_players()).scalars()}
    found = [a for a in breakout.detect(rows, first_years(rows))
             if a.flagged and a.season == latest and a.player_id not in doubted]
    return sorted(found, key=lambda a: (-(a.score or 0), a.player_id)), latest


def _finishing(f: sustainability.Finishing) -> dict:
    return {"npGoals": f.np_goals, "npxg": f.npxg, "low": f.low, "high": f.high,
            "verdict": f.verdict, "seasons": f.seasons}


def player_seasons(db: Session, player: Player) -> dict:
    if not has_consent(db, player.id, ConsentPurpose.ANALYTICS.value):
        return {"seasons": [], "career": None, "trends": [], "note":
                "Analytics consent is not in effect for this player, so their seasons are not analysed."}
    mine = _rows(db, player_ids=[player.id])
    if not mine:
        return {"seasons": [], "career": None, "trends": [], "note": no_seasons_note(db, player)}

    clubs = {r.club for r in mine if r.club}
    team_rows = _rows(db, club_ids=list(clubs), consented=True) if clubs else []
    # Seasons are compared with the one before, in the same competition, only from the second
    # season that competition's data covers.
    first_year: dict[str, int] = {}
    for event, start, end in db.execute(
        select(PerformanceEntry.event, PerformanceEntry.period_start, PerformanceEntry.period_end)
        .where(PerformanceEntry.schema_ref == SCHEMA)
    ).all():
        name = _competition(event, _season(event, start, end))
        first_year[name] = min(first_year.get(name, end.year), end.year)
    teams = breakout.team_totals(team_rows)
    changes = breakout.team_changes(team_rows, teams)
    names = dict(db.execute(select(Organization.id, Organization.name)
                            .where(Organization.id.in_(list(clubs)))).all()) if clubs else {}

    mine.sort(key=lambda r: (r.end, r.competition))
    by_end = {(r.competition, r.end.year): r for r in mine}
    seasons = []
    for row in mine:
        previous = by_end.get((row.competition, row.end.year - 1))
        entry = {
            "season": row.season,
            "competition": row.competition,
            "club": next((n for k, n in names.items() if str(k) == row.club), None),
            "minutes": row.minutes,
            "finishing": _finishing(sustainability.season(row)),
            "breakout": None,
        }
        if row.end.year > first_year.get(row.competition, row.end.year):
            a = breakout.assess(previous, row, teams, changes)
            entry["breakout"] = {"flagged": a.flagged, "score": a.score, "reason": a.reason,
                                 "considered": a.score is not None}
        seasons.append(entry)

    return {
        "seasons": list(reversed(seasons)),
        "career": _finishing(sustainability.career(mine)),
        "trends": [
            {"season": t.season, "previous": t.previous, "minutesBefore": t.minutes_before,
             "minutesAfter": t.minutes_after,
             "changes": [{"key": c.key, "label": c.label, "before": c.before, "after": c.after,
                          "unit": c.unit} for c in t.changes]}
            for t in reversed(trends.player_trends(mine, first_year))
        ],
        "note": None,
    }
