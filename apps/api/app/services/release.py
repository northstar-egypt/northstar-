"""A second opinion before an academy lets a young player go. The coach still decides.

What it says
------------
- **What the academy may be losing.** The player's place among every academy outfield player on
  record, by the talent pathway model (ml/pathway/model.py) that lists overlooked talent. It reads
  match statistics for the player's age and position. Height is not an input.
- **How sure it is.** Two separate doubts, both shown. The place itself moves with which matches
  happen to be on record: the player's own matches are resampled and the place taken again, which
  gives a range, and a range from better than most to worse than most is called no view. And a place is not a future: how many players ranked there became professionals is
  graded on simulated data only (ml/run_release_eval.py), never on real careers.
- **What to check first.** Whether the age and identity on the record can be trusted, whether there
  are enough matches, and whether this is about size.

No opinion is given when the record is in doubt, since an older boy under a younger birth date looks
exactly like a standout. The coach can record a decision all the same.

What it saves
-------------
The decision, its reason and what this screen said at the time go to `audit_log`, which is append
only, as `release.decision`. Nothing else changes: the player stays on the academy's list, because
a player with no academy is visible to no coach, and leaving is a step the app does not have.

Only a coach of the player's own academy may read or write any of this. A scout who learned that an
academy is thinking of letting a child go would be learning something nobody agreed to share.
"""

from __future__ import annotations

import random
import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.enums import ConsentPurpose, PlayerStatus, ReleaseDecision
from app.models.performance_entry import PerformanceEntry
from app.models.player import Player
from app.models.user import User
from app.services import cases, cohort, flags, similar, views  # noqa: F401  (similar puts ml/ on the path)
from app.services.access import Caller, consent_subquery, has_consent, may_release, visible_players

from ml.detectors import overlooked  # noqa: E402
from ml.pathway import bands  # noqa: E402
from ml.pathway import model as pm  # noqa: E402

ACTION = "release.decision"
MATCHES = "football.match.v1"
# How often the player's matches are resampled for the range of places, and the share it covers.
DRAWS, COVER = 400, 0.8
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


def _pool(db: Session, today: date) -> tuple[dict[str, SimpleNamespace], list[pm.Row]]:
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


def _places(mine: str, players: dict, rows: list[pm.Row]) -> tuple[int, int, int]:
    """The player's place, and the range it moves in when the matches on record are resampled."""
    model = pm.load()
    scores = model.scores(rows)
    others = [s for pid, s in scores.items() if pid != mine]

    def place(score: float) -> int:
        return 1 + sum(s > score for s in others)

    row = next(r for r in rows if r.player_id == mine)
    # Every draw is measured against the same players, so only the matches change.
    spread = pm.spread_of(pm.peers_of(row, rows)[0])
    rng, played, drawn = random.Random(mine), players[mine].performance, []
    for _ in range(DRAWS):
        again = pm.row_of(mine, SimpleNamespace(**{**vars(players[mine]),
                                                   "performance": rng.choices(played, k=len(played))}))
        if again is not None:
            drawn.append(place(model.scores([replace(again, z=pm.z_of(again, spread))])[mine]))
    drawn.sort()
    edge = (1 - COVER) / 2
    now = place(scores[mine])
    if not drawn:
        return now, now, len(rows)
    low, high = drawn[int(len(drawn) * edge)], drawn[min(len(drawn) - 1, int(len(drawn) * (1 - edge)))]
    return now, min(now, low), max(now, high)


_HEADLINE = (
    "Think twice. This player ranks in the top fifth of the academy players on record.",
    "Worth a second look. This player ranks above most academy players on record.",
    "The model has no strong view. This player ranks around the middle of the academy players on record.",
    "The model sees no strong reason to keep this player, and it is sometimes wrong.",
    "The model sees no reason to keep this player, and it is sometimes wrong.",
)

_UNSURE = "The matches on record are not enough to say. The place below could be far too high or too low."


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
    players, rows = _pool(db, today)
    mine, row = str(player.id), next((r for r in rows if r.player_id == str(player.id)), None)
    if row is None:
        return none(f"The model needs {pm.MIN_MINUTES} minutes of matches on record.")
    if len(rows) < overlooked.MIN_POOL:
        return none(f"Only {len(rows)} academy players have enough matches on record to compare with.")
    rank, low, high = _places(mine, players, rows)
    group = bands.group_of(rank, len(rows))
    band = bands.load()[group]
    # A range that holds both "better than most" and "worse than most" is no view at all.
    steady = not (bands.group_of(low, len(rows)) <= 1 and bands.group_of(high, len(rows)) >= 3)
    strengths, points = overlooked.explain(row, rows)
    return {
        "available": True, "reason": None, "headline": _HEADLINE[group] if steady else _UNSURE, "group": group,
        "rank": rank, "rank_low": low, "rank_high": high, "pool": len(rows),
        # The overlooked list's sentence, without its claim: here it is said of weak players too.
        "strengths": strengths.replace("Stands out on the pitch: among", "Best numbers: among"), "points": points,
        "matches": len(players[mine].performance), "minutes": round(row.minutes),
        "share": band["share"], "share_low": band["low"], "share_high": band["high"],
        "steady": steady,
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
                "Other matches would tell a similar story." if steady else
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
    """What this academy decided before, newest first, on this record and any merged into it."""
    records = select(Player.id).where(or_(Player.id == player.id, Player.merged_into == player.id))
    rows = db.execute(
        select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.action == ACTION, AuditLog.entity_id.in_(records))
        .where(AuditLog.event_metadata["organization"].astext == str(caller.organization_id))
        .order_by(AuditLog.created_at.desc(), AuditLog.id)
    ).all()
    return [{
        "decision": row.event_metadata["decision"], "reason": row.event_metadata["reason"],
        "decided_on": row.created_at.date(), "decided_by": name,
        "rank": (row.event_metadata.get("opinion") or {}).get("rank"),
        "pool": (row.event_metadata.get("opinion") or {}).get("pool"),
    } for row, name in rows]


def check(db: Session, caller: Caller, player_id: uuid.UUID, today: date | None = None) -> dict:
    """The second opinion on one player of the caller's academy. Raises NotVisible."""
    today = today or date.today()
    player = _player(db, caller, player_id)
    opinion = _opinion(db, player, today)
    return {"player_id": str(player.id), "full_name": player.full_name, "opinion": opinion,
            "checks": _checks(db, player, opinion, today), "decisions": _decisions(db, caller, player)}


def decide(db: Session, caller: Caller, player_id: uuid.UUID, *, decision: ReleaseDecision, reason: str) -> None:
    """Save the coach's decision with its reason and what the screen said. Raises NotVisible or ReleaseError."""
    reason = reason.strip()
    if not reason:
        raise ReleaseError("Give the reason. It is what the next coach will read.")
    said = check(db, caller, player_id)
    opinion = said["opinion"]
    kept = ("rank", "rank_low", "rank_high", "pool", "group") if opinion["available"] else ("reason",)
    db.add(AuditLog(actor_user_id=caller.user_id, action=ACTION, entity_type="player", entity_id=player_id,
                    created_at=datetime.now(UTC), event_metadata={
                        "organization": str(caller.organization_id), "decision": decision.value, "reason": reason,
                        "opinion": {k: opinion[k] for k in kept},
                        "open_questions": [c["key"] for c in said["checks"] if c["state"] == "open"]}))
    db.flush()
