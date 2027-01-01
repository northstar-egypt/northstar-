"""Match video analysis: what one fixed camera measured (ml/vision, loaded by data/pipelines/video).

GET /video lists the analysed clips; GET /video/{id} is one clip's report, with the sport
module's names and units for every number so the screen draws from config, and the ball's path,
possession and passes when the clip has them (with how they graded, when they were graded). Coaches (who film
their matches), scouts and federation staff may read them; player accounts may not.

PUT and DELETE /video/{id}/tracks/{track}/player say which player a tracked person is, and take
that back: a coach, for their own academy's players. GET /players/{id}/video is the clips a player
is named on (services/video.py).

GET /video/{id}/file is the video itself, for a clip whose file is on this server, to whoever may
open the clip. GET /video/{id}/replay is where every tracked player was over part of the clip, and
GET /video/{id}/moment reads one action somebody marked on it, a pass, a run, a lost ball or a shot:
first whether it opened the other team up at all, then what the players did. GET /video/{id}/freeze
reads a paused moment, and GET /video/{id}/movement is what the tracks say with nobody marking
anything (ml/vision/reading.py and movement.py; each is graded by its own evaluate_ file).

A coach sends their own match video with POST /video/uploads (what it is, and the pitch points they
marked on it), then PUT /video/uploads/{id}/file (the file). GET /video/uploads is their academy's
uploads and what one needs; DELETE takes one back with everything made from it
(services/video_upload.py). GET /video/uploads/{id}/file plays one back to the same coaches.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi import status as http_status
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import sports
from app.db import get_db
from app.deps import current_user
from app.models.video_analysis import VideoAnalysis
from app.models.video_mark import VideoMark
from app.models.video_upload import VideoUpload
from app.schemas.core import CamelModel
from app.services import forecast  # noqa: F401  (puts ml/ on the path)
from app.services import video as video_service
from app.services import video_marks
from app.services import video_upload as uploads
from app.services.access import Caller

from ml.vision import moments, movement, reading, space  # noqa: E402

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
    # Whether the clip kept where its players were over time (reports made before the replay did not).
    has_replay: bool
    # Whether the video itself can be played, and drawn on.
    has_video: bool


class ReplayTrackOut(CamelModel):
    track: int
    team: int
    role: str
    start: int  # the first sample's number, counted from the clip's start
    xy: list[tuple[float, float] | None]  # null where the player was not seen


class MomentGradeOut(CamelModel):
    """How often the answers matched the hand-drawn players, and what followed the verdicts
    (ml/vision/reading.py, GRADED)."""

    actions: int
    clicks: int
    verdict_given: float
    verdict_right: float
    calm_clicks: int
    calm_called_dangerous: int
    shot_after_opened: float
    shot_after_calm: float


class ViewOut(CamelModel):
    """Where the grass is in the picture (ml/vision/pitch.py, picture_grid)."""

    frame: tuple[int, int]
    x: tuple[float, float, int]
    y: tuple[float, float, int]
    pixels: list[tuple[float, float] | None]


class ClothesOut(CamelModel):
    """Colours read from the picture (ml/vision/kits.py), as #rrggbb. What could not be read is null."""

    shirt: str | None = None
    shorts: str | None = None
    socks: str | None = None


class KitOut(ClothesOut):
    team: int
    keeper: ClothesOut


class SpaceOut(CamelModel):
    """Who would get to each patch of the pitch first, at every sample (ml/vision/space.py)."""

    cols: int
    rows: int
    step: float
    first: int  # the first frame's number, counted from the clip's start
    frames: list[str | None]  # 36 levels, 0 to z, row by row: 0 surely team 1's, z surely team 0's
    passes: int
    owner_got_it: float
    closest_got_it: float


class ReplayOut(CamelModel):
    step: float
    view: ViewOut | None = None
    tracks: list[ReplayTrackOut]
    kits: list[KitOut] = []
    grade: MomentGradeOut


class PressureOut(CamelModel):
    track: int
    metres: float
    free: bool


class PaceOut(CamelModel):
    track: int
    kmh: float
    defender: int
    defender_kmh: float
    metres_apart: float
    faster: bool


class OptionOut(CamelModel):
    """One teammate the player on the ball could have passed to."""

    track: int
    chance: float  # that the pass arrives
    danger: float  # of a shot within ten seconds, had they got it there
    space: float  # metres to the nearest defender
    metres: float
    offside: bool  # when the ball was played
    on: bool
    better: bool


