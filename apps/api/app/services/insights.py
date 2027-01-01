"""Match insights for the web app: `ml/pro/insights.py` run on the `match` table.

A club's cards (where it is clearly better or worse than expected, how sure, and whether cards
like it carried on in our test) and its recent matches against what was expected of them.
The wording is here; every number comes from the engine. A card the data cannot support is not
shown, and the page says when there is no card at all.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.match import Match
from app.models.organization import Organization
from app.services import forecast  # noqa: F401  (puts ml/ on the path)
from ml.pro import insights as engine  # noqa: E402

RECENT = 10
# The insights need chances, not only the score: a match known by its result is left out.
SCHEMA = "football.team_match.v1"


class NotFound(Exception):
    pass


def _games(rows: list[Match]) -> list[engine.Game]:
    return [
        engine.Game(
            season=m.season, kickoff_unix=int(m.kickoff.timestamp()), home=m.home_organization_id,
            away=m.away_organization_id, home_goals=m.home_score, away_goals=m.away_score,
            home_xg=float(m.home_metrics["xg"]), away_xg=float(m.away_metrics["xg"]),
            home_late=m.home_metrics.get("goals_last_15"), away_late=m.away_metrics.get("goals_last_15"),
            ref=m.id,
        )
        for m in rows
    ]


def options(db: Session) -> dict:
    """Every competition with matches: its seasons and clubs."""
    rows = db.execute(
        select(Match.competition, Match.season, Match.home_organization_id, Organization.name)
        .join(Organization, Organization.id == Match.home_organization_id)
        .where(Match.schema_ref == SCHEMA)
        .distinct()
    ).all()
    competitions: dict[str, dict] = {}
    for competition, season, club_id, name in rows:
        entry = competitions.setdefault(competition, {"seasons": set(), "clubs": {}})
        entry["seasons"].add(season)
        entry["clubs"][str(club_id)] = name
    return {"competitions": [
        {"name": name, "seasons": sorted(e["seasons"], reverse=True),
         "clubs": [{"id": cid, "name": n} for cid, n in sorted(e["clubs"].items(), key=lambda c: c[1])]}
        for name, e in sorted(competitions.items())
    ]}


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _num(x: float) -> str:
    return f"{x:.1f}" if isinstance(x, float) and not float(x).is_integer() else f"{x:.0f}"


TITLES = {
    "defence": "Defence", "attack": "Chance creation", "finishing": "Finishing",
    "goals_against": "Goals conceded against chances allowed", "points": "Points against performances",
    "late_goals": "Late goals conceded",
}


def _text(card: engine.Card, club: str) -> tuple[str, str]:
    """(headline, the sentence with the numbers) for a card."""
    verdict = "better than expected" if card.verdict == "better" else "worse than expected"
    a, e = _num(card.actual), _num(card.expected)
    if card.key == "defence":
        body = (f"{club} allowed {a} xG in their {card.window}. Against these opponents, at these "
                f"grounds, we expected {e}.")
    elif card.key == "attack":
        body = (f"{club} created {a} xG in their {card.window}. Against these opponents, at these "
                f"grounds, we expected {e}.")
    elif card.key == "finishing":
        body = f"{club} have scored {a} goals this season from chances worth {e} xG."
    elif card.key == "goals_against":
        body = f"{club} have conceded {a} goals this season from chances worth {e} xG."
    elif card.key == "points":
        body = (f"{club} have {a} points from {card.sample} matches. The chances in those matches "
                f"were worth {e} points on average.")
    else:
        body = (f"{a} of the {card.sample} goals {club} conceded with known minutes came in the "
                f"last {card.extra['minutes']} minutes. At the league's rate it would be {e}.")
    if card.rank is not None and card.of:
        place = card.rank if card.verdict == "better" else card.of - card.rank + 1
        side = "best" if card.verdict == "better" else "worst"
        where = f"over their {card.window}" if card.window.startswith("last") else "this season"
        position = f"The {side}" if place == 1 else f"{_ordinal(place)} {side}"
        body += f" {position} of {card.of} in the league {where}."
    return f"{TITLES[card.key]}: {verdict}", body


def _record(card: engine.Card) -> str:
    hits, cases, which = card.evidence
    if card.past_only:
        tested = f" ({hits} of {cases} carried on)" if cases else ""
        return ("This describes the past only: in our test on real Premier League seasons, cards "
                f"like this did not carry on more often than chance{tested}.")
    kind = "cards like this" if which == card.sureness else f"{TITLES[card.key].lower()} cards of any strength"
    return (f"In our test on real Premier League seasons, {kind} carried on into the following "
            f"matches {hits} times in {cases} ({hits / cases:.0%}).")


def club(db: Session, club_id: uuid.UUID | str, season: str | None = None) -> dict:
    club_id = uuid.UUID(str(club_id))
    org = db.get(Organization, club_id)
    latest = db.execute(
        select(Match.competition, Match.season).where(Match.schema_ref == SCHEMA, or_(
            Match.home_organization_id == club_id, Match.away_organization_id == club_id))
        .order_by(Match.kickoff.desc()).limit(1)
    ).first()
    if org is None or latest is None:
        raise NotFound
    competition = latest.competition
    rows = list(db.execute(select(Match).where(Match.competition == competition, Match.schema_ref == SCHEMA)
                           .order_by(Match.kickoff)).scalars())
    seasons = sorted({m.season for m in rows if club_id in (m.home_organization_id, m.away_organization_id)},
                     reverse=True)
    season = season or seasons[0]
    if season not in seasons:
        raise NotFound
    games = _games(rows)
    result = engine.team_insights(games, club_id, season)
    names = dict(db.execute(select(Organization.id, Organization.name).where(
        Organization.id.in_({t for g in games for t in (g.home, g.away)}))).all())

    cards = []
    for card in result.cards:
        headline, body = _text(card, org.name)
        cards.append({
            "key": card.key, "verdict": card.verdict, "sureness": card.sureness, "z": card.z,
            "headline": headline, "body": body, "record": _record(card), "past_only": card.past_only,
            "actual": card.actual, "expected": card.expected, "sample": card.sample,
            "sample_unit": card.sample_unit, "window": card.window, "rank": card.rank, "of": card.of,
        })
    recent = [
        {
            "match_id": str(r.game.ref), "date": _day(r.game.kickoff_unix),
            "opponent": names.get(r.opponent, "Unknown club"), "at_home": r.at_home,
            "goals_for": r.goals_for, "goals_against": r.goals_against,
            "xg_for": round(r.xg_for, 2), "xg_against": round(r.xg_against, 2),
            "expected_for": round(r.expected_for, 2), "expected_against": round(r.expected_against, 2),
        }
        for r in result.matches[-RECENT:]
    ]
    return {
        "club": {"id": str(club_id), "name": org.name}, "competition": competition, "season": season,
        "seasons": seasons, "matches_played": len(result.matches), "window": engine.WINDOW,
        "cards": cards, "recent": recent,
    }


def _day(unix: int) -> str:
    return datetime.fromtimestamp(unix, tz=timezone.utc).date().isoformat()
