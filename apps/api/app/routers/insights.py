"""Match insights: where a club is clearly better or worse than expected, and how sure we are.
See app/services/insights.py and ml/pro/insights.py."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.routers.gaps import require_scouting
from app.schemas.core import CamelModel
from app.services import insights
from app.services.access import Caller

router = APIRouter(tags=["insights"], prefix="/insights")


class InsightClubOut(CamelModel):
    id: str
    name: str


class InsightCompetitionOut(CamelModel):
    name: str
    seasons: list[str]
    clubs: list[InsightClubOut]


class InsightOptionsOut(CamelModel):
    competitions: list[InsightCompetitionOut]


class InsightCardOut(CamelModel):
    key: str
    verdict: str
    sureness: str
    z: float
    headline: str
    body: str
    # Whether cards like it carried on in the evaluation (ml/README.md, "Match insights").
    record: str
    past_only: bool
    actual: float
    expected: float
    sample: int
    sample_unit: str
    window: str
    rank: int | None = None
    of: int | None = None


class InsightMatchOut(CamelModel):
    match_id: str
    date: str
    opponent: str
    at_home: bool
    goals_for: int
    goals_against: int
    xg_for: float
    xg_against: float
    # What the team rating expected before kickoff, from earlier matches only.
    expected_for: float
    expected_against: float


class ClubInsightsOut(CamelModel):
    club: InsightClubOut
    competition: str
    season: str
    seasons: list[str]
    matches_played: int
    window: int
    cards: list[InsightCardOut]
    recent: list[InsightMatchOut]


@router.get("", response_model=InsightOptionsOut)
def insight_options(db: Session = Depends(get_db),
                    caller: Caller = Depends(require_scouting)) -> InsightOptionsOut:
    """Competitions with matches, their seasons and clubs."""
    return InsightOptionsOut.model_validate(insights.options(db))


@router.get("/club/{club_id}", response_model=ClubInsightsOut)
def club_insights(
    club_id: uuid.UUID,
    season: str | None = Query(default=None, description="e.g. 2024/25; the latest by default"),
    db: Session = Depends(get_db),
    caller: Caller = Depends(require_scouting),
) -> ClubInsightsOut:
    """A club's insight cards for a season, clearest first, and its recent matches."""
    try:
        return ClubInsightsOut.model_validate(insights.club(db, club_id, season))
    except insights.NotFound:
        raise HTTPException(status_code=404, detail="No matches for that club and season.") from None
