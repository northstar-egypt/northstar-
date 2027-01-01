"""The next opponent page: who a club plays next, and what the results say about them.

It reads what the club home page reads (services/club_home.py), plus the league's fixtures, so
its rules are the same: only published results, a weak spot is the bottom third of the league,
and a player's file opens only to whoever may open it. The opponent's published squad list is shown
to its coach too (decision 0021): names, positions and listed goals of adults. The reading itself is ml/pro/next_match.py.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.fixture import Fixture
from app.models.match import Match
from app.services import club_home
from app.services.access import Caller, may_view

from ml.pro import next_match as engine  # noqa: E402

FORM = 5
SHARED_SHOWN = 8
# One listed scorer with this share of a club's goals is worth naming.
ONE_SCORER = 0.35
SCORER_LEAST = 3


def page(db: Session, caller: Caller, club_id: uuid.UUID, today: date | None = None) -> dict:
    """Raises club_home.NotFound for a club the caller may not open."""
    today = today or date.today()
    season, seasons, table = club_home.opened(db, caller, club_id)
    key = str(club_id)
    rows = {str(r.organization_id): r for r in table}
    place = {k: i for i, k in enumerate(rows, 1)}
    names = {str(k): v for k, v in club_home.names(db, table).items()}
    results = [
        engine.Result(m.kickoff.date(), str(m.home_organization_id), str(m.away_organization_id), m.home_score, m.away_score)
        for m in db.execute(select(Match).where(
            Match.schema_ref == club_home.config().match_period, Match.season == season,
            Match.competition == table[0].competition)).scalars()
    ]
    out: dict = {
        "club": {"id": key, "name": names[key], "position": place[key]}, "competition": table[0].competition,
        "season": season, "as_of": max(r.period_end for r in table).isoformat(), "of": len(table), "next": None,
    }
    coming = db.execute(select(Fixture).where(
        Fixture.season == season, Fixture.competition == table[0].competition, Fixture.day >= today,
        or_(Fixture.home_organization_id == club_id, Fixture.away_organization_id == club_id),
    ).order_by(Fixture.day, Fixture.external_id)).scalars().first()
    other = coming and str(coming.away_organization_id if coming.home_organization_id == club_id else coming.home_organization_id)
    if not other or other not in rows:
        return out

    home = coming.home_organization_id == club_id
    pair = (key, other) if home else (other, key)
    last = max((s for s in seasons if s < season), default=None)
    past = {str(r.organization_id): engine.PastSeason(r.metrics["matches"], r.metrics["goals_for"], r.metrics["goals_against"])
            for r in seasons.get(last, [])}
    forecast = engine.chances(results, past, *pair)

    def side(club: str, at_home: bool) -> dict:
        played = engine.of_club(results, club)
        there = [r for r in played if (r.home == club) == at_home]
        goals = [r.side(club) for r in there]
        return {
            "id": club, "name": names[club], "position": place[club], "points": rows[club].metrics["points"],
            "days_rest": (coming.day - played[0].day).days if played else None,
            "form": [_match(r, club, names) for r in played[:FORM]],
            "there": {"home": at_home, "matches": len(goals), "wins": sum(s > c for s, c in goals),
                      "draws": sum(s == c for s, c in goals), "losses": sum(s < c for s, c in goals),
                      "scored": sum(s for s, _ in goals), "conceded": sum(c for _, c in goals)},
        }

    profile = {k: club_home.profile(table, k) for k in (key, other)}
    venue = "away" if home else "home"  # where they play this one
    compare = []
    for spec in club_home.config().metrics:
        values = [v for r in table if (v := spec.value(r.metrics)) is not None]
        # Home and away form: each club's own side of this match only.
        if spec.key in ("home", "away"):
            continue
        mine, theirs = (profile[k][spec.key] for k in (key, other))
        compare.append({"key": spec.key, "club": mine.value, "opponent": theirs.value, "club_rank": mine.rank,
                        "opponent_rank": theirs.rank, "average": sum(values) / len(values) if values else None,
                        "better": spec.better})

    facts = []
    for spec_key in (venue, "conceded", "scored"):
        m = profile[other].get(spec_key)
        if m is None or m.rank is None:
            continue
        strong = m.rank <= m.of / 3
        if m.weak or strong:
            facts.append({"key": spec_key, "good": m.weak, "rank": m.rank, "of": m.of, "value": m.value})
    facts += [{"key": f.key, "good": f.good, "n": f.n, "of": f.of} for f in engine.facts(results, other)]

    squads = club_home.squads(db, table)
    # The published list of a senior squad is open to a coach as well; the players' files are not.
    listed = [p for p in squads.get(other, []) if (caller.is_coach and not p[0].is_minor) or may_view(db, caller, p[0])[0]]
    team_goals = rows[other].metrics["goals_for"]
    top = max((p for p in listed if p[2]), key=lambda p: p[2], default=None)
    if top and top[2] >= SCORER_LEAST and top[2] >= ONE_SCORER * team_goals:
        facts.append({"key": "one_scorer", "good": False, "n": top[2], "of": team_goals,
                      "player": club_home.person(db, caller, top[0], other, names[other], top[2], today)})

    both = engine.shared(results, key, other)
    points = {k: sum(_points(r, k) for _, a, b in both for r in (a if k == key else b)) for k in (key, other)}
    return out | {"next": {
        "day": coming.day.isoformat(), "home": home,
        # A result still missing: their matches between the last load and today.
        "uncounted": len(db.execute(select(Fixture.id).where(
            Fixture.season == season, Fixture.day < today,
            or_(*(c.in_([club_id, uuid.UUID(other)]) for c in (Fixture.home_organization_id, Fixture.away_organization_id))),
        )).all()),
        "chances": {"win": forecast[0 if home else 2], "draw": forecast[1], "loss": forecast[2 if home else 0]} if forecast else None,
        "graded": engine.GRADED,
        "club": side(key, home), "opponent": side(other, not home), "compare": compare, "facts": facts,
        "met": [_match(r, key, names) for r in engine.of_club(results, key) if other in (r.home, r.away)],
        "shared": {
            "count": len(both), "club_points": points[key], "opponent_points": points[other],
            "club_matches": sum(len(a) for _, a, _ in both), "opponent_matches": sum(len(b) for *_, b in both),
            "rows": [{"id": k, "name": names[k], "position": place[k], "club": [_match(r, key, names) for r in a],
                      "opponent": [_match(r, other, names) for r in b]} for k, a, b in both[:SHARED_SHOWN]],
        },
        "squad": [
            {"group": g, "players": [club_home.person(db, caller, p, other, names[other], goals, today)
                                     for p, group, goals in listed if group == g]}
            for g in ("goalkeeper", "defender", "midfielder", "forward")],
    }}


def _points(r: engine.Result, club: str) -> int:
    scored, conceded = r.side(club)
    return 3 if scored > conceded else 1 if scored == conceded else 0


def _match(r: engine.Result, club: str, names: dict[str, str]) -> dict:
    scored, conceded = r.side(club)
    home = r.home == club
    return {"date": r.day.isoformat(), "home": home, "opponent": names[r.away if home else r.home],
            "scored": scored, "conceded": conceded}
