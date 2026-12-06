"""Where a professional's age sits on his position's age curve (ml/README.md, "Age curves").

This file holds no method of its own. The curves are `ml/pro/age_curves.py`'s minutes curves,
exported from the FootyStats cache by `python -m ml.export_age_curves`, which refuses to write
if they differ from the published README. They are averages by age and position group of the
Premier League 2018/19 to 2024/25; no player is in the file.

What the profile may say, and what it may not:

- **Context, not a forecast.** The README's test found that, one year ahead, the curve barely
  beats "the same as this season" (defenders) or does no better (midfielders, forwards). The
  response carries that test's numbers so the card says it.
- **Another league.** The curves are the Premier League's. Whether careers in his league follow
  the same shape is not measured, and the card says so.
- **Late ages are a direction.** After about 28 how far a curve falls depends on how pairs are
  weighted (README, limits), so from `directionOnlyFrom` the size is not given as measured.
- **His own share is not placed on the curve.** A share of season minutes needs his league's
  number of rounds, which the record does not hold, and a 38-round Premier League season would
  be the wrong yardstick for a shorter league.
- **Analytics consent.** Reading a player's seasons against a curve is analytics on his data,
  as for the other league-season cards (app/services/pro.py).
"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ConsentPurpose
from app.models.performance_entry import PerformanceEntry
from app.models.player import Player
from app.services import forecast  # noqa: F401  (puts ml/ on the path)
from app.services import pro
from app.services.access import has_consent

from ml.pro import age_curves as ac  # noqa: E402

CURVES_FILE = Path(ac.__file__).with_name("age_curves.premier_league.json")
LEAGUE_SCHEMAS = (pro.SCHEMA, pro.BASIC)
# The app's positions in FootyStats' four groups. FootyStats lists most wingers as forwards.
GROUP = {
    "GK": "goalkeeper",
    "CB": "defender", "LB": "defender", "RB": "defender",
    "CDM": "midfielder", "CM": "midfielder", "CAM": "midfielder",
    "LW": "forward", "RW": "forward", "ST": "forward",
}
NO_CONSENT = "Analytics consent is not in effect for this player, so their seasons are not read against a curve."


@lru_cache(maxsize=1)
def curves() -> dict:
    return json.loads(CURVES_FILE.read_text(encoding="utf-8"))


def _latest_season(db: Session, player: Player) -> PerformanceEntry | None:
    return db.execute(
        select(PerformanceEntry)
        .where(PerformanceEntry.player_id == player.id, PerformanceEntry.schema_ref.in_(LEAGUE_SCHEMAS))
        .order_by(PerformanceEntry.period_end.desc())
        .limit(1)
    ).scalars().first()


def _season_label(entry: PerformanceEntry) -> str:
    start, end = entry.period_start, entry.period_end
    return str(start.year) if start.year == end.year else f"{start.year}/{str(end.year)[2:]}"


def player_age_curve(db: Session, player: Player) -> dict:
    data = curves()
    base = {
        "league": data["league"], "seasons": data["seasons"], "source": data["source"],
        "band": data["band"], "directionOnlyFrom": data["directionOnlyFrom"],
        "group": None, "age": None, "season": None, "competition": None, "same_league": False,
        "curve": None, "forecast": None, "note": None,
    }
    entry = _latest_season(db, player)
    if entry is None:
        # Nothing to place: the card stays hidden, as the league-seasons card does.
        return base | {"note": pro.NO_SEASONS}
    if not has_consent(db, player.id, ConsentPurpose.ANALYTICS.value):
        return base | {"note": NO_CONSENT}
    group = (entry.metrics or {}).get("position_group") or GROUP.get(player.position or "")
    season = _season_label(entry)
    competition = pro._competition(entry.event, season)
    if group is None:
        return base | {"season": season, "note": "His position is not recorded, so there is no curve to read."}
    age = None
    if isinstance(player.date_of_birth, date):
        age = ac.age_on_first_of_september(player.date_of_birth, entry.period_start.year)
    curve = data["positions"].get(group)
    out = base | {"group": group, "age": age, "season": season, "competition": competition,
                  "same_league": competition in data["competitionNames"]}
    if curve is None:
        return out | {"note": f"No {group} curve: no age has 30 pairs of Premier League seasons, so none is drawn."}
    out |= {
        "curve": {"ages": curve["ages"], "level": curve["level"], "low": curve["low"], "high": curve["high"],
                  "players": curve["players"]},
        "forecast": curve["forecast"],
    }
    if age is None:
        return out | {"note": "His date of birth is not recorded, so his age cannot be placed on the curve."}
    if not curve["ages"][0] <= age <= curve["ages"][-1]:
        return out | {"note": (f"The curve covers ages {curve['ages'][0]} to {curve['ages'][-1]}; at {age} fewer than "
                               "30 pairs of seasons exist, so nothing is said about his age.")}
    return out
