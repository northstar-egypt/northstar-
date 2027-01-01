"""The club home page: where a club stands, what it lacks, and where to look for a player.

It works on a league known by its results only (`clubHome` in the sport module): the league's
matches, tables and squad lists, loaded by data/pipelines/egypt. No free source publishes these
players' minutes, assists or defending, so no player is rated here. What is offered instead is
fact: the league's listed top scorers for a club short of goals, and the defenders of the clubs
that concede least for one that concedes too many.

- **Weak** is the team gap analysis's own rule (ml/pro/gaps.py): the bottom third of the league.
- **Who sees it**: scouts and federation staff see every club; a coach sees the club they work
  for, with its squad, and which clubs to look at, but no other club's players (access.py).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date
from types import SimpleNamespace

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import sports
from app.models.match import Match
from app.models.organization import Organization
from app.models.performance_entry import PerformanceEntry
from app.models.player import Player
from app.models.team_season_stat import TeamSeasonStat
from app.services import forecast  # noqa: F401  (puts ml/ on the path)
from app.services.access import Caller, may_view

from ml.pro import gaps as engine  # noqa: E402

SPORT = "football"
FORM = 5
SCORERS_SHOWN = 5
CLUBS_SHOWN = 3
# The clubs at the very top are left out of "who to look at", unless the club is one of them.
TOP = 3


class NotFound(Exception):
    pass


def config():
    return sports.registry()[SPORT].club_home


def _league(db: Session) -> tuple[str, dict[str, list[TeamSeasonStat]]]:
    """(this season, every season's rows) of the league that has results-only seasons."""
    rows = list(db.execute(select(TeamSeasonStat).where(
        TeamSeasonStat.schema_ref == config().team_period)).scalars())
    seasons: dict[str, list[TeamSeasonStat]] = defaultdict(list)
    for r in rows:
        seasons[r.season].append(r)
    if not seasons:
        raise NotFound
    return max(seasons, key=lambda s: max(r.period_end for r in seasons[s])), seasons


def _table(rows: list[TeamSeasonStat]) -> list[TeamSeasonStat]:
    return sorted(rows, key=lambda r: (-r.metrics["points"], r.metrics["goals_against"] - r.metrics["goals_for"],
                                       -r.metrics["goals_for"]))


def own_club(db: Session, caller: Caller) -> str | None:
    """The league club a coach works for. A synthetic club stands for the real one it is named
    after (`external_ids.egypt_club`)."""
    org = db.get(Organization, caller.organization_id) if caller.organization_id else None
    if org is None:
        return None
    if key := org.external_ids.get("egypt_club"):
        org = db.execute(select(Organization).where(Organization.external_ids["egypt"].astext == key)).scalars().first()
    return str(org.id) if org is not None else None


def options(db: Session, caller: Caller) -> dict:
    """The clubs the caller may open, in table order."""
    try:
        season, seasons = _league(db)
    except NotFound:
        return {"competition": None, "season": None, "clubs": []}
    table = _table(seasons[season])
    called = names(db, table)
    mine = own_club(db, caller) if caller.is_coach else None
    return {"competition": table[0].competition, "season": season, "clubs": [
        {"id": str(r.organization_id), "name": called[r.organization_id], "position": i, "points": r.metrics["points"]}
        for i, r in enumerate(table, 1) if not caller.is_coach or str(r.organization_id) == mine]}


def names(db: Session, rows: list[TeamSeasonStat]) -> dict[uuid.UUID, str]:
    return dict(db.execute(select(Organization.id, Organization.name).where(
        Organization.id.in_([r.organization_id for r in rows]))).all())


def profile(rows: list[TeamSeasonStat], club: str) -> dict[str, engine.MetricRank]:
    teams = [engine.TeamRow(str(r.organization_id), r.competition, r.season, r.metrics) for r in rows]
    return {m.key: m for m in engine.team_profile(SimpleNamespace(metrics=config().metrics), teams, club, rows[0].competition, rows[0].season)}


def squads(db: Session, season: list[TeamSeasonStat]) -> dict[str, list[tuple[Player, str, int | None]]]:
    """Each club's listed players: (player, position group, listed league goals)."""
    settings = config()
    out: dict[str, list] = defaultdict(list)
    for entry, player in db.execute(
        select(PerformanceEntry, Player).join(Player, Player.id == PerformanceEntry.player_id)
        .where(PerformanceEntry.schema_ref == settings.squad_period, Player.merged_into.is_(None),
               PerformanceEntry.organization_id.in_([r.organization_id for r in season]))
        .order_by(Player.full_name)
    ).all():
        out[str(entry.organization_id)].append((player, entry.metrics[settings.group_field], entry.metrics.get("goals")))
    for players in out.values():
        players.sort(key=lambda p: -(p[2] or 0))  # the listed scorers first, then by name
    return out


def person(db: Session, caller: Caller, player: Player, club_key: str, club_name: str, goals: int | None, today: date) -> dict:
    b = player.date_of_birth
    return {
        "player_id": str(player.id), "full_name": player.full_name, "goals": goals,
        "age": today.year - b.year - ((today.month, today.day) < (b.month, b.day)) if b else None,
        "club_id": club_key, "club": club_name, "can_open": may_view(db, caller, player)[0],
    }


def opened(db: Session, caller: Caller, club_id: uuid.UUID) -> tuple[str, dict[str, list[TeamSeasonStat]], list[TeamSeasonStat]]:
    """(this season, every season's rows, this season's table), if this club is the caller's to open."""
    season, seasons = _league(db)
    table = _table(seasons[season])
    key = str(club_id)
    if key not in {str(r.organization_id) for r in table} or (caller.is_coach and own_club(db, caller) != key):
        raise NotFound
    return season, seasons, table


def club(db: Session, caller: Caller, club_id: uuid.UUID, today: date | None = None) -> dict:
    today = today or date.today()
    season, seasons, table = opened(db, caller, club_id)
    key = str(club_id)
    place = {str(r.organization_id): i for i, r in enumerate(table, 1)}
    called = {str(k): v for k, v in names(db, table).items()}
    rows = {str(r.organization_id): r for r in table}
    mine = rows[key].metrics
    settings = config()

    # What the club lacks, and whether it was so last season.
    before = max((s for s in seasons if s < season), default=None)
    earlier = profile(seasons[before], key) if before else {}
    metrics = []
    for m in profile(table, key).values():
        spec = next(x for x in settings.metrics if x.key == m.key)
        values = [v for r in table if (v := spec.value(r.metrics)) is not None]
        last = earlier.get(m.key)
        metrics.append({
            "key": m.key, "label": m.label, "value": m.value, "rank": m.rank, "of": m.of, "better": m.better, "weak": m.weak,
            "strong": m.rank is not None and m.rank <= m.of / 3, "average": sum(values) / len(values) if values else None,
            "group": settings.groups.get(m.key),
            "values": {str(r.organization_id): spec.value(r.metrics) for r in table},
            "last_season": {"season": before, "rank": last.rank, "of": last.of, "weak": last.weak}
            if last and last.rank is not None else None,
        })
    # One position's doing first, because that is what a new player can fix; then the worst rank.
    metrics.sort(key=lambda m: (not m["weak"], m["group"] is None, -(m["rank"] or 0)))

    listed = squads(db, table)

    def shown(player: Player, club_key: str, goals: int | None) -> dict:
        return person(db, caller, player, club_key, called[club_key], goals, today)

    squad = defaultdict(list)
    for player, group, goals in listed.get(key, []):
        # A coach sees their own club's list; anyone else, whoever the access rules let them see.
        if caller.is_coach or may_view(db, caller, player)[0]:
            squad[group].append(shown(player, key, goals))

    top = {k for k, i in place.items() if i <= TOP}
    looks = []
    answered = [m for m in metrics if m["group"] and m["rank"] is not None]
    # With no weakness a position answers, the first of those to improve, unless the club is
    # among the league's best at all of them.
    first = [m for m in sorted(answered, key=lambda m: -m["rank"]) if not m["strong"]][:1]
    for m in [m for m in answered if m["weak"]] or first:
        look: dict = {"metric": m["key"], "group": m["group"], "scorers": [], "clubs": []}
        if m["key"] == "scored":
            found = [(goals, player, k) for k, players in listed.items() if k != key
                     for player, _, goals in players if goals and may_view(db, caller, player)[0]]
            found.sort(key=lambda f: (-f[0], f[1].full_name))
            look["scorers"] = [shown(p, k, g) for g, p, k in found[:SCORERS_SHOWN]]
        # The clubs best at what this one lacks, among those whose squad is on record.
        best = sorted((k for k in place if k != key and (key in top or k not in top) and listed.get(k)
                       and m["values"][k] is not None),
                      key=lambda k: (m["values"][k] * (1 if m["key"] == "conceded" else -1), place[k]))
        look["clubs"] = [{
            "id": k, "name": called[k], "position": place[k], "value": m["values"][k],
            "players": [shown(p, k, g) for p, group, g in listed.get(k, [])
                        if group == m["group"] and may_view(db, caller, p)[0]],
        } for k in best[:CLUBS_SHOWN]]
        looks.append(look)

    matches = db.execute(
        select(Match).where(Match.schema_ref == settings.match_period, Match.season == season,
                            or_(Match.home_organization_id == club_id, Match.away_organization_id == club_id))
        .order_by(Match.kickoff.desc()).limit(FORM)
    ).scalars()
    form = []
    for m in matches:
        home = m.home_organization_id == club_id
        scored, conceded = (m.home_score, m.away_score) if home else (m.away_score, m.home_score)
        form.append({"date": m.kickoff.date().isoformat(), "home": home, "scored": scored, "conceded": conceded,
                     "opponent": called[str(m.away_organization_id if home else m.home_organization_id)]})

    return {
        "club": {"id": key, "name": called[key]}, "competition": table[0].competition, "season": season,
        "as_of": max(r.period_end for r in table).isoformat(), "position": place[key], "of": len(table),
        "record": {k: mine.get(k) for k in ("matches", "wins", "draws", "losses", "points", "goals_for",
                                            "goals_against", "clean_sheets")},
        "metrics": metrics, "form": form, "looks": looks,
        "squad": [{"group": g, "players": squad[g]} for g in ("goalkeeper", "defender", "midfielder", "forward")],
        "clubs": [{"id": k, "name": called[k], "position": i} for k, i in place.items()],
    }
