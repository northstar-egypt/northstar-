"""Match video analysis: what one fixed camera measured (ml/vision, loaded by data/pipelines/video).

GET /video lists the analysed clips; GET /video/{id} is one clip's report, with the sport
module's names and units for every number so the screen draws from config, and the ball's path,
possession and passes when the clip has them (with how they graded, when they were graded). Coaches (who film
their matches), scouts and federation staff may read them; player accounts may not.

PUT and DELETE /video/{id}/tracks/{track}/player say which player a tracked person is, and take
that back: a coach, for their own academy's players. GET /players/{id}/video is the clips a player
is named on (services/video.py).
"""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status as http_status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import sports
from app.db import get_db
from app.deps import current_user
from app.models.video_analysis import VideoAnalysis
from app.schemas.core import CamelModel
from app.services import video as video_service
from app.services.access import Caller

router = APIRouter(tags=["video"])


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


class TrackNameOut(CamelModel):
    # Null when the caller may not open this player's file: somebody is named, and not who.
    player_id: str | None = None
    full_name: str | None = None
    removable: bool


class VideoPlayerOut(CamelModel):
    track: int
    team: int
    role: str
    metrics: dict[str, float]
    mean_xy: list[float]
    heatmap: list[list[int]]
    name: TrackNameOut | None = None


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
    sport: str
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
    # The day of the match: the linked match's, or the day given with the first name.
    played_on: date | None = None
    # Whether this caller may say who a tracked player is.
    can_name: bool


class PlayerClipOut(CamelModel):
    """One player's part of one clip, with what is needed to draw it."""

    video_id: str
    title: str
    source: str
    played_on: date
    duration_seconds: float
    pitch_length: float
    pitch_width: float
    cell: float
    fields: list[FieldOut]
    player: VideoPlayerOut
    accuracy: AccuracyOut | None = None


class TrackNameIn(CamelModel):
    player_id: uuid.UUID
    played_on: date


def _fields(schema_ref: str) -> list[FieldOut]:
    period = sports.period_for(schema_ref)
    if period is None:
        return []
    return [FieldOut(key=k, title=spec.get("title", k), unit=spec.get("x-unit"))
            for k, spec in period.schema["properties"].items()]


@router.get("/video", response_model=list[VideoListItemOut])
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


def _detail(db: Session, caller: Caller, video_id: uuid.UUID) -> VideoDetailOut:
    v = db.get(VideoAnalysis, video_id)
    if v is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="No such video analysis.")
    r = v.report
    pitch = _pitch(r)
    names, played_on = video_service.names(db, caller, v)
    return VideoDetailOut(
        id=str(v.id), sport=v.sport, title=v.title, source=v.source, start_seconds=v.start_seconds,
        duration_seconds=v.duration_seconds, step_seconds=r.get("step_seconds", 0.2), **pitch,
        player_fields=_fields(v.player_schema_ref), team_fields=_fields(v.team_schema_ref),
        players=[VideoPlayerOut(**p, name=names.get(p["track"])) for p in r.get("players", [])],
        teams=[VideoTeamOut(**t) for t in r.get("teams", [])],
        accuracy=AccuracyOut(**r["accuracy"]) if r.get("accuracy") else None,
        ball=BallOut(**r["ball"]) if r.get("ball") else None,
        played_on=played_on, can_name=caller.is_coach and caller.organization_id is not None,
    )


def _pitch(report: dict) -> dict:
    pitch = report.get("pitch", {})
    return {"pitch_length": pitch.get("length", 105.0), "pitch_width": pitch.get("width", 68.0),
            "cell": pitch.get("cell", 5.0)}


@router.get("/video/{video_id}", response_model=VideoDetailOut)
def get_video(video_id: uuid.UUID, db: Session = Depends(get_db),
              caller: Caller = Depends(require_video)) -> VideoDetailOut:
    return _detail(db, caller, video_id)


def require_naming(caller: Caller = Depends(current_user)) -> Caller:
    if not caller.is_coach:
        raise HTTPException(status_code=http_status.HTTP_403_FORBIDDEN,
                            detail="Only a coach can say who a player on the video is.")
    return caller


def _write(db: Session, caller: Caller, video_id: uuid.UUID, action) -> VideoDetailOut:
    try:
        action()
    except video_service.NotFound as error:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail=str(error)) from None
    except video_service.Refused as error:
        raise HTTPException(status_code=http_status.HTTP_409_CONFLICT, detail=str(error)) from None
    db.commit()
    return _detail(db, caller, video_id)


@router.put("/video/{video_id}/tracks/{track}/player", response_model=VideoDetailOut)
def name_track(video_id: uuid.UUID, track: int, body: TrackNameIn, db: Session = Depends(get_db),
               caller: Caller = Depends(require_naming)) -> VideoDetailOut:
    """Say which of the coach's own players this is. Their numbers join that player's record."""
    return _write(db, caller, video_id, lambda: video_service.name_track(
        db, caller, video_id, track, player_id=body.player_id, played_on=body.played_on))


@router.delete("/video/{video_id}/tracks/{track}/player", response_model=VideoDetailOut)
def unname_track(video_id: uuid.UUID, track: int, db: Session = Depends(get_db),
                 caller: Caller = Depends(require_naming)) -> VideoDetailOut:
    """Take the name off, and the numbers off the player's record."""
    return _write(db, caller, video_id, lambda: video_service.unname_track(db, caller, video_id, track))


@router.get("/players/{player_id}/video", response_model=list[PlayerClipOut])
def player_clips(player_id: uuid.UUID, db: Session = Depends(get_db),
                 caller: Caller = Depends(require_video)) -> list[PlayerClipOut]:
    """The clips this player is named on. 404 if the caller may not see them."""
    try:
        rows = video_service.for_player(db, caller, player_id)
    except video_service.NotFound as error:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail=str(error)) from None
    return [
        PlayerClipOut(
            video_id=str(v.id), title=v.title, source=v.source, played_on=row["played_on"],
            duration_seconds=v.duration_seconds, **_pitch(v.report), fields=_fields(v.player_schema_ref),
            player=VideoPlayerOut(**row["track"]),
            accuracy=AccuracyOut(**v.report["accuracy"]) if v.report.get("accuracy") else None,
        )
        for row in rows for v in [row["clip"]]
    ]