class ShotOut(CamelModel):
    xg: float
    metres: float
    angle: int
    in_the_way: int


class MomentOut(CamelModel):
    """One marked action. Everything the tracks cannot say is null, the verdict too when a slightly
    different click would have changed it."""

    kind: Literal["pass", "carry", "lost", "shot"]
    first: int
    second: int | None
    kick: float
    arrive: float | None
    verdict: Literal["opened", "threat", "forward", "calm", "exposed"] | None
    agree: float | None
    before: float | None
    after: float | None
    pressure: PressureOut | None
    pace: PaceOut | None
    options: list[OptionOut]
    shot: ShotOut | None
    metres: float | None
    forward: float | None
    behind_ball: int | None
    won: float | None  # metres from the goal of the team that lost it
    attacks_right: bool | None  # the first player's team
    offside_line: float | None  # metres along the pitch, when the ball was played


class MarkIn(CamelModel):
    """A moment to keep. Only the marks: the server reads them again itself."""

    first: Annotated[int, Field(ge=0, le=1_000_000)]
    second: Annotated[int | None, Field(ge=0, le=1_000_000)] = None
    kick: Annotated[float, Field(ge=0, le=100_000, allow_inf_nan=False)]
    arrive: Annotated[float | None, Field(ge=0, le=100_000, allow_inf_nan=False)] = None
    was_right: bool | None = None


class RightIn(CamelModel):
    was_right: bool | None


class MarkOut(CamelModel):
    id: str
    mine: bool
    first: int
    second: int | None
    kick: float
    arrive: float | None
    kind: Literal["pass", "carry", "lost", "shot"]
    verdict: Literal["opened", "threat", "forward", "calm", "exposed"] | None
    xg: float | None
    was_right: bool | None


class MarkTotalOut(CamelModel):
    track: int
    passes: int
    opened: int
    runs: int
    lost: int
    shots: int
    forward_m: float
    danger_added: float
    xg: float
    xa: float


class MarksOut(CamelModel):
    marks: list[MarkOut]
    totals: list[MarkTotalOut]


class GapOut(CamelModel):
    metres: float
    between: tuple[int, int]


class TeamFreezeOut(CamelModel):
    team: int
    players: int
    outline: list[tuple[float, float]]
    width: float
    depth: float
    area: int
    back: list[int]
    gap: GapOut | None


class FreezeOut(CamelModel):
    t: float
    teams: list[TeamFreezeOut]
    holder: int | None
    danger: float | None
    options: list[OptionOut]
    attacks_right: bool | None
    offside_line: float | None


class MoverOut(CamelModel):
    track: int
    team: int
    room_m: float | None
    final_third: float | None


class SprintOut(CamelModel):
    track: int
    team: int
    start: float
    t: float
    kmh: float


class MovementOut(CamelModel):
    players: list[MoverOut]
    sprints: list[SprintOut]
    sprints_checked: int
    sprints_real: int
    room_off_m: float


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
    # Without the replay, which is megabytes for a whole match and not shown here.
    rows = db.execute(
        select(VideoAnalysis.id, VideoAnalysis.title, VideoAnalysis.source, VideoAnalysis.start_seconds,
               VideoAnalysis.duration_seconds, VideoAnalysis.report.op("-")("replay").op("-")("view").label("report"))
        .where(video_service.open_to(caller)).order_by(VideoAnalysis.title))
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
        has_replay=bool(r.get("replay", {}).get("tracks")),
        has_video=bool(r.get("view")) and video_service.file_of(v) is not None,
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


def upload_error(error: Exception) -> HTTPException:
    code = {video_service.NotFound: http_status.HTTP_404_NOT_FOUND,
            uploads.TooLarge: 413,
            uploads.Off: http_status.HTTP_503_SERVICE_UNAVAILABLE}.get(type(error), http_status.HTTP_409_CONFLICT)
    return HTTPException(status_code=code, detail=str(error))


UPLOAD_ERRORS = (video_service.NotFound, video_service.Refused, uploads.TooLarge, uploads.Off)


def upload_out(u: VideoUpload) -> UploadOut:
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
        uploads=[upload_out(u) for u in uploads.listed(db, caller)])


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
        raise upload_error(error) from None
    db.commit()
    return upload_out(made)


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
        raise upload_error(error) from None
    await run_in_threadpool(db.commit)
    return await run_in_threadpool(upload_out, done)


