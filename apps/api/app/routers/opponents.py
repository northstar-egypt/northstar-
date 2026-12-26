"""A coach's clips of the clubs they play (app/services/opponent_clips.py).

GET /opponents is the league's other clubs, GET /opponents/{id}/clips the academy's clips of one. POST
there keeps a stretch of an uploaded video or a saved moment. POST /opponents/videos announces a video
that is only for cutting clips from; its file goes to PUT /video/uploads/{id}/file like any other.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status as http_status
from pydantic import Field, StringConstraints
from sqlalchemy.orm import Session

from app.db import get_db
from app.routers.video import UPLOAD_ERRORS, UploadOut, require_uploading, upload_error, upload_out
from app.schemas.core import CamelModel
from app.services import opponent_clips
from app.services import video_upload as uploads
from app.services.access import Caller

router = APIRouter(tags=["opponents"], prefix="/opponents")

Second = Annotated[float, Field(ge=0, le=36000, allow_inf_nan=False)]
Phase = Literal["attack", "defence", "set_piece", "other"]


class OpponentOut(CamelModel):
    id: str
    name: str
    # The club they play next.
    next: bool


class VideoIn(CamelModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    played_on: date
    size_bytes: int = Field(gt=0)


class ClipIn(CamelModel):
    """Either a saved moment, or an upload with a start and an end."""

    phase: Phase
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    mark_id: uuid.UUID | None = None
    upload_id: uuid.UUID | None = None
    start: Second | None = None
    end: Second | None = None


class ClipOut(CamelModel):
    id: str
    phase: Phase
    note: str
    # Null once the account is gone.
    author: str | None = None
    created_at: datetime
    title: str
    played_on: date | None = None
    start: float
    end: float
    # One of the two: which video to play.
    upload_id: str | None = None
    video_id: str | None = None
    # Of a saved moment: where the footage came from, and what the reading said.
    source: str | None = None
    kind: str | None = None
    verdict: str | None = None


def _clips(db: Session, caller: Caller, opponent_id: uuid.UUID) -> list[ClipOut]:
    return [ClipOut.model_validate(c) for c in opponent_clips.listed(db, caller, opponent_id)]


@router.get("", response_model=list[OpponentOut])
def list_opponents(db: Session = Depends(get_db), caller: Caller = Depends(require_uploading)) -> list[OpponentOut]:
    return [OpponentOut(**c) for c in opponent_clips.opponents(db, caller)]


@router.post("/videos", response_model=UploadOut, status_code=http_status.HTTP_201_CREATED)
def start_video(body: VideoIn, db: Session = Depends(get_db),
                caller: Caller = Depends(require_uploading)) -> UploadOut:
    """Announce a video for clips. Any camera will do: nothing is measured on it."""
    try:
        made = uploads.announce(db, caller, title=body.title, played_on=body.played_on, size_bytes=body.size_bytes, camera=None)
    except UPLOAD_ERRORS as error:
        raise upload_error(error) from None
    db.commit()
    return upload_out(made)


@router.get("/{opponent_id}/clips", response_model=list[ClipOut])
def list_clips(opponent_id: uuid.UUID, db: Session = Depends(get_db),
               caller: Caller = Depends(require_uploading)) -> list[ClipOut]:
    try:
        return _clips(db, caller, opponent_id)
    except UPLOAD_ERRORS as error:
        raise upload_error(error) from None


@router.post("/{opponent_id}/clips", response_model=list[ClipOut])
def keep_clip(opponent_id: uuid.UUID, body: ClipIn, db: Session = Depends(get_db),
              caller: Caller = Depends(require_uploading)) -> list[ClipOut]:
    """Keep a clip, and answer with all of them."""
    whole = None not in (body.upload_id, body.start, body.end)
    if (body.mark_id is None) == (body.upload_id is None) or (body.upload_id is not None and not whole):
        raise HTTPException(status_code=422, detail="Send a saved moment, or a video with a start and an end.")
    try:
        if body.mark_id is not None:
            opponent_clips.from_mark(db, caller, opponent_id, body.mark_id, body.phase, body.note)
        else:
            opponent_clips.cut(db, caller, opponent_id, body.upload_id, body.start, body.end, body.phase, body.note)
    except UPLOAD_ERRORS as error:
        raise upload_error(error) from None
    db.commit()
    return _clips(db, caller, opponent_id)


@router.delete("/{opponent_id}/clips/{clip_id}", response_model=list[ClipOut])
def remove_clip(opponent_id: uuid.UUID, clip_id: uuid.UUID, db: Session = Depends(get_db),
                caller: Caller = Depends(require_uploading)) -> list[ClipOut]:
    try:
        opponent_clips.remove(db, caller, opponent_id, clip_id)
        db.commit()
        return _clips(db, caller, opponent_id)
    except UPLOAD_ERRORS as error:
        raise upload_error(error) from None
