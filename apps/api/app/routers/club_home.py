"""The club home page (app/services/club_home.py) and the club's next opponent (next_match.py): a coach's own club, or any club for scouts and
federation staff."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.schemas.core import CamelModel
from app.services import club_home, next_match
from app.services.access import Caller

router = APIRouter(tags=["club"], prefix="/clubs")


def require_staff(caller: Caller = Depends(current_user)) -> Caller:
    if not (caller.is_coach or caller.is_scout or caller.is_federation):
        raise HTTPException(status_code=http_status.HTTP_403_FORBIDDEN,
                            detail="Club pages are for coaches, scouts and federation staff.")
    return caller


class ClubChoiceOut(CamelModel):
    id: str
    name: str
    position: int
    points: int


class ClubChoicesOut(CamelModel):
    competition: str | None = None
    season: str | None = None
    clubs: list[ClubChoiceOut]


class ClubRefOut(CamelModel):
    id: str
    name: str


class ClubPlaceOut(ClubRefOut):
    position: int


class RecordOut(CamelModel):
    matches: int
    wins: int
    draws: int
    losses: int
    points: int
    goals_for: int
    goals_against: int
    clean_sheets: int | None = None


class LastSeasonOut(CamelModel):
    season: str
    rank: int
    of: int
    weak: bool


class ClubMetricOut(CamelModel):
    key: str
    label: str
    value: float | None = None
    # 1 is the best in the league; clubs level on a figure share the better rank.
    rank: int | None = None
    of: int
    better: str
    # Bottom third, and top third, of the league.
    weak: bool
    strong: bool
    average: float | None = None
    # The position group that answers it; null when it is not one position's doing.
    group: str | None = None
    # Every club's figure, by club id.
    values: dict[str, float | None]
    last_season: LastSeasonOut | None = None


class ClubPersonOut(CamelModel):
    player_id: str
    full_name: str
    # Null when no birthday is on record.
    age: int | None = None
    # League goals, known for the listed top scorers only. Null is "not known", never zero.
    goals: int | None = None
    club_id: str
    club: str
    can_open: bool


class LookClubOut(ClubPlaceOut):
    value: float
    # Empty for a coach: which clubs to look at, not other clubs' players.
    players: list[ClubPersonOut]


class LookOut(CamelModel):
    """Where to look for what the club lacks."""

    metric: str
    group: str
    scorers: list[ClubPersonOut]
    clubs: list[LookClubOut]


class ClubResultOut(CamelModel):
    date: str
    home: bool
    opponent: str
    scored: int
    conceded: int


class SquadGroupOut(CamelModel):
    group: str
    players: list[ClubPersonOut]


class ClubHomeOut(CamelModel):
    club: ClubRefOut
    competition: str
    season: str
    # The day of the last match counted.
    as_of: str
    position: int
    of: int
    record: RecordOut
    # Weaknesses first, the ones a position answers before the others.
    metrics: list[ClubMetricOut]
    # The last matches, newest first.
    form: list[ClubResultOut]
    looks: list[LookOut]
    squad: list[SquadGroupOut]
    clubs: list[ClubPlaceOut]


class ThereOut(CamelModel):
    """A club's record on its side of this match: at home, or away."""

    home: bool
    matches: int
    wins: int
    draws: int
    losses: int
    scored: int
    conceded: int


class SideOut(ClubPlaceOut):
    points: int
    # Days between its last counted match and this one.
    days_rest: int | None = None
    form: list[ClubResultOut]
    there: ThereOut


class ChancesOut(CamelModel):
    win: float
    draw: float
    loss: float


class GradedOut(CamelModel):
    matches: int
    right: float
    always_home: float


class CompareOut(CamelModel):
    key: str
    club: float | None = None
    opponent: float | None = None
    club_rank: int | None = None
    opponent_rank: int | None = None
    average: float | None = None
    better: str


class NextFactOut(CamelModel):
    """Something that stands out about the opponent. `good` is for whoever plays them."""

    key: str
    good: bool
    n: int | None = None
    of: int | None = None
    rank: int | None = None
    value: float | None = None
    player: ClubPersonOut | None = None


class SharedRowOut(ClubPlaceOut):
    club: list[ClubResultOut]
    opponent: list[ClubResultOut]


class SharedOut(CamelModel):
    """The clubs both have played, and the points each took from them."""

    count: int
    club_points: int
    club_matches: int
    opponent_points: int
    opponent_matches: int
    rows: list[SharedRowOut]


class NextMatchOut(CamelModel):
    day: str
    home: bool
    # Matches of these two clubs played since the last load, so not counted here.
    uncounted: int
    chances: ChancesOut | None = None
    graded: GradedOut
    club: SideOut
    opponent: SideOut
    compare: list[CompareOut]
    facts: list[NextFactOut]
    # This season's earlier meetings.
    met: list[ClubResultOut]
    shared: SharedOut
    # The published list. A coach reads it without opening the players' files.
    squad: list[SquadGroupOut]


class NextPageOut(CamelModel):
    club: ClubPlaceOut
    competition: str
    season: str
    as_of: str
    of: int
    # Null when the league has published no further match for the club.
    next: NextMatchOut | None = None


@router.get("", response_model=ClubChoicesOut)
def club_choices(db: Session = Depends(get_db), caller: Caller = Depends(require_staff)) -> ClubChoicesOut:
    return ClubChoicesOut.model_validate(club_home.options(db, caller))


@router.get("/{club_id}", response_model=ClubHomeOut)
def club_page(club_id: uuid.UUID, db: Session = Depends(get_db),
              caller: Caller = Depends(require_staff)) -> ClubHomeOut:
    """A club outside a coach's own answers exactly as one that does not exist."""
    try:
        return ClubHomeOut.model_validate(club_home.club(db, caller, club_id))
    except club_home.NotFound:
        raise HTTPException(status_code=404, detail="No league club here for you to open.") from None


@router.get("/{club_id}/next", response_model=NextPageOut)
def next_opponent(club_id: uuid.UUID, db: Session = Depends(get_db),
                  caller: Caller = Depends(require_staff)) -> NextPageOut:
    """Who the club plays next. Open to whoever may open the club's page."""
    try:
        return NextPageOut.model_validate(next_match.page(db, caller, club_id))
    except club_home.NotFound:
        raise HTTPException(status_code=404, detail="No league club here for you to open.") from None