def video_file(path: Path) -> FileResponse:
    """A video, in the parts a player asks for (HTTP ranges)."""
    return FileResponse(path, media_type="video/mp4", headers={
        "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.get("/video/uploads/{upload_id}/file", response_class=FileResponse)
def play_upload(upload_id: uuid.UUID, db: Session = Depends(get_db),
                caller: Caller = Depends(require_uploading)) -> FileResponse:
    """A video the academy sent in, played back to its own coaches."""
    try:
        path = uploads.file_of(db, caller, upload_id)
    except UPLOAD_ERRORS as error:
        raise upload_error(error) from None
    db.commit()  # hold no connection for as long as somebody watches
    return video_file(path)


@router.delete("/video/uploads/{upload_id}", status_code=http_status.HTTP_204_NO_CONTENT, response_model=None)
def remove_upload(upload_id: uuid.UUID, db: Session = Depends(get_db),
                  caller: Caller = Depends(require_uploading)) -> None:
    """Take a video back: the file, its analysis, and the numbers it gave named players."""
    try:
        file = uploads.remove(db, caller, upload_id)
    except UPLOAD_ERRORS as error:
        raise upload_error(error) from None
    db.commit()
    if file is not None:
        file.unlink(missing_ok=True)


@router.get("/video/{video_id}", response_model=VideoDetailOut)
def get_video(video_id: uuid.UUID, db: Session = Depends(get_db),
              caller: Caller = Depends(require_video)) -> VideoDetailOut:
    return _detail(db, caller, video_id)


def _found(db: Session, caller: Caller, video_id: uuid.UUID) -> VideoAnalysis:
    try:
        return video_service.find(db, caller, video_id)
    except video_service.NotFound as error:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail=str(error)) from None


def _replay(clip: VideoAnalysis) -> dict:
    replay = clip.report.get("replay")
    if not replay or not replay["tracks"]:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="This clip has no replay.")
    return replay


@router.get("/video/{video_id}/file", response_class=FileResponse)
def get_file(video_id: uuid.UUID, db: Session = Depends(get_db),
             caller: Caller = Depends(require_video)) -> FileResponse:
    """The clip's video, in the parts a player asks for (HTTP ranges)."""
    path = video_service.file_of(_found(db, caller, video_id))
    db.commit()  # hold no connection for as long as somebody watches
    if path is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="The video itself is not on this server.")
    return video_file(path)


Seconds = Annotated[float, Query(ge=0, le=36000, allow_inf_nan=False)]
Track = Annotated[int, Query(ge=0, le=1_000_000)]


@router.get("/video/{video_id}/replay", response_model=ReplayOut)
def get_replay(video_id: uuid.UUID, start: Seconds = 0.0,
               seconds: Annotated[float, Query(gt=0, le=120, allow_inf_nan=False)] = 60.0,
               db: Session = Depends(get_db), caller: Caller = Depends(require_video)) -> ReplayOut:
    """Where every tracked player was, for up to two minutes of the clip."""
    clip = _found(db, caller, video_id)
    replay = _replay(clip)
    return ReplayOut(step=replay["step"], view=clip.report.get("view"), grade=MomentGradeOut(**reading.GRADED),
                     kits=replay.get("kits", []),
                     tracks=[ReplayTrackOut(**t) for t in moments.window(replay, start, seconds)])


def _size(clip: VideoAnalysis) -> tuple[float, float]:
    pitch = _pitch(clip.report)
    return pitch["pitch_length"], pitch["pitch_width"]


@router.get("/video/{video_id}/moment", response_model=MomentOut)
def read_moment(video_id: uuid.UUID, first: Track, kick: Seconds, second: Track | None = None,
                arrive: Seconds | None = None, db: Session = Depends(get_db),
                caller: Caller = Depends(require_video)) -> MomentOut:
    """What one marked action was. The second player says which: a teammate, a pass; the same player, a
    run with the ball; an opponent, a lost ball; nobody, a shot. Nothing is stored."""
    clip = _found(db, caller, video_id)
    try:
        return MomentOut(**reading.read(_replay(clip), _size(clip), first, kick, second, arrive))
    except reading.NotAMoment as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


def _marks(db: Session, caller: Caller, clip: VideoAnalysis) -> MarksOut:
    kept = video_marks.of_clip(db, caller, clip)
    # Tracks this caller knows to be one player count together.
    stands: dict[str, int] = {}
    same = {track: stands.setdefault(name["player_id"], track)
            for track, name in sorted(video_service.names(db, caller, clip)[0].items()) if name["player_id"]}
    return MarksOut(
        marks=[MarkOut(id=str(m.id), mine=m.user_id == caller.user_id, first=m.first_track, second=m.second_track,
                       kick=m.kick, arrive=m.arrive, kind=m.reading["kind"], verdict=m.reading["verdict"],
                       xg=m.reading["xg"], was_right=m.was_right) for m in kept],
        totals=[MarkTotalOut(**row) for row in video_marks.totals(kept, same)])


