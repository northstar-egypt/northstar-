"""Scout cases: one organisation's file on one player. See app/services/cases.py.

A case is always addressed by the player and read for the caller's own organisation, so there is
no case id in any path to guess at.
"""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status as http_status
from pydantic import Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.enums import CaseVerdict
from app.routers.scout import PlayerCardOut, require_scouting
from app.schemas.core import CamelModel
from app.services import cases, scout_home
from app.services.access import Caller

router = APIRouter(tags=["cases"])


class CheckOut(CamelModel):
    key: str
    label: str
    # ok, open or unknown
    state: str
    detail: str


class EntryOut(CamelModel):
    id: str
    kind: str
    # Null when the account that wrote it is gone.
    author: str | None = None
    mine: bool
    written_on: str
    body: str
    watched_on: str | None = None
    match_label: str | None = None
    rating: int | None = None
    verdict: str | None = None


class CaseOut(CamelModel):
    # watch, check, decide or decided
    step: str
    reports_wanted: int
    opened_by: str | None = None
    opened_on: str
    found_via: str
    found_reason: str
    checks: list[CheckOut]
    entries: list[EntryOut]


class PlayerCaseOut(CamelModel):
    organization: str | None = None
    can_open: bool
    case: CaseOut | None = None


class CaseListItemOut(PlayerCardOut, CaseOut):
    pass


class CaseListOut(CamelModel):
    organization: str | None = None
    cases: list[CaseListItemOut]
    # Cases on players the caller can no longer see (consent withdrawn, record merged away).
    withheld: int


class ReportIn(CamelModel):
    watched_on: date
    match_label: str | None = Field(default=None, max_length=cases.LABEL_MAX)
    rating: int = Field(ge=1, le=5)
    body: str = Field(max_length=cases.BODY_MAX)


class DecisionIn(CamelModel):
    verdict: CaseVerdict
    reason: str = Field(max_length=cases.BODY_MAX)


@router.get("/cases", response_model=CaseListOut)
def case_list(db: Session = Depends(get_db), caller: Caller = Depends(require_scouting)) -> CaseListOut:
    return CaseListOut.model_validate(cases.listing(db, caller))


@router.get("/players/{player_id}/case", response_model=PlayerCaseOut)
def player_case(
    player_id: uuid.UUID, db: Session = Depends(get_db), caller: Caller = Depends(require_scouting)
) -> PlayerCaseOut:
    """The caller's organisation's case on this player. 404 if the caller may not see them."""
    try:
        return PlayerCaseOut.model_validate(cases.for_player(db, caller, player_id))
    except scout_home.NotVisible:
        raise HTTPException(status_code=404, detail="No such player.") from None


def _write(db: Session, caller: Caller, player_id: uuid.UUID, action) -> PlayerCaseOut:
    try:
        action()
    except scout_home.NotVisible:
        raise HTTPException(status_code=404, detail="No such player.") from None
    except cases.CaseError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    db.commit()
    db.expire_all()
    return PlayerCaseOut.model_validate(cases.for_player(db, caller, player_id))


@router.post("/players/{player_id}/case/reports", response_model=PlayerCaseOut,
             status_code=http_status.HTTP_201_CREATED)
def add_report(
    player_id: uuid.UUID, body: ReportIn,
    db: Session = Depends(get_db), caller: Caller = Depends(require_scouting),
) -> PlayerCaseOut:
    """A report on a match the caller watched. Opens the case if there is none."""
    return _write(db, caller, player_id, lambda: cases.add_report(
        db, caller, player_id, watched_on=body.watched_on, rating=body.rating, body=body.body,
        match_label=body.match_label))


@router.post("/players/{player_id}/case/decisions", response_model=PlayerCaseOut,
             status_code=http_status.HTTP_201_CREATED)
def add_decision(
    player_id: uuid.UUID, body: DecisionIn,
    db: Session = Depends(get_db), caller: Caller = Depends(require_scouting),
) -> PlayerCaseOut:
    """Sign, keep watching or drop, with the reason. Opens the case if there is none."""
    return _write(db, caller, player_id, lambda: cases.decide(
        db, caller, player_id, verdict=body.verdict.value, body=body.reason))
