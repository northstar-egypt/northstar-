"""A second opinion before an academy lets a young player go. The coach still decides.

What it says
------------
- **What the academy may be losing.** The player's place among every academy outfield player on
  record, by the talent pathway model (ml/pathway/model.py) that lists overlooked talent. It reads
  match statistics for the player's age and position. Height is not an input.
  It only ever warns. Low or in the middle, it says it has nothing to add and shows no place: the
  model has only seen simulated players, and that is no reason to drop a real one.
- **How sure it is.** Two separate doubts, both shown. The place moves with which matches happen to
  be on record, so it comes with a range (ml/pathway/places.py). When the range runs from better than
  most to worse than most there is no place shown at all. And a place is not a future: how many
  players ranked there became professionals is graded on simulated data only
  (ml/run_release_eval.py), never on real careers.
- **What to check first.** Whether the age and identity on the record can be trusted, whether there
  are enough matches, and whether this is about size.

No opinion is given when the record is in doubt, since an older boy under a younger birth date looks
exactly like a standout. The coach can record a decision all the same.

What it saves
-------------
The decision, its reason and what this screen said at the time, in `release_decision`, with a
`release.decision` row in the audit log as the trace. Nothing else changes: the player stays on the academy's list, because
a player with no academy is visible to no coach, and leaving is a step the app does not have.

Only a coach of the player's own academy may read or write any of this. A scout who learned that an
academy is thinking of letting a child go would be learning something nobody agreed to share.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.enums import ConsentPurpose, PlayerStatus, ReleaseDecision
from app.models.performance_entry import PerformanceEntry
from app.models.player import Player
from app.models.release_decision import ReleaseRecord
from app.models.user import User
from app.services import cases, cohort, flags, similar, views  # noqa: F401  (similar puts ml/ on the path)
from app.services.access import Caller, consent_signature, consent_subquery, has_consent, may_release, visible_players

from ml.detectors import overlooked  # noqa: E402
from ml.pathway import bands  # noqa: E402
from ml.pathway import model as pm  # noqa: E402
from ml.pathway import places  # noqa: E402

ACTION = "release.decision"
MATCHES = "football.match.v1"
SMALL = 25  # percentile of height for age and gender


class NotVisible(LookupError):
    """No such player for this caller."""


class ReleaseError(ValueError):
    """Something the coach can fix, said in words they can read."""


def _player(db: Session, caller: Caller, player_id: uuid.UUID) -> Player:
    player = db.execute(visible_players(caller).where(Player.id == player_id)).scalar_one_or_none()
    if player is None or not may_release(db, caller, player):
        raise NotVisible("No such player.")
    return player


# ---------------------------------------------------------------------------
# The opinion
# ---------------------------------------------------------------------------


@dataclass
class _Pool:
    """Everyone a player is ranked among, their rows and their scores."""

    signature: tuple = ()
    players: dict[str, SimpleNamespace] = field(default_factory=dict)
    rows: list[pm.Row] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)


_cache = _Pool()
_lock = threading.Lock()


def reset_cache() -> None:
    global _cache
    with _lock:
        _cache = _Pool()


def _pool(db: Session, today: date) -> _Pool:
    """The pool, read again only when matches, players, consent or the records in doubt change."""
    global _cache
    signature = (
        today,
        *db.execute(select(func.count(), func.max(PerformanceEntry.updated_at))).one(),
        *db.execute(select(func.count(), func.max(Player.updated_at))).one(),
        *consent_signature(db, ConsentPurpose.ANALYTICS.value, today),
        frozenset(db.execute(flags.doubted_players()).scalars()),
    )
    with _lock:
        if _cache.signature != signature:
            players, rows = _read_pool(db, today)
            _cache = _Pool(signature, players, rows, pm.load().scores(rows))
        return _cache


def _read_pool(db: Session, today: date) -> tuple[dict[str, SimpleNamespace], list[pm.Row]]:
    """Every academy footballer the model may read: analytics consent, and a record not in doubt."""
    players = db.execute(
        select(Player.id, Player.sex, Player.position, Player.date_of_birth)
        .where(Player.tier == "youth", Player.primary_sport == "football", Player.status != PlayerStatus.MERGED)
        .where(Player.date_of_birth.is_not(None))
        .where(Player.id.in_(consent_subquery(ConsentPurpose.ANALYTICS.value, today)))
        .where(Player.id.not_in(flags.doubted_players()))
    ).all()
    found = {
        str(p.id): SimpleNamespace(
            player={"position": p.position, "tier": "youth", "primary_sport": "football"}, sex=p.sex,
            stated_age=cohort.age_years(p.date_of_birth, today), height_z_last=None, performance=[])
        for p in players
    }
    for pid, metrics in db.execute(
        select(PerformanceEntry.player_id, PerformanceEntry.metrics)
        .where(PerformanceEntry.schema_ref == MATCHES, PerformanceEntry.player_id.in_([p.id for p in players]))
        .order_by(PerformanceEntry.period_start, PerformanceEntry.id)
    ):
        found[str(pid)].performance.append({"schema_ref": MATCHES, "metrics": metrics})
    return found, pm.rows(SimpleNamespace(players=found))


_THINK_TWICE = "Think twice. This player ranks in the top fifth of the academy players on record."
_SECOND_LOOK = "Worth a second look. This player ranks above most academy players on record."
_NOTHING = "We have nothing to add. The match statistics do not raise a warning, and that is not a reason to let a player go."
_UNSURE = "The matches on record are not enough to say. Watch the player again before deciding."


def _opinion(db: Session, player: Player, today: date) -> dict:
    """The opinion, or `reason` when there is none."""
    def none(reason: str) -> dict:
        return {"available": False, "reason": reason}

    if player.primary_sport != "football" or player.tier != "youth":
        return none("The model reads academy football only.")
    if pm.GROUPS.get(player.position or "") is None:
        return none("The model does not cover goalkeepers: the records hold no goalkeeping statistic."
                    if player.position == "GK" else "The player has no position on record, so there is nobody to compare with.")
    if not has_consent(db, player.id, ConsentPurpose.ANALYTICS.value, today):
        return none("Consent to analyse this player's data is not in effect.")
    if db.execute(select(Player.id).where(Player.id == player.id, Player.id.in_(flags.doubted_players()))).first():
        return none("There is an open question about this player's record, so match statistics prove nothing yet. "
                    "Settle it first.")
    pool = _pool(db, today)
    rows = pool.rows
    mine, row = str(player.id), next((r for r in rows if r.player_id == str(player.id)), None)
    if row is None:
        return none(f"The model needs {pm.MIN_MINUTES} minutes of matches on record.")
    if len(rows) < overlooked.MIN_POOL:
        return none(f"Only {len(rows)} academy players have enough matches on record to compare with.")
    rank, low, high = places.place_and_range(mine, pool.players[mine], rows, pool.scores, pm.load())
    group, steady = bands.group_of(rank, len(rows)), bands.is_steady(low, high, len(rows))
    strengths, points = overlooked.explain(row, rows)
    shown: dict = {"headline": _NOTHING if steady else _UNSURE}
    # A place is shown only as a warning: it must never read as a reason to drop a player.
    if steady and group <= 1:
        band = bands.load()[group]
        shown = {"headline": _SECOND_LOOK if group else _THINK_TWICE, "group": group,
                 "rank": rank, "rank_low": low, "rank_high": high,
                 "share": band["share"], "share_low": band["low"], "share_high": band["high"]}
    return {
        "available": True, "reason": None, "pool": len(rows), **shown,
        # The overlooked list's sentence, without its claim: here it is said of weak players too.
        "strengths": strengths.replace("Stands out on the pitch: among", "Best numbers: among"), "points": points,
        "matches": len(pool.players[mine].performance), "minutes": round(row.minutes), "steady": steady,
    }


# ---------------------------------------------------------------------------
# What to check first
# ---------------------------------------------------------------------------

_OWN_WORDS = {
    ("age", "unknown"): "There are too few height readings from the last year for the age check. Measure the player first.",
    ("age", "ok"): "Nothing is flagged on the recorded age.",
}


def _size(db: Session, player: Player, today: date) -> dict:
    label = "Is this about size?"
    height = views.latest_value(views.measurement_series(db, [player.id], "height_cm").get(player.id))
    age = cohort.age_years(player.date_of_birth, today)
    observations = cohort.get_reference(db).cohort_for("height_cm", player.sex, age)[0] if age is not None else []
    if height is None or len(observations) < cohort.MIN_COHORT:
        return {"key": "size", "label": label, "state": "unknown",
                "detail": "Height for age is not known. Make sure size is not the reason."}
    pct = round(cohort.percentile_of(observations, height))
    if pct <= SMALL:
        return {"key": "size", "label": label, "state": "open",
                "detail": f"Shorter than most players of this age (percentile {pct}). Some of that may be growth still "
                "to come. Judge the football, not the height."}
    return {"key": "size", "label": label, "state": "ok", "detail": f"Not small for this age (height percentile {pct})."}


def _checks(db: Session, player: Player, opinion: dict, today: date) -> list[dict]:
    found = [{**c, "detail": _OWN_WORDS.get((c["key"], c["state"]), c["detail"])}
             for c in cases.record_checks(db, [player])[player.id]]
    if opinion["available"]:
        steady = opinion["steady"]
        found.append({
            "key": "matches", "label": "Are there enough matches?", "state": "ok" if steady else "open",
            "detail": f"{opinion['matches']} matches, {opinion['minutes']} minutes. " + (
                "Other matches would hardly move this player from among the best to among the weakest." if steady else
                "With other matches this player could rank among the best or among the weakest. Watch the player again before deciding.")})
    # Without analytics consent the player's height is not compared with anybody's.
    if has_consent(db, player.id, ConsentPurpose.ANALYTICS.value, today):
        found.append(_size(db, player, today))
    order = {"open": 0, "unknown": 1, "ok": 2}
    return sorted(found, key=lambda c: order[c["state"]])


# ---------------------------------------------------------------------------
# Reading and deciding
# ---------------------------------------------------------------------------


def _decisions(db: Session, caller: Caller, player: Player) -> list[dict]:
    """What this academy decided before, newest first."""
    rows = db.execute(
        select(ReleaseRecord, User.full_name).outerjoin(User, User.id == ReleaseRecord.decided_by_user_id)
        .where(ReleaseRecord.player_id == player.id, ReleaseRecord.organization_id == caller.organization_id)
        .order_by(ReleaseRecord.created_at.desc(), ReleaseRecord.id)
    ).all()
    return [{"decision": row.decision, "reason": row.reason, "decided_on": row.created_at.astimezone().date(),
             "decided_by": name, "rank": row.shown.get("rank"), "pool": row.shown.get("pool")} for row, name in rows]


def check(db: Session, caller: Caller, player_id: uuid.UUID, today: date | None = None) -> dict:
    """The second opinion on one player of the caller's academy. Raises NotVisible."""
    today = today or date.today()
    player = _player(db, caller, player_id)
    opinion = _opinion(db, player, today)
    return {"player_id": str(player.id), "full_name": player.full_name, "opinion": opinion,
            "checks": _checks(db, player, opinion, today), "decisions": _decisions(db, caller, player)}