@router.get("/video/{video_id}/marks", response_model=MarksOut)
def list_marks(video_id: uuid.UUID, db: Session = Depends(get_db),
               caller: Caller = Depends(require_video)) -> MarksOut:
    """The moments the caller and their organisation kept from this clip, and each player's totals."""
    return _marks(db, caller, _found(db, caller, video_id))


@router.post("/video/{video_id}/marks", response_model=MarksOut)
def keep_mark(video_id: uuid.UUID, body: MarkIn, db: Session = Depends(get_db),
              caller: Caller = Depends(require_video)) -> MarksOut:
    """Keep one marked moment. Keeping it again changes nothing but the caller's verdict."""
    clip = _found(db, caller, video_id)
    try:
        said = reading.read(_replay(clip), _size(clip), body.first, body.kick, body.second, body.arrive)
        video_marks.keep(db, caller, clip, said, body.was_right)
    except reading.NotAMoment as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except video_service.Refused as error:
        raise HTTPException(status_code=http_status.HTTP_409_CONFLICT, detail=str(error)) from None
    db.commit()
    return _marks(db, caller, clip)


def _own_mark(db: Session, caller: Caller, clip: VideoAnalysis, mark_id: uuid.UUID) -> VideoMark:
    try:
        return video_marks.own(db, caller, clip, mark_id)
    except video_service.NotFound as error:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail=str(error)) from None


@router.put("/video/{video_id}/marks/{mark_id}", response_model=MarksOut)
def judge_mark(video_id: uuid.UUID, mark_id: uuid.UUID, body: RightIn, db: Session = Depends(get_db),
               caller: Caller = Depends(require_video)) -> MarksOut:
    """Say whether the reading of your own saved moment was right."""
    clip = _found(db, caller, video_id)
    _own_mark(db, caller, clip, mark_id).was_right = body.was_right
    db.commit()
    return _marks(db, caller, clip)


@router.delete("/video/{video_id}/marks/{mark_id}", response_model=MarksOut)
def remove_mark(video_id: uuid.UUID, mark_id: uuid.UUID, db: Session = Depends(get_db),
                caller: Caller = Depends(require_video)) -> MarksOut:
    """Take one of your own saved moments away."""
    clip = _found(db, caller, video_id)
    db.delete(_own_mark(db, caller, clip, mark_id))
    db.commit()
    return _marks(db, caller, clip)


@router.get("/video/{video_id}/freeze", response_model=FreezeOut)
def read_freeze(video_id: uuid.UUID, t: Seconds, holder: Track | None = None, db: Session = Depends(get_db),
                caller: Caller = Depends(require_video)) -> FreezeOut:
    """A paused moment: each team's shape and, for the player said to have the ball, who was free."""
    clip = _found(db, caller, video_id)
    try:
        return FreezeOut(**reading.freeze(_replay(clip), _size(clip), t, holder))
    except reading.NotAMoment as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.get("/video/{video_id}/space", response_model=SpaceOut)
def get_space(video_id: uuid.UUID, start: Seconds = 0.0,
              seconds: Annotated[float, Query(gt=0, le=120, allow_inf_nan=False)] = 60.0,
              db: Session = Depends(get_db), caller: Caller = Depends(require_video)) -> SpaceOut:
    """Which team owns which part of the pitch, for up to two minutes of the clip."""
    clip = _found(db, caller, video_id)
    return SpaceOut(**space.over_time(_replay(clip), _size(clip), start, seconds), **space.GRADED)


@router.get("/video/{video_id}/movement", response_model=MovementOut)
def get_movement(video_id: uuid.UUID, db: Session = Depends(get_db),
                 caller: Caller = Depends(require_video)) -> MovementOut:
    """What every followed player did without the ball, and the clip's sprints."""
    clip = _found(db, caller, video_id)
    replay = _replay(clip)
    return MovementOut(players=movement.players(replay, _size(clip)), sprints=movement.sprints(replay),
                       sprints_checked=movement.GRADED["sprints"], sprints_real=movement.GRADED["sprints_real"],
                       room_off_m=movement.GRADED["room_off_m"])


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
