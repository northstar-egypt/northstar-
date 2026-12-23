"""Match video analysis: what one fixed camera measured (ml/vision, loaded by data/pipelines/video).

GET /video lists the analysed clips; GET /video/{id} is one clip's report, with the sport
module's names and units for every number so the screen draws from config, and the ball's path,
possession and passes when the clip has them (with how they graded, when they were graded). Coaches (who film
their matches), scouts and federation staff may read them; player accounts may not.

PUT and DELETE /video/{id}/tracks/{track}/player say which player a tracked person is, and take
that back: a coach, for their own academy's players. GET /players/{id}/video is the clips a player
is named on (services/video.py).

A coach sends their own match video with POST /video/uploads (what it is, and the pitch points they
marked on it), then PUT /video/uploads/{id}/file (the file). GET /video/uploads is their academy's
uploads and what one needs; DELETE takes one back with everything made from it
(services/video_upload.py).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi import status as http_status
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import sports
from app.db import get_db
from app.deps import current_user
from app.models.video_analysis import VideoAnalysis
from app.models.video_upload import VideoUpload
from app.schemas.core import CamelModel
from app.services import video as video_service
from app.services import video_upload as uploads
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
    # Uploaded clips: how far the camera map misses the coach's own pitch marks, in metres.
    map_error: float | None = None
    ball: BallOut | None = None
    # The day of the match: the linked match's, or the day given with the first name.
    played_on: date | None = None
    # Whether this caller may say who a tracked player is.
    can_name: bool


class PlayerClipOut(CamelModel):
    """One player's part of one clip, with what is needed to draw it."""

    video_id: str
    # False when the clip belongs to another academy: the reader sees this player's part only.
    can_open: bool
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
def list_videos(db: Session = Depends(get_db), caller: Caller = Depends(require_video)) -> list[VideoListItemOut]:
    rows = db.execute(select(VideoAnalysis).where(video_service.open_to(caller)).order_by(VideoAnalysis.title)).scalars()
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
    try:
        v = video_service.find(db, caller, video_id)
    except video_service.NotFound as error:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail=str(error)) from None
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
        map_error=r.get("pitch", {}).get("map_error_m"),
        played_on=played_on, can_name=caller.is_coach and caller.organization_id is not None,
    )


def _pitch(report: dict) -> dict:
    pitch = report.get("pitch", {})
    return {"pitch_length": pitch.get("length", 105.0), "pitch_width": pitch.get("width", 68.0),
            "cell": pitch.get("cell", 5.0)}


# ---------------------------------------------------------------------------
# Uploading. Declared before /video/{video_id}, which would otherwise read "uploads" as an id.
# ---------------------------------------------------------------------------


class PitchPointOut(CamelModel):
    key: str
    label: str
    required: bool
    # Where it is on the drawing of a pitch, as a share of its length and width.
    x: float
    y: float


class UploadOut(CamelModel):
    id: str
    title: str
    played_on: date
    size_bytes: int
    status: str
    problem: str | None = None
    video_id: str | None = None
    created_at: datetime


class UploadsOut(CamelModel):
    enabled: bool
    max_bytes: int
    points: list[PitchPointOut]
    uploads: list[UploadOut]


Pixel = Annotated[float, Field(ge=0, le=20000, allow_inf_nan=False)]


class UploadIn(CamelModel):
    title: str = Field(min_length=1, max_length=120)
    played_on: date
    size_bytes: int = Field(gt=0)
    pitch_length: float = Field(ge=uploads.LENGTH_M[0], le=uploads.LENGTH_M[1])
    pitch_width: float = Field(ge=uploads.WIDTH_M[0], le=uploads.WIDTH_M[1])
    frame_width: int = Field(ge=640, le=20000)
    frame_height: int = Field(ge=360, le=20000)
    # Point key (see `points` in GET /video/uploads) to [x, y] in the video's own pixels.
    points: dict[str, tuple[Pixel, Pixel]] = Field(max_length=len(uploads.POINTS))


def require_uploading(caller: Caller = Depends(current_user)) -> Caller:
    if not caller.is_coach or caller.organization_id is None:
        raise HTTPException(status_code=http_status.HTTP_403_FORBIDDEN,
                            detail="Only an academy's coaches can upload its match video.")
    return caller


