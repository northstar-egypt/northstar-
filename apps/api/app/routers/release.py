"""Release check: a second opinion before an academy lets a player go. See app/services/release.py."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status as http_status
from pydantic import Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models.enums import ReleaseDecision
from app.schemas.core import CamelModel
from app.services import release
from app.services.access import Caller

router = APIRouter(tags=["release check"])


class OpinionOut(CamelModel):
    available: bool
    # Why there is no opinion. Everything below is null then.
    reason: str | None = None
    headline: str | None = None
    # Whether the matches on record are enough to say anything.
    steady: bool | None = None
    # The place, its range and the share are null unless the headline is a warning.
    # Which fifth of the ranking, 0 the top one.
    group: int | None = None
    rank: int | None = None
    # Where the place usually falls with another set of matches (ml/pathway/places.py).
    rank_low: int | None = None
    rank_high: int | None = None
    pool: int | None = None
    strengths: str | None = None
    points: list[str] = []
    matches: int | None = None
    minutes: int | None = None
    # Of simulated players ranked in this fifth, the share who became professionals, with its range.
    share: float | None = None
    share_low: float | None = None
    share_high: float | None = None


class ReleaseCheckItemOut(CamelModel):
    key: str
    label: str
    # open, unknown or ok
    state: str
    detail: str


class ReleaseDecisionOut(CamelModel):
    decision: ReleaseDecision
    reason: str
    decided_on: date
    decided_by: str | None = None
    # Where the model had the player that day, when the screen showed it.
    rank: int | None = None
    pool: int | None = None


class ReleaseCheckOut(CamelModel):
    player_id: str
    full_name: str
    opinion: OpinionOut
    checks: list[ReleaseCheckItemOut]
    decisions: list[ReleaseDecisionOut]


class ReleaseDecisionIn(CamelModel):
    decision: ReleaseDecision
    reason: str = Field(min_length=1, max_length=1000)


def require_academy_coach(caller: Caller = Depends(current_user)) -> Caller:
    if not caller.is_coach or caller.organization_id is None:
        raise HTTPException(status_code=http_status.HTTP_403_FORBIDDEN,
                            detail="Only a coach of the player's academy can open a release check.")
    return caller


def _read(db: Session, caller: Caller, player_id: uuid.UUID) -> ReleaseCheckOut:
    try:
        return ReleaseCheckOut.model_validate(release.check(db, caller, player_id))
    except release.NotVisible as error:
        raise HTTPException(status_code=404, detail=str(error)) from None


@router.get("/players/{player_id}/release-check", response_model=ReleaseCheckOut)
def release_check(
    player_id: uuid.UUID, db: Session = Depends(get_db), caller: Caller = Depends(require_academy_coach)
) -> ReleaseCheckOut:
    """What the academy may be losing, how sure that is, and what to check first."""
    return _read(db, caller, player_id)


@router.post("/players/{player_id}/release-check/decisions", response_model=ReleaseCheckOut,
             status_code=http_status.HTTP_201_CREATED)
def release_decision(
    player_id: uuid.UUID, body: ReleaseDecisionIn,
    db: Session = Depends(get_db), caller: Caller = Depends(require_academy_coach),
) -> ReleaseCheckOut:
    """Keep, release or wait, with the reason. Saved for the academy's own coaches; nothing else changes."""
    try:
        said = release.decide(db, caller, player_id, decision=body.decision, reason=body.reason)
    except release.NotVisible as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except release.ReleaseError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    db.commit()
    return ReleaseCheckOut.model_validate(said)
