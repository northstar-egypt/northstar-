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

With `--video` and `--video-dir` (the API's VIDEO_DIR) the clip's own video is copied beside the other
videos, so the screen can play it. It has to start where the analysis starts and be an H.264 MP4, which
every browser plays. The report needs a `view` block for that (stats.py --frame-size).

Reports from outside footage (SoccerTrack) stay on your machine and in your local database. They
are never committed (CLAUDE.md, "No real player data in this repo").
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "apps" / "api"))

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import sports  # noqa: E402
from app.models.video_analysis import VideoAnalysis  # noqa: E402
from app.services.video import file_name, remove_clip  # noqa: E402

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
    found += replay_problems(report)
    view = report.get("view")
    if view is not None and len(view.get("pixels", [])) != view["x"][2] * view["y"][2]:
        found.append("view: the grid of the picture is not the size it says")
    return found


def replay_problems(report: dict) -> list[str]:
    """The optional replay block (ml/vision/moments.py): a real step, teams that exist, and
    positions on or just off the pitch."""
    replay = report.get("replay")
    if replay is None:
        return []
    step = replay.get("step")
    if not isinstance(step, (int, float)) or not 0 < step <= 1:
        return ["replay: the step is not a time between 0 and 1 second"]
    found: list[str] = []
    teams = {t.get("team") for t in report.get("teams", [])}
    pitch = report.get("pitch", {})
    length, width = pitch.get("length", 105.0) + 10, pitch.get("width", 68.0) + 10
    for kit in replay.get("kits", []):
        colours = [w.get(p) for w in (kit, kit.get("keeper", {})) for p in ("shirt", "shorts", "socks")]
        if kit.get("team") not in teams or any(c is not None and not re.fullmatch(r"#[0-9a-f]{6}", str(c)) for c in colours):
            found.append(f"replay: the kit of team {kit.get('team')} is not a team and its colours")
    for t in replay.get("tracks", []):
        if t.get("team") not in teams:
            found.append(f"replay: track {t.get('track')}: team {t.get('team')} is not in the report")
        if t.get("start", -1) < 0:
            found.append(f"replay: track {t.get('track')} starts before the clip")
        if any(p is not None and not (-10 <= p[0] <= length and -10 <= p[1] <= width) for p in t.get("xy", [])):
            found.append(f"replay: track {t.get('track')} leaves the pitch")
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
    return remove_clip(db, old)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--title", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--external-id", required=True)
    parser.add_argument("--start-seconds", type=float, default=0.0)
    parser.add_argument("--match-id", default=None)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--video", type=Path, default=None, help="this clip's own video, to play on the screen")
    parser.add_argument("--video-dir", type=Path, default=None, help="the API's VIDEO_DIR, outside the repository")
    args = parser.parse_args(argv)
    if args.video and not (args.video_dir and args.video.is_file()):
        parser.error("--video needs a file that exists, and --video-dir")
    if args.video_dir and args.video_dir.resolve().is_relative_to(REPO):
        parser.error("--video-dir is inside the repository: videos never go there")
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
    if args.video:
        to = args.video_dir / file_name(args.source, args.external_id)
        to.parent.mkdir(parents=True, exist_ok=True)
        if not (to.exists() and to.samefile(args.video)):
            shutil.copyfile(args.video, to)
        print(f"video: {to}")
    print(f"written: {args.title} ({len(report['players'])} players, {len(report['teams'])} teams)")
    if unnamed:
        print(f"{unnamed} named player(s) have to be named again on the new analysis")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
