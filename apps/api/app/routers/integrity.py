"""The integrity board: a work queue for flags raised by the models.

Fraud, duplicate and anomaly in one list. They are different models with different evidence,
but they are the same job for the person reviewing: look, decide, move on. Splitting them into
three screens would triple the navigation and halve the throughput
(`docs/wireframes/08-integrity-board.html`).

Restricted to federation staff and admins. The wireframe raises a conflict-of-interest
question this does not answer, which is whether an academy officer should be able to clear
flags on their own academy's records. Nobody below federation can reach the board at all
today, so the situation cannot arise yet, and the question is recorded in `docs/schema.md`
rather than quietly resolved here.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status as http_status
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models.enums import FlagStatus, FlagType
from app.models.flag import Flag
from app.schemas.views import FlagDecisionRequest, IntegrityFlagOut, UndoMergeRequest
from app.services import flags as flag_service, merge as merge_service
from app.services.access import Caller

router = APIRouter(tags=["integrity"], prefix="/integrity")


def require_reviewer(caller: Caller = Depends(current_user)) -> Caller:
    """Federation staff and admins only.

    A dependency rather than a check inside the handler, because FastAPI resolves
    dependencies before it validates the request body. Written the other way round, a scout
    posting a malformed decision got a 422 describing what was wrong with their body, which
    is a small thing to tell someone who is not allowed to post at all. Now they get 403
    whatever they send.
    """
    if not (caller.is_federation or caller.is_admin):
        raise HTTPException(
            status_code=http_status.HTTP_403_FORBIDDEN,
            detail="The integrity board is limited to federation staff.",
        )
    return caller


@router.get("/flags", response_model=list[IntegrityFlagOut])
def list_flags(
    db: Session = Depends(get_db),
    caller: Caller = Depends(require_reviewer),
    status: str | None = Query(
        default=FlagStatus.OPEN.value,
        description="Filter by status. Pass an empty string for every status.",
    ),
    limit: int = Query(default=100, ge=1, le=500),
    type: str | None = Query(default=None, description="fraud, duplicate or anomaly"),
    player: uuid.UUID | None = Query(default=None, description="Only cases about this player"),
) -> list[IntegrityFlagOut]:
    """The review queue: fraud, then anomalies, then duplicates (services/flags.py says why).

    Each flag carries the evidence it was raised on and its full history, because a reviewer
    has to be able to disagree with the model rather than rubber-stamp it, and because two
    reviewers should not both work the same case.
    """
    _check_status(status)
    if type and type not in flag_service.INTEGRITY_TYPES:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown type {type!r}; one of {list(flag_service.INTEGRITY_TYPES)}.",
        )

    rows = flag_service.list_integrity_flags(
        db, status=status or None, limit=limit, flag_type=type, player_id=player
    )
    return [IntegrityFlagOut.model_validate(row) for row in rows]


@router.get("/counts", response_model=dict[str, int])
def flag_counts(
    db: Session = Depends(get_db),
    caller: Caller = Depends(require_reviewer),
    status: str | None = Query(default=FlagStatus.OPEN.value),
) -> dict[str, int]:
    """Cases of each type. The board's header and filters show these, because the queue it
    loads is cut at a limit and counting that would understate a long queue."""
    _check_status(status)
    return flag_service.integrity_counts(db, status=status or None)


def _check_status(status: str | None) -> None:
    if status and status not in {item.value for item in FlagStatus}:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown status {status!r}.",
        )


@router.post("/flags/{flag_id}/decision", response_model=IntegrityFlagOut)
def decide_flag(
    flag_id: uuid.UUID,
    request: FlagDecisionRequest,
    db: Session = Depends(get_db),
    caller: Caller = Depends(require_reviewer),
) -> IntegrityFlagOut:
    """Record a decision on a flag, with the reason.

    Writes the new status, an append-only event saying who decided what and why, and an audit
    row. The reason is required: each decision plus its reason is a labelled example, and
    labelled examples are what the detectors' precision and recall are computed from.
    """
    if request.decision not in flag_service.DECISION_ACTIONS:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Decision must be one of "
                f"{sorted(flag_service.DECISION_ACTIONS)}, got {request.decision!r}."
            ),
        )

    if not request.reason.strip():
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="A decision needs a reason.",
        )

    flag = db.get(Flag, flag_id)
    # Only an integrity case is decided here. A talent flag (overlooked, for example) is not on
    # the board, so it is "no such flag" before anything is written. It used to be saved, with
    # its event and audit row, and then answered 404.
    if flag is None or flag.type not in flag_service.INTEGRITY_TYPES:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND, detail="No such flag."
        )

    try:
        merge_service.check_decidable(db, flag)
    except merge_service.MergeError as exc:
        raise HTTPException(status_code=http_status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if (
        request.decision == FlagStatus.CONFIRMED.value
        and flag.type == FlagType.DUPLICATE.value
        and flag.related_player_id is not None
    ):
        # Confirming a duplicate is saying "one player": the two records are merged, in the
        # same transaction as the decision (services/merge.py).
        try:
            merge_service.merge(
                db,
                flag=flag,
                keep_id=request.keep_player_id,
                actor_user_id=caller.user_id,
                reason=request.reason.strip(),
            )
        except merge_service.MergeError as exc:
            # Raised before anything is written, so there is nothing to roll back.
            raise HTTPException(status_code=http_status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    else:
        flag_service.decide(
            db,
            flag=flag,
            decision=request.decision,
            reason=request.reason.strip(),
            actor_user_id=caller.user_id,
        )
    db.commit()

    # The case itself, by its id. It used to be searched for in the first 500 of the queue, so
    # a case decided further down was saved and then answered 404.
    row = flag_service.integrity_flag(db, flag_id)
    if row is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND, detail="No such flag."
        )
    return IntegrityFlagOut.model_validate(row)


@router.post(
    "/merges/{merged_id}/undo", status_code=http_status.HTTP_204_NO_CONTENT, response_class=Response
)
def undo_merge(
    merged_id: uuid.UUID,
    request: UndoMergeRequest,
    db: Session = Depends(get_db),
    caller: Caller = Depends(require_reviewer),
) -> Response:
    """Undo a merge: everything the merge moved goes back to the merged record, which is
    active again, and the duplicate case is reopened. See services/merge.py."""
    try:
        merge_service.unmerge(
            db, merged_id=merged_id, actor_user_id=caller.user_id, reason=request.reason.strip()
        )
    except merge_service.MergeError as exc:
        raise HTTPException(status_code=http_status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.commit()
    return Response(status_code=http_status.HTTP_204_NO_CONTENT)
