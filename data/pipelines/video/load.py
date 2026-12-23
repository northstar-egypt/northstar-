"""Load a video analysis report (ml/vision/stats.py) into the platform's database.

    python -m data.pipelines.video.load --report 118577_report.json --source soccertrack \\
        --external-id 118577:0-60 --title "SoccerTrack 118577, first minute" \\
        --database-url postgresql+psycopg://northstar:northstar@localhost:5432/northstar

One report is one row in `video_analysis`. Every tracked player's numbers are checked against the
sport module's `videoPeriods` player schema and every team's shape against its team schema; a
report with any number that fails is not written, and the reasons are printed. Nothing is filled
in: a report without an accuracy block is stored without one, and the screen then says the clip
was not graded.

It can be run again: the row with the same source and external id is replaced. The names coaches
gave its tracked players go with it, because a new analysis numbers its tracks differently and an
old name could land on the wrong player. How many went is printed.

Reports from outside footage (SoccerTrack) stay on your machine and in your local database. They
are never committed (CLAUDE.md, "No real player data in this repo").
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "apps" / "api"))

from sqlalchemy import create_engine, delete, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import sports  # noqa: E402
from app.models.performance_entry import PerformanceEntry  # noqa: E402
from app.models.video_analysis import VideoAnalysis  # noqa: E402

PLAYER_SCHEMA = "football.video_player.v1"
TEAM_SCHEMA = "football.video_team.v1"


def problems(report: dict) -> list[str]:
    """Every reason this report cannot be stored. Empty means it can."""
    found: list[str] = []
    if not report.get("players") or not report.get("teams"):
        found.append("the report has no players or no teams")
    for p in report.get("players", []):
        found += [f"track {p.get('track')}: {msg}" for msg in sports.validate(p.get("metrics", {}), PLAYER_SCHEMA)]
        if p.get("team") not in {t.get("team") for t in report.get("teams", [])}:
            found.append(f"track {p.get('track')}: team {p.get('team')} is not in the report")
    for t in report.get("teams", []):
        found += [f"team {t.get('team')}: {msg}" for msg in sports.validate(t.get("metrics", {}), TEAM_SCHEMA)]
    if "named" in report:
        found.append("the report already names players: names are given in the app, never loaded")
    found += ball_problems(report)
    return found


def ball_problems(report: dict) -> list[str]:
    """The optional ball block (ml/vision/stats.py --ball): shares are shares, teams exist, times
    and positions are numbers in range. A pitch is 105 by 68 m; a ball can be a little off it."""
    ball = report.get("ball")
    if ball is None:
        return []
    found: list[str] = []
    teams = {t.get("team") for t in report.get("teams", [])}
    shares = [p.get("share") for p in ball.get("possession", [])]
    if any(not isinstance(s, (int, float)) or not 0 <= s <= 1 for s in shares):
        found.append("ball: a possession share is not between 0 and 1")
    if shares and abs(sum(shares) - 1) > 0.01:
        found.append("ball: possession shares do not add up to 1")
    for p in [*ball.get("possession", []), *ball.get("passes", [])]:
        if p.get("team") not in teams:
            found.append(f"ball: team {p.get('team')} is not in the report")
    for t, x, y in ball.get("path", []):
        if not (t >= 0 and -10 <= x <= 115 and -10 <= y <= 78):
            found.append(f"ball: point at {t} s is off the pitch ({x}, {y})")
            break
    if not 0 <= ball.get("seen_frames", -1) <= ball.get("searched_frames", -1):
        found.append("ball: seen frames is not between 0 and the frames searched")
    return found


def row(report: dict, *, title: str, source: str, external_id: str,
        start_seconds: float = 0.0, match_id: str | None = None) -> VideoAnalysis:
    timeline = [point["t"] for team in report["teams"] for point in team.get("timeline", [])]
    duration = (max(timeline) - min(timeline)) if len(timeline) > 1 else 0.0
    return VideoAnalysis(
        sport="football", title=title, match_id=match_id, start_seconds=start_seconds,
        duration_seconds=max(duration, report.get("step_seconds", 0.2)),
        player_schema_ref=PLAYER_SCHEMA, team_schema_ref=TEAM_SCHEMA,
        report=report, source=source, external_id=external_id,
    )


def remove(db: Session, source: str, external_id: str) -> int:
    """Delete the stored analysis, and the records of the players named on it. Returns how many."""
    old = db.execute(select(VideoAnalysis).where(VideoAnalysis.source == source,
                                                 VideoAnalysis.external_id == external_id)).scalar_one_or_none()
    if old is None:
        return 0
    entries = list(old.report.get("named", {}).values())
    gone = db.execute(delete(PerformanceEntry).where(PerformanceEntry.id.in_(entries))).rowcount if entries else 0
    db.delete(old)
    db.flush()
    return gone


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--title", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--external-id", required=True)
    parser.add_argument("--start-seconds", type=float, default=0.0)
    parser.add_argument("--match-id", default=None)
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args(argv)
    report = json.loads(args.report.read_text(encoding="utf-8"))
    found = problems(report)
    if found:
        print(f"not written, {len(found)} problem(s):")
        for p in found[:20]:
            print("  " + p)
        return 1
    with Session(create_engine(args.database_url)) as db:
        unnamed = remove(db, args.source, args.external_id)
        db.add(row(report, title=args.title, source=args.source, external_id=args.external_id,
                   start_seconds=args.start_seconds, match_id=args.match_id))
        db.commit()
    print(f"written: {args.title} ({len(report['players'])} players, {len(report['teams'])} teams)")
    if unnamed:
        print(f"{unnamed} named player(s) have to be named again on the new analysis")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
