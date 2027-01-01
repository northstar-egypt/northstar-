"""Load the real Egyptian Premier League into a local database.

    python -m data.pipelines.egypt.load --out-dir D:/northstar-data/egypt \\
        --database-url postgresql+psycopg://northstar:northstar@localhost:5432/northstar

It reads `league.json` (fetch.py) and writes, all with `source = 'public_record'`:

- one club per club of the league, found again by `external_ids.egypt`;
- `team_season_stat` in `football.team_results.v1`: this season from its matches, and the last
  seasons from their published tables (2024/25 on: the league's first phase);
- `match` rows in `football.match_result.v1`: the score, which is all that is published;
- `fixture` rows: the matches still to come, by their day;
- the listed senior players, found again by `external_ids.egypt`, with a birthday where one is
  known, and `football.squad_listing.v1`: the position group, and the league goals of the listed
  top scorers. Anyone known to be under 18 is left out, and so is a player two clubs list: one of
  the lists is out of date, and there is no telling which.

**Real and made-up never mix.** The synthetic data uses real clubs' names for its made-up
players, so a real club gets a row of its own and the synthetic one is renamed "... (demo)". It
keeps `external_ids.egypt_club`, so a demo coach opens the real page of the club they coach; a
club's academy gets the same.

It can be run again: rows are written afresh and ids stay. Nothing is filled in.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "apps" / "api"))

from sqlalchemy import create_engine, delete, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import sports  # noqa: E402
from app.models.consent import Consent  # noqa: E402
from app.models.enums import ConsentPurpose, PerformanceSource  # noqa: E402
from app.models.fixture import Fixture  # noqa: E402
from app.models.match import Match  # noqa: E402
from app.models.organization import Organization  # noqa: E402
from app.models.performance_entry import PerformanceEntry  # noqa: E402
from app.models.player import Player  # noqa: E402
from app.models.player_organization import PlayerOrganization  # noqa: E402
from app.models.team_season_stat import TeamSeasonStat  # noqa: E402
from data.pipelines.egypt import sources  # noqa: E402

SOURCE = PerformanceSource.PUBLIC_RECORD.value
COMPETITION = "Egyptian Premier League"
GRANTED_BY = "public_record"
DEMO = " (demo)"
EGYPT = ("EGY", "Egypt")


def _checked(metrics: dict, schema_ref: str) -> dict:
    problems = sports.validate(metrics, schema_ref)
    if problems:
        raise SystemExit(f"{schema_ref}: {problems}")
    return metrics


def _clubs(db: Session, keys: set[str]) -> dict[str, Organization]:
    names = {sources.BY_KEY[k].name: k for k in sources.BY_KEY}
    for org in db.execute(select(Organization).where(
            Organization.type.in_(["club", "academy"]),
            Organization.external_ids["source"].astext == "synthetic")).scalars():
        if org.type == "academy":
            # A club's own academy opens the club's page too. Its name is no real club's, so it stays.
            if key := names.get(org.name.removeprefix("أكاديمية ")):
                org.external_ids = {**org.external_ids, "egypt_club": key}
        elif key := names.get(org.name):
            org.name += DEMO
            org.external_ids = {**org.external_ids, "egypt_club": key}
    found = {o.external_ids["egypt"]: o for o in db.execute(
        select(Organization).where(Organization.external_ids.has_key("egypt"))).scalars()}
    federation = db.execute(select(Organization.id).where(
        Organization.type == "federation", Organization.sport == "football",
        Organization.country == "EG")).scalars().first()
    for key in sorted(keys):
        club = sources.BY_KEY[key]
        org = found.setdefault(key, Organization(id=uuid.uuid4(), external_ids={"egypt": key}))
        org.name, org.type, org.sport, org.country, org.region = club.name, "club", "football", "EG", club.region
        org.parent_org_id = federation
        db.add(org)
    db.flush()
    return found


def _squads(db: Session, league: dict, orgs: dict[str, Organization], span: tuple[date, date], schema: str) -> dict:
    collected = date.fromisoformat(league["collected"])
    report = {"players": 0, "under_18_left_out": 0, "listed_by_two_clubs": [], "scorers_not_in_a_squad": []}
    scorers = list(league["scorers"])
    times = Counter(p["wikidata"] for players in league["squads"].values() for p in players if p["wikidata"])
    known = {p.external_ids["egypt"]: p for p in db.execute(
        select(Player).where(Player.external_ids.has_key("egypt"))).scalars()}
    consented = set(db.execute(select(Consent.player_id).where(Consent.granted_by == GRANTED_BY)).scalars())
    links = {(x.player_id, x.organization_id): x for x in db.execute(select(PlayerOrganization).where(
        PlayerOrganization.organization_id.in_([o.id for o in orgs.values()]))).scalars()}
    current, seen = set(), set()
    for club, players in league["squads"].items():
        for row in players:
            if not sources.is_adult(row["born"], collected):
                report["under_18_left_out"] += 1
                continue
            if times[row["wikidata"]] > 1:
                report["listed_by_two_clubs"].append(f"{row['name']} ({club})")
                continue
            key = row["wikidata"] or f"{club}:{row['name']}"
            if key in seen:  # two team-mates with one name
                key = f"{key}:{row['shirt']}"
            seen.add(key)
            player = known.get(key) or Player(id=uuid.uuid4(), external_ids={"egypt": key}, status="active")
            player.full_name = row["name"]
            player.date_of_birth = date.fromisoformat(row["born"]) if row["born"] else None
            player.is_minor, player.sex, player.primary_sport, player.tier = False, "male", "football", "pro"
            # Other nations keep no code: the source's three letters are not the platform's two.
            player.is_egypt_eligible = row["nation"] in EGYPT
            player.nationality = ["EG"] if player.is_egypt_eligible else []
            # Only a goalkeeper's group is also a position; the rest keep none rather than a guess.
            player.position = "GK" if row["group"] == "goalkeeper" else None
            db.add(player)
            db.flush()
            if player.id not in consented:
                for purpose in (ConsentPurpose.DATA_STORAGE, ConsentPurpose.ANALYTICS, ConsentPurpose.SCOUTING_VISIBILITY):
                    db.add(Consent(id=uuid.uuid4(), player_id=player.id, purpose=purpose.value, granted=True,
                                   granted_by=GRANTED_BY, valid_from=collected))
            pair = (player.id, orgs[club].id)
            current.add(pair)
            link = links.get(pair) or PlayerOrganization(id=uuid.uuid4(), player_id=pair[0], organization_id=pair[1],
                                                         role="player", start_date=span[0])
            link.end_date, link.shirt_number = None, row["shirt"]
            db.add(link)
            # By name or page: one player can be shown under two names, or have two page titles.
            scorer = next((s for s in scorers if s["club"] == club
                           and (s["name"] == row["name"] or s["page"] == row["page"])), None)
            metrics = {"position_group": row["group"]}
            if scorer:
                scorers.remove(scorer)
                metrics["goals"] = scorer["goals"]
            db.add(PerformanceEntry(
                id=uuid.uuid4(), player_id=player.id, sport="football", period_type="squad_listing",
                period_start=span[0], period_end=span[1], organization_id=orgs[club].id,
                event=f"{COMPETITION} {league['season']}", metrics=_checked(metrics, schema), schema_ref=schema,
                source=SOURCE, is_validated=True))
            report["players"] += 1
    for pair, link in links.items():
        if pair not in current and link.end_date is None:
            link.end_date = collected
    report["scorers_not_in_a_squad"] = [f"{s['name']} ({s['club']})" for s in scorers]
    return report


def write(db: Session, league: dict) -> dict:
    """Everything `league` holds, in the caller's transaction. Returns the load report."""
    home = sports.registry()["football"].club_home
    season = sources.season(league["matches"])
    for model in (PerformanceEntry, TeamSeasonStat, Match, Fixture):
        db.execute(delete(model).where(model.source == SOURCE))
    orgs = _clubs(db, set(season).union(*league["past"].values()))
    days = [date.fromisoformat(m["date"]) for m in league["matches"]]
    span = (min(days), max(days))

    def team_season(label: str, period: tuple[date, date], rows: dict[str, dict]) -> None:
        for key, metrics in rows.items():
            db.add(TeamSeasonStat(
                organization_id=orgs[key].id, sport="football", competition=COMPETITION, season=label,
                period_start=period[0], period_end=period[1], schema_ref=home.team_period,
                metrics=_checked(metrics, home.team_period), source=SOURCE))

    team_season(league["season"], span, season)
    for label, rows in league["past"].items():
        year = int(label[:4])
        # The table gives no dates, so the season's year is used.
        team_season(label, (date(year, 7, 1), date(year + 1, 6, 30)), {
            k: r | {"matches": r["wins"] + r["draws"] + r["losses"], "points": 3 * r["wins"] + r["draws"]}
            for k, r in rows.items()})
    for m in league["matches"]:
        sides = [_checked({"goals": m[f"{s}_goals"]}, home.match_period) for s in ("home", "away")]
        db.add(Match(
            sport="football", competition=COMPETITION, season=league["season"],
            # The day is what the sources agree on; the hour is not kept.
            kickoff=datetime.combine(date.fromisoformat(m["date"]), datetime.min.time(), timezone.utc),
            home_organization_id=orgs[m["home"]].id, away_organization_id=orgs[m["away"]].id,
            home_score=m["home_goals"], away_score=m["away_goals"], schema_ref=home.match_period,
            home_metrics=sides[0], away_metrics=sides[1], source=SOURCE, external_id=m["id"]))
    for m in league["fixtures"]:
        db.add(Fixture(
            sport="football", competition=COMPETITION, season=league["season"], day=date.fromisoformat(m["date"]),
            home_organization_id=orgs[m["home"]].id, away_organization_id=orgs[m["away"]].id, source=SOURCE,
            external_id=m["id"]))
    report = _squads(db, league, orgs, span, home.squad_period)
    return {"season": league["season"], "clubs": len(season), "matches": len(league["matches"]),
            "fixtures": len(league["fixtures"]), **report}


def load(league: dict, database_url: str) -> dict:
    with Session(create_engine(database_url, future=True)) as db:
        report = write(db, league)
        db.commit()
    return report


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args(argv)
    league = json.loads((args.out_dir / "league.json").read_text(encoding="utf-8"))
    print(json.dumps(load(league, args.database_url), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
