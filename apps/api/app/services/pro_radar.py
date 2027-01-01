"""The radar and the similar players of a professional, from their league season.

`radar.py` and `similar.py` read match records, which hardly any professional has: their data is
one row a season (`football.season_aggregate.v2`). This file answers the same two cards from that
row, so a professional's profile is not empty where a youth player's is full.

It holds no model and no rule of its own. The percentiles are the scouting report's
(`ml/pro/gaps.py`, `ml/pro/report.py`): the same position groups, season choice, minimum minutes
and population, so the radar and the report never disagree. The similar players are the report's
"plays most like" (`ml/pro/style.py`, graded in ml/README.md, "Player similarity, professionals").

- **Analytics consent**: a player without it gets nothing here, and is in nobody's population.
- **Adults only**, as the report: a child in a professional league keeps the radar that compares
  them with their own age, and is not listed as similar to an adult.
- **Who may see whom**: a similar player is listed only if the caller may see them.

`radar_for` and `similar_for` are what the routes and the Ask screen call: the season when it has
an answer, then the match records, then the reason there is neither.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import sports
from app.models.enums import ConsentPurpose
from app.models.organization import Organization
from app.models.player import Player
from app.services import cohort
from app.services import gaps as gap_service
from app.services import pro, radar, similar
from app.services.access import Caller, has_consent, may_view

from ml.pro import gaps as engine  # noqa: E402  (gaps puts ml/ on the path)
from ml.pro import report, style  # noqa: E402
from ml.pro.seasons import SeasonRow  # noqa: E402

SHOWN = 5


def _join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _own_seasons(db: Session, player: Player) -> list[SeasonRow]:
    """This player's own seasons as an adult, latest first. Most players have none, and then the
    league, every season of everybody, is never read."""
    if player.primary_sport != "football" or not has_consent(db, player.id, ConsentPurpose.ANALYTICS.value):
        return []
    mine = [r for r in pro._rows(db, player_ids=[player.id])
            if (r.age >= report.ADULT_AGE if r.age is not None else not player.is_minor)]
    return sorted(mine, key=lambda r: (r.end, r.minutes), reverse=True)


def _reason(config, latest: SeasonRow, needed: int) -> str:
    """Why a professional's latest season gives no answer."""
    where = f"the {latest.competition} {latest.season}"
    if config.group_of(latest.position) is None:
        return "Not compared: the season data has no goalkeeping statistics."
    if latest.minutes < needed:
        return f"Not enough on record to compare yet: {latest.minutes} minutes in {where}, and {needed} are needed."
    return f"Too few players in the same position in {where} to compare with."


def radar_for(db: Session, player: Player) -> dict:
    mine = _own_seasons(db, player)
    found = player_radar(db, mine) if mine else None
    if found:
        return found
    matches = radar.player_radar(db, player)
    if mine and not matches["axes"]:
        matches["note"] = _reason(sports.registry()["football"].team_gaps, mine[0], engine.MIN_MINUTES)
    return matches


def similar_for(db: Session, caller: Caller, player: Player) -> dict:
    mine = _own_seasons(db, player)
    found = similar_players(db, caller, mine) if mine else None
    if found:
        return found
    matches = similar.similar_players(db, caller, player)
    if mine and not matches["items"]:
        matches["note"] = _reason(sports.registry()["football"].team_gaps, mine[0], style.MIN_MINUTES)
    return matches


def player_radar(db: Session, mine: list[SeasonRow]) -> dict | None:
    """Every season statistic as a percentile in the player's position group. `core` marks the
    ones their role is graded on, which is what the profile draws; the rest are there so players
    of different roles can be laid over each other."""
    rows = gap_service._player_rows(db)
    module = sports.registry()["football"]
    config, spec = module.team_gaps, module.scouting_report
    row = next((r for r in mine if report._gradable(config, rows, r, engine.MIN_MINUTES)), None)
    if row is None:
        return None
    group = config.group_of(row.position)
    population = engine._population(config, rows, row.competition, row.season, group, engine.MIN_MINUTES)
    core = [a for area in spec.roles[group] for a in spec.areas[area].attributes]
    keys = core + [k for k in config.attributes if k not in core]
    axes = []
    for key, percentile in engine.percentiles(config, population, row, keys).items():
        attribute = config.attributes[key]
        value = attribute.value(row.metrics)
        if value is None:
            continue
        axes.append({"key": key, "label": attribute.label.removesuffix(" per 90"), "percentile": percentile,
                     "value": round(value, 2) if attribute.per90 else round(value * 100, 1),
                     "unit": "per 90" if attribute.per90 else "%",
                     "compared_with": len(population) - 1, "core": key in core})
    note = ("Each axis is a percentile among the players named above, from season totals: 50 is the middle, "
            "higher is better on every axis. The scouting report uses the same numbers.")
    unsteady = [report._in_a_sentence(a["label"]) for a in axes if a["core"] and config.attributes[a["key"]].low_reliability]
    if unsteady:
        note += f" Read {_join(unsteady)} with care: they change a lot from one half season to the next."
    return {
        "basis": "season", "axes": axes, "note": note,
        "population": f"{config.groups[group].label.lower()} in the {row.competition} {row.season}: "
                      f"{len(population) - 1} others with {engine.MIN_MINUTES} minutes or more",
    }


def similar_players(db: Session, caller: Caller, mine: list[SeasonRow]) -> dict | None:
    """Professionals whose season has the most alike style, each on their closest season."""
    config = sports.registry()["football"].team_gaps
    row = next((r for r in mine if r.minutes >= style.MIN_MINUTES and config.group_of(r.position)), None)
    if row is None:
        return None
    rows = gap_service._player_rows(db)
    found = style.similar(config, rows, row, shown=len(rows))
    if not found:
        return None
    players = {str(p.id): p for p in db.execute(
        select(Player).where(Player.id.in_([uuid.UUID(m.player_id) for m in found]))).scalars()}
    today, items = date.today(), []
    for m in found:
        other = players.get(m.player_id)
        # A negative cosine is a different style, not a distant likeness.
        if m.similarity <= 0 or len(items) == SHOWN:
            break
        # A child abroad has league seasons too, but is not offered as an adult's like.
        if other is None or other.is_minor or not may_view(db, caller, other)[0]:
            continue
        club = db.get(Organization, uuid.UUID(m.club)) if m.club else None
        items.append({
            "player_id": other.id, "full_name": other.full_name, "position": other.position,
            "age_label": cohort.age_label(other.date_of_birth, today),
            "similarity": round(m.similarity * 100), "season": f"{m.competition} {m.season}",
            "club": club.name if club else None,
            "alike": [report._in_a_sentence(config.attributes[k].label) for k in m.alike],
        })
    if not items:
        return {"basis": "season", "items": [],
                "note": "No professional you can open has a similar style in the season data."}
    label = config.groups[config.group_of(row.position)].label.lower()
    note = (f"Compared on the statistics of a whole season ({row.competition} {row.season}), with {label} who "
            f"played {style.MIN_MINUTES} minutes or more. It finds players with a similar style, who can be much "
            "better or worse.")
    if config.group_of(row.position) == "centre_backs":
        note += " It is weakest for centre backs, whose statistics change most from one half season to the next."
    return {"basis": "season", "items": items, "note": note}
