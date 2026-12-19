"""Match video analysis: what one fixed camera measured (ml/vision, loaded by data/pipelines/video).

GET /video lists the analysed clips; GET /video/{id} is one clip's report, with the sport
module's names and units for every number so the screen draws from config, and the ball's path,
possession and passes when the clip has them (with how they graded, when they were graded). Coaches (who film
their matches), scouts and federation staff may read them; player accounts may not.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status as http_status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import sports
from app.db import get_db
from app.deps import current_user
from app.models.video_analysis import VideoAnalysis
from app.schemas.core import CamelModel
from app.services.access import Caller

router = APIRouter(tags=["video"], prefix="/video")


def require_video(caller: Caller = Depends(current_user)) -> Caller:
    if not (caller.is_coach or caller.is_scout or caller.is_federation):
        raise HTTPException(
            status_code=http_status.HTTP_403_FORBIDDEN,
            detail="Match video analysis is open to coaches, scouts and federation staff.",
        )
    return caller


class FieldOut(CamelModel):
    key: str
    title: str
    unit: str | None = None


class TeamSummaryOut(CamelModel):
    team: int
    metrics: dict[str, float]


class VideoListItemOut(CamelModel):
    id: str
    title: str
    source: str
    start_seconds: float
    duration_seconds: float
    players: int
    graded: bool
    teams: list[TeamSummaryOut]


class VideoPlayerOut(CamelModel):
    track: int
    team: int
    role: str
    metrics: dict[str, float]
    mean_xy: list[float]
    heatmap: list[list[int]]


class ShapePointOut(CamelModel):
    t: float
    width: float
    depth: float
    compactness: float
    line_height: float
    centre_x: float
    centre_y: float


class VideoTeamOut(CamelModel):
    team: int
    own_goal_x: float
    metrics: dict[str, float]
    timeline: list[ShapePointOut]
    heatmap: list[list[int]]


class AccuracyOut(CamelModel):
    graded_against: str
    recall: float
    precision: float
    mota: float
    idf1: float
    distance_error_median: float
    top_speed_error_median_ms: float
    line_height_error_median_m: float


class PossessionOut(CamelModel):
    team: int
    share: float


class PassOut(CamelModel):
    t: float
    team: int
    complete: bool
    from_xy: list[float]
    to_xy: list[float]


class BallAccuracyOut(CamelModel):
    graded_against: str
    events: int
    ball_seen_at_events: float
    ball_error_median_m: float | None = None
    possession_team_right: float | None = None
    true_passes: int
    our_passes: int
    matched: int
    precision: float
    recall: float


class BallOut(CamelModel):
    model: str
    sure_passes_only: bool = False  # ball.py --sure: only the passes we are fairly sure of
    searched_frames: int
    seen_frames: int
    path: list[list[float]]  # [seconds, x metres, y metres]
    possession: list[PossessionOut]
    passes: list[PassOut]
    accuracy: BallAccuracyOut | None = None


class VideoDetailOut(CamelModel):
    id: str
    title: str
    source: str
    start_seconds: float
    duration_seconds: float
    step_seconds: float
    pitch_length: float
    pitch_width: float
    cell: float
    player_fields: list[FieldOut]
    team_fields: list[FieldOut]
    players: list[VideoPlayerOut]
    teams: list[VideoTeamOut]
    accuracy: AccuracyOut | None = None
    ball: BallOut | None = None


def _fields(schema_ref: str) -> list[FieldOut]:
    period = sports.period_for(schema_ref)
    if period is None:
        return []
    return [FieldOut(key=k, title=spec.get("title", k), unit=spec.get("x-unit"))
            for k, spec in period.schema["properties"].items()]


@router.get("", response_model=list[VideoListItemOut])
def list_videos(db: Session = Depends(get_db), _caller: Caller = Depends(require_video)) -> list[VideoListItemOut]:
    rows = db.execute(select(VideoAnalysis).order_by(VideoAnalysis.title)).scalars()
    return [
        VideoListItemOut(
            id=str(v.id), title=v.title, source=v.source, start_seconds=v.start_seconds,
            duration_seconds=v.duration_seconds, players=len(v.report.get("players", [])),
            graded="accuracy" in v.report,
            teams=[TeamSummaryOut(team=t["team"], metrics=t["metrics"]) for t in v.report.get("teams", [])],
        )
        for v in rows
    ]


@router.get("/{video_id}", response_model=VideoDetailOut)
def get_video(video_id: uuid.UUID, db: Session = Depends(get_db),
              _caller: Caller = Depends(require_video)) -> VideoDetailOut:
    v = db.get(VideoAnalysis, video_id)
    if v is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="No such video analysis.")
    r = v.report
    pitch = r.get("pitch", {})
    return VideoDetailOut(
        id=str(v.id), title=v.title, source=v.source, start_seconds=v.start_seconds,
        duration_seconds=v.duration_seconds, step_seconds=r.get("step_seconds", 0.2),
        pitch_length=pitch.get("length", 105.0), pitch_width=pitch.get("width", 68.0), cell=pitch.get("cell", 5.0),
        player_fields=_fields(v.player_schema_ref), team_fields=_fields(v.team_schema_ref),
        players=[VideoPlayerOut(**p) for p in r.get("players", [])],
        teams=[VideoTeamOut(**t) for t in r.get("teams", [])],
        accuracy=AccuracyOut(**r["accuracy"]) if r.get("accuracy") else None,
        ball=BallOut(**r["ball"]) if r.get("ball") else None,
    )
