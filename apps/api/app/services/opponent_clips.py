"""Clips of the opponents, for the next opponent page (docs/decisions/0022-opponent-clips.md).

A clip belongs to the academy whose coach cut it. Its coaches share it; for anybody else, the
opponent first of all, it does not exist. Any club of the league but their own can be clipped, so
work on a later opponent is ready when that match comes.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.fixture import Fixture
from app.models.opponent_clip import OpponentClip
from app.models.organization import Organization
from app.models.user import User
from app.models.video_analysis import VideoAnalysis
from app.models.video_mark import VideoMark
from app.models.video_upload import VideoUpload
from app.services import club_home, video, video_marks
from app.services.access import Caller
from app.services.video import NotFound, Refused

MOST = 200  # clips of one academy about one club
LEAST_SECONDS, MOST_SECONDS = 1.0, 180.0
# A saved moment is shown with a little before it and after it. A shot has no second time.
BEFORE, AFTER = 3.0, 3.0


def opponents(db: Session, caller: Caller, today: date | None = None) -> list[dict]:
    """The league's other clubs by name, the next one to play first."""
    try:
        league = club_home.options(db, caller)
        mine = club_home.own_club(db, caller)
        season, _, table = club_home.opened(db, caller, uuid.UUID(mine)) if mine else (None, None, [])
    except club_home.NotFound:
        return []
    called = {str(k): v for k, v in club_home.names(db, table).items()}
    coming = db.execute(select(Fixture).where(
        Fixture.season == season, Fixture.competition == league["competition"], Fixture.day >= (today or date.today()),
        or_(Fixture.home_organization_id == uuid.UUID(mine), Fixture.away_organization_id == uuid.UUID(mine)),
    ).order_by(Fixture.day, Fixture.external_id)).scalars().first() if mine else None
    following = {str(coming.home_organization_id), str(coming.away_organization_id)} - {mine} if coming else set()
    return sorted(({"id": k, "name": v, "next": k in following} for k, v in called.items() if k != mine),
                  key=lambda c: (not c["next"], c["name"]))


def _about(db: Session, caller: Caller, opponent_id: uuid.UUID) -> None:
    if str(opponent_id) not in {c["id"] for c in opponents(db, caller)}:
        raise NotFound("No such opponent in your league.")


def listed(db: Session, caller: Caller, opponent_id: uuid.UUID) -> list[dict]:
    """The academy's clips of one opponent, newest first."""
    _about(db, caller, opponent_id)
    rows = db.execute(
        select(OpponentClip, VideoUpload, VideoMark, VideoAnalysis, User.full_name)
        .outerjoin(VideoUpload, VideoUpload.id == OpponentClip.video_upload_id)
        .outerjoin(VideoMark, VideoMark.id == OpponentClip.video_mark_id)
        .outerjoin(VideoAnalysis, VideoAnalysis.id == VideoMark.video_analysis_id)
        .outerjoin(User, User.id == OpponentClip.created_by_user_id)
        .where(OpponentClip.organization_id == caller.organization_id, OpponentClip.opponent_id == opponent_id,
               or_(OpponentClip.video_upload_id.is_not(None), video.open_to(caller)))
        .order_by(OpponentClip.created_at.desc(), OpponentClip.id)).all()
    return [_shown(clip, upload, mark, analysis, author) for clip, upload, mark, analysis, author in rows]


def _shown(clip: OpponentClip, upload: VideoUpload | None, mark: VideoMark | None, analysis: VideoAnalysis | None,
           author: str | None) -> dict:
    out = {"id": str(clip.id), "phase": clip.phase, "note": clip.note, "author": author,
           "created_at": clip.created_at, "upload_id": None, "video_id": None, "source": None, "played_on": None,
           "kind": None, "verdict": None}
    if upload is not None:
        return out | {"upload_id": str(upload.id), "title": upload.title, "played_on": upload.played_on,
                      "start": clip.start, "end": clip.end}
    last = mark.arrive if mark.arrive is not None else mark.kick
    return out | {"video_id": str(analysis.id), "title": analysis.title, "source": analysis.source,
                  "start": max(0.0, mark.kick - BEFORE), "end": min(analysis.duration_seconds, last + AFTER),
                  # A reading somebody called wrong is not repeated beside the clip.
                  **({"kind": mark.reading["kind"], "verdict": mark.reading["verdict"]} if mark.was_right is not False else {})}


def _room(db: Session, caller: Caller, opponent_id: uuid.UUID) -> None:
    # Locked, so two saves at once cannot both take the last place or save one moment twice.
    db.execute(select(Organization.id).where(Organization.id == caller.organization_id).with_for_update())
    count = db.scalar(select(func.count()).select_from(OpponentClip).where(
        OpponentClip.organization_id == caller.organization_id, OpponentClip.opponent_id == opponent_id))
    if count >= MOST:
        raise Refused(f"You already have {MOST} clips of this club. Remove some to add more.")


def cut(db: Session, caller: Caller, opponent_id: uuid.UUID, upload_id: uuid.UUID, start: float, end: float,
        phase: str, note: str) -> OpponentClip:
    """Keep a stretch of a video the academy sent in."""
    _about(db, caller, opponent_id)
    upload = db.scalar(select(VideoUpload).where(VideoUpload.id == upload_id,
                                                 VideoUpload.organization_id == caller.organization_id))
    if upload is None:
        raise NotFound("No such upload.")
    if upload.status == "receiving":
        raise Refused("This video has not arrived yet.")
    if not LEAST_SECONDS <= end - start <= MOST_SECONDS:
        raise Refused(f"A clip is between {LEAST_SECONDS:g} second and {MOST_SECONDS / 60:g} minutes long.")
    _room(db, caller, opponent_id)
    clip = OpponentClip(organization_id=caller.organization_id, opponent_id=opponent_id, created_by_user_id=caller.user_id,
                        video_upload_id=upload.id, start=start, end=end, phase=phase, note=note)
    db.add(clip)
    db.flush()
    return clip


def from_mark(db: Session, caller: Caller, opponent_id: uuid.UUID, mark_id: uuid.UUID, phase: str, note: str) -> OpponentClip:
    """Keep a saved moment of the match video. The same moment again only changes what is said about it."""
    _about(db, caller, opponent_id)
    mark = db.scalar(select(VideoMark).join(VideoAnalysis, VideoAnalysis.id == VideoMark.video_analysis_id).where(
        VideoMark.id == mark_id, video_marks.shared(caller), video.open_to(caller)))
    if mark is None:
        raise NotFound("No such saved moment.")
    _room(db, caller, opponent_id)
    clip = db.scalar(select(OpponentClip).where(
        OpponentClip.organization_id == caller.organization_id, OpponentClip.opponent_id == opponent_id,
        OpponentClip.video_mark_id == mark.id))
    if clip is None:
        clip = OpponentClip(organization_id=caller.organization_id, opponent_id=opponent_id,
                            created_by_user_id=caller.user_id, video_mark_id=mark.id)
        db.add(clip)
    clip.phase, clip.note = phase, note
    db.flush()
    return clip


def remove(db: Session, caller: Caller, opponent_id: uuid.UUID, clip_id: uuid.UUID) -> None:
    """Any coach of the academy, as with its uploads. The video it was cut from stays."""
    clip = db.scalar(select(OpponentClip).where(
        OpponentClip.id == clip_id, OpponentClip.opponent_id == opponent_id,
        OpponentClip.organization_id == caller.organization_id))
    if clip is None:
        raise NotFound("No such clip.")
    db.delete(clip)
    db.flush()