def decide(db: Session, caller: Caller, player_id: uuid.UUID, *, decision: ReleaseDecision, reason: str) -> dict:
    """Save the coach's decision with its reason and what the screen said, and return the check with it
    added. Raises NotVisible or ReleaseError. The caller commits."""
    reason = reason.strip()
    if not reason:
        raise ReleaseError("Give the reason. It is what the next coach will read.")
    player = _player(db, caller, player_id)
    said = check(db, caller, player_id)
    opinion = said["opinion"]
    kept = ("headline", "reason", "rank", "rank_low", "rank_high", "pool")
    row = ReleaseRecord(
        organization_id=caller.organization_id, player_id=player.id, decided_by_user_id=caller.user_id,
        decision=decision.value, reason=reason, created_at=datetime.now(UTC),
        shown={k: opinion[k] for k in kept if opinion.get(k) is not None}
        | {"open_questions": [c["key"] for c in said["checks"] if c["state"] == "open"]})
    db.add(row)
    db.flush()
    db.add(AuditLog(actor_user_id=caller.user_id, action=ACTION, entity_type="player", entity_id=player.id,
                    event_metadata={"organization": str(caller.organization_id), "decision": decision.value,
                                    "release_decision": str(row.id)}))
    db.flush()
    return said | {"decisions": _decisions(db, caller, player)}