def _upload_error(error: Exception) -> HTTPException:
    code = {video_service.NotFound: http_status.HTTP_404_NOT_FOUND,
            uploads.TooLarge: 413,
            uploads.Off: http_status.HTTP_503_SERVICE_UNAVAILABLE}.get(type(error), http_status.HTTP_409_CONFLICT)
    return HTTPException(status_code=code, detail=str(error))


UPLOAD_ERRORS = (video_service.NotFound, video_service.Refused, uploads.TooLarge, uploads.Off)


def _upload(u: VideoUpload) -> UploadOut:
    return UploadOut(id=str(u.id), title=u.title, played_on=u.played_on, size_bytes=u.size_bytes, status=u.status,
                     problem=u.problem, video_id=str(u.video_analysis_id) if u.video_analysis_id else None,
                     created_at=u.created_at)


@router.get("/video/uploads", response_model=UploadsOut)
def list_uploads(db: Session = Depends(get_db), caller: Caller = Depends(require_uploading)) -> UploadsOut:
    """The academy's uploads, and the pitch points a new one needs."""
    size = (105.0, 68.0)  # only for drawing where each point is
    return UploadsOut(
        enabled=uploads.folder() is not None, max_bytes=uploads.max_bytes(),
        points=[PitchPointOut(key=p.key, label=p.label, required=p.required,
                              x=p.metres(*size)[0] / size[0], y=p.metres(*size)[1] / size[1]) for p in uploads.POINTS],
        uploads=[_upload(u) for u in uploads.listed(db, caller)])


@router.post("/video/uploads", response_model=UploadOut, status_code=http_status.HTTP_201_CREATED)
def start_upload(body: UploadIn, db: Session = Depends(get_db),
                 caller: Caller = Depends(require_uploading)) -> UploadOut:
    """Announce a match video. Send the file to PUT /video/uploads/{id}/file next."""
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Give the match a name.")
    try:
        made = uploads.start(
            db, caller, title=title, played_on=body.played_on, size_bytes=body.size_bytes, length=body.pitch_length,
            width=body.pitch_width, frame=(body.frame_width, body.frame_height),
            points={k: list(v) for k, v in body.points.items()})
    except UPLOAD_ERRORS as error:
        raise _upload_error(error) from None
    db.commit()
    return _upload(made)


@router.put("/video/uploads/{upload_id}/file", response_model=UploadOut)
async def receive_file(upload_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                       caller: Caller = Depends(require_uploading)) -> UploadOut:
    """The video itself, as the raw request body, written to disk as it arrives."""
    try:
        size = await run_in_threadpool(uploads.expected, db, caller, upload_id)
        await run_in_threadpool(db.commit)  # hold no transaction open for the minutes this takes
        await uploads.receive(request.stream(), upload_id, size)
        try:
            done = await run_in_threadpool(uploads.arrived, db, caller, upload_id)
        except video_service.NotFound:  # taken back while it was arriving: keep nothing
            await run_in_threadpool(uploads.path_of(upload_id).unlink, True)
            raise
    except UPLOAD_ERRORS as error:
        raise _upload_error(error) from None
    await run_in_threadpool(db.commit)
    return await run_in_threadpool(_upload, done)


@router.delete("/video/uploads/{upload_id}", status_code=http_status.HTTP_204_NO_CONTENT, response_model=None)
def remove_upload(upload_id: uuid.UUID, db: Session = Depends(get_db),
                  caller: Caller = Depends(require_uploading)) -> None:
    """Take a video back: the file, its analysis, and the numbers it gave named players."""
    try:
        file = uploads.remove(db, caller, upload_id)
    except UPLOAD_ERRORS as error:
        raise _upload_error(error) from None
    db.commit()
    if file is not None:
        file.unlink(missing_ok=True)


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
            video_id=str(v.id), can_open=row["can_open"], title=v.title, source=v.source, played_on=row["played_on"],
            duration_seconds=v.duration_seconds, **_pitch(v.report), fields=_fields(v.player_schema_ref),
            player=VideoPlayerOut(**row["track"]),
            accuracy=AccuracyOut(**v.report["accuracy"]) if v.report.get("accuracy") else None,
        )
        for row in rows for v in [row["clip"]]
    ]
