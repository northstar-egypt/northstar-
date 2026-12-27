"""Scout cases: an organisation's file on a player, moved from found to decided.

The step is worked out, never set by hand:

- **watch**: fewer than REPORTS_WANTED match reports, or none since the last "keep watching".
- **check**: enough reports, but a question about the player's record is open.
- **decide**: watched and checked.
- **decided**: the last decision was to sign or to drop.

REPORTS_WANTED is a working rule, not a measured one. It orders the worklists and stops nobody:
a scout may decide at any step, and the decision's audit row says what was still open.

The questions come from the player's record: the integrity flags the federation has not settled,
and whether the age check has enough height readings to say anything. A question nobody can
answer yet ("unknown") is shown but does not hold a case back.

Who sees a case: scouting roles in the organisation that opened it, and only while they may see
the player (`access.may_view`), so a withdrawn consent hides the case as it hides the profile.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.models.audit_log import AuditLog
from app.models.enums import CaseEntryKind, CaseSource, CaseVerdict, ConsentPurpose, FlagStatus, FlagType
from app.models.flag import Flag
from app.models.player import Player
from app.models.scout_case import CaseEntry, ScoutCase
from app.models.user import User
from app.services import flags as flag_service
from app.services import scout_home
from app.services.access import Caller, consent_subquery, has_consent, may_view
from app.services.views import AGE_CHECK, measurement_series, organization_names

REPORTS_WANTED = 3
BODY_MAX = 2000
LABEL_MAX = 200


class CaseError(ValueError):
    """Something the scout can fix, said in words they can read."""


# ---------------------------------------------------------------------------
# Opening and writing
# ---------------------------------------------------------------------------


def _find(db: Session, caller: Caller, player_id: uuid.UUID) -> ScoutCase | None:
    if caller.organization_id is None:
        return None
    return db.execute(
        select(ScoutCase).where(ScoutCase.organization_id == caller.organization_id,
                                ScoutCase.player_id == player_id)
        .options(selectinload(ScoutCase.entries))
    ).scalar_one_or_none()


def _found(db: Session, caller: Caller, player: Player) -> tuple[str, str]:
    """Which of the platform's lists the player is on today, and that list's sentence."""
    reason = db.execute(
        select(Flag.reason).where(Flag.player_id == player.id, Flag.type == FlagType.OVERLOOKED.value)
        .where(Flag.status.in_([FlagStatus.OPEN.value, FlagStatus.CONFIRMED.value]))
        .where(flag_service.shown_flags()).limit(1)
    ).scalar_one_or_none()
    if reason is not None:
        return CaseSource.OVERLOOKED.value, reason
    if player.tier != "youth":
        for item in scout_home.breakouts(db, caller, date.today())[0]:
            if item["playerId"] == str(player.id):
                return CaseSource.BREAKOUT.value, item["reason"]
    return CaseSource.SCOUT.value, ""


def open_case(db: Session, caller: Caller, player: Player) -> ScoutCase | None:
    """The organisation's case on this player, opened now if there is none. None for a caller
    without an organisation: a case is shared, and there is nobody to share it with."""
    if caller.organization_id is None:
        return None
    case = _find(db, caller, player.id)
    if case is not None:
        return case
    via, reason = _found(db, caller, player)
    # Two scouts may save the same player at the same moment; the second finds the first's case.
    created = db.execute(
        insert(ScoutCase).values(organization_id=caller.organization_id, player_id=player.id,
                                 opened_by_user_id=caller.user_id, found_via=via, found_reason=reason)
        .on_conflict_do_nothing(constraint="uq_scout_case_org_player").returning(ScoutCase.id)
    ).scalar_one_or_none()
    if created is not None:
        _audit(db, caller, "case.open", player.id, {"case": str(created), "found_via": via})
    return _find(db, caller, player.id)


def _audit(db: Session, caller: Caller, action: str, player_id: uuid.UUID, metadata: dict) -> None:
    db.add(AuditLog(actor_user_id=caller.user_id, action=action, entity_type="player",
                    entity_id=player_id, event_metadata=metadata))


def _case_for_writing(db: Session, caller: Caller, player_id: uuid.UUID) -> tuple[ScoutCase, Player]:
    player = scout_home.visible(db, caller, player_id)
    case = open_case(db, caller, player)
    if case is None:
        raise CaseError("Your account is not attached to an organization, so there is no case to write in.")
    return case, player


def _words(body: str, what: str) -> str:
    body = body.strip()
    if not body:
        raise CaseError(what)
    return body


def add_report(db: Session, caller: Caller, player_id: uuid.UUID, *, watched_on: date, rating: int,
               body: str, match_label: str | None = None) -> None:
    """One scout's report on one match. Raises scout_home.NotVisible or CaseError."""
    body = _words(body, "Write what you saw.")
    if watched_on > date.today():
        raise CaseError("The match has not been played yet. A report is on a match you watched.")
    if watched_on < date.today() - timedelta(days=3650):
        raise CaseError("Check the date: that is more than ten years ago.")
    case, player = _case_for_writing(db, caller, player_id)
    entry = CaseEntry(case_id=case.id, author_user_id=caller.user_id, created_at=datetime.now(UTC),
                      kind=CaseEntryKind.REPORT.value, body=body,
                      watched_on=watched_on, rating=rating, match_label=(match_label or "").strip() or None)
    db.add(entry)
    db.flush()
    _audit(db, caller, "case.report", player.id, {"case": str(case.id), "entry": str(entry.id), "rating": rating})
    db.flush()


def decide(db: Session, caller: Caller, player_id: uuid.UUID, *, verdict: str, body: str) -> None:
    """Sign, keep watching or drop, with the reason. Raises scout_home.NotVisible or CaseError."""
    body = _words(body, "Give the reason. The next scout to open this file needs it.")
    case, player = _case_for_writing(db, caller, player_id)
    still_open = [c["label"] for c in record_checks(db, [player])[player.id] if c["state"] == "open"]
    reports = sum(e.kind == CaseEntryKind.REPORT.value for e in case.entries)
    entry = CaseEntry(case_id=case.id, author_user_id=caller.user_id, created_at=datetime.now(UTC),
                      kind=CaseEntryKind.DECISION.value,
                      body=body, verdict=verdict)
    db.add(entry)
    db.flush()
    _audit(db, caller, "case.decision", player.id, {"case": str(case.id), "entry": str(entry.id),
                                                    "verdict": verdict, "reports": reports,
                                                    "open_questions": still_open})
    db.flush()


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def record_checks(db: Session, players: list[Player]) -> dict[uuid.UUID, list[dict]]:
    """The questions about each player's record: state "ok", "open" or "unknown"."""
    today = date.today()
    ids = [p.id for p in players]
    if not ids:
        return {}
    flags: dict[uuid.UUID, dict[str, Flag]] = defaultdict(dict)
    for flag in db.execute(
        select(Flag).where(flag_service.about(ids))
        .where(Flag.type.in_([FlagType.FRAUD.value, FlagType.DUPLICATE.value]))
        # A confirmed age problem is settled for the federation, not for the scout: it still says do
        # not trust this record. A confirmed duplicate has been merged, so it asks nothing.
        .where(or_(Flag.status.in_(flag_service.LIVE_STATUSES),
                   and_(Flag.type == FlagType.FRAUD.value, Flag.status == FlagStatus.CONFIRMED.value)))
        .order_by(Flag.raised_at)
    ).scalars():
        for pid in {flag.player_id, flag.related_player_id if flag.type == FlagType.DUPLICATE.value else None}:
            flags[pid][flag.type] = flag
    heights = measurement_series(db, ids, "height_cm")

    out = {}
    for p in players:
        found = flags.get(p.id, {})
        checks = []
        fraud = found.get(FlagType.FRAUD.value)
        age = (today - p.date_of_birth).days / 365.25 if p.date_of_birth else None
        if fraud is not None:
            settled = fraud.status == FlagStatus.CONFIRMED.value
            checks.append({"key": "age", "label": "Can we trust the age and record?", "state": "open",
                           "detail": ("The federation confirmed a problem: " if settled else "Not settled: ")
                           + fraud.reason})
        elif age is not None and AGE_CHECK.min_age <= age <= AGE_CHECK.max_age:
            recent = sum(1 for d, _ in heights.get(p.id, []) if 0 <= (today - d).days <= 365)
            if recent < AGE_CHECK.min_measurements:
                checks.append({"key": "age", "label": "Can we trust the age and record?", "state": "unknown",
                               "detail": f"The age check needs {AGE_CHECK.min_measurements} height readings from "
                               f"the last year and there {'is' if recent == 1 else 'are'} {recent}. "
                               "Ask the academy for a measurement."})
            else:
                checks.append({"key": "age", "label": "Can we trust the age and record?", "state": "ok",
                               "detail": "The age check has enough readings and found nothing. It misses some "
                               "false ages, so see the papers before signing."})
        else:
            checks.append({"key": "age", "label": "Can we trust the age and record?", "state": "ok",
                           "detail": "Nothing is flagged. The age check only covers ages "
                           f"{AGE_CHECK.min_age:g} to {AGE_CHECK.max_age:g}."})
        twin = found.get(FlagType.DUPLICATE.value)
        checks.append({"key": "identity", "label": "Is this one player?", "state": "open" if twin else "ok",
                       "detail": f"Not settled: {twin.reason}" if twin else
                       "No other record looks like the same player."})
        out[p.id] = checks
    return out


def step(entries: list[CaseEntry], checks: list[dict]) -> str:
    """watch, check, decide or decided. See the module's docstring."""
    reports = [e for e in entries if e.kind == CaseEntryKind.REPORT.value]
    decisions = [e for e in entries if e.kind == CaseEntryKind.DECISION.value]
    if decisions:
        last = decisions[-1]
        if last.verdict != CaseVerdict.WATCH.value:
            return "decided"
        if not any(entries.index(r) > entries.index(last) for r in reports):
            return "watch"
    if len(reports) < REPORTS_WANTED:
        return "watch"
    return "check" if any(c["state"] == "open" for c in checks) else "decide"


def _view(case: ScoutCase, checks: list[dict], names: dict[uuid.UUID, str], analytics: bool, caller: Caller) -> dict:
    from_a_list = case.found_via != CaseSource.SCOUT.value
    return {
        "step": step(case.entries, checks),
        "reportsWanted": REPORTS_WANTED,
        "openedBy": names.get(case.opened_by_user_id),
        "openedOn": case.created_at.date().isoformat(),
        # Which list they were on is a talent claim, so it goes when analytics consent does.
        "foundVia": case.found_via if analytics or not from_a_list else CaseSource.SCOUT.value,
        "foundReason": case.found_reason if analytics else "",
        "checks": checks,
        "entries": [{
            "id": str(e.id), "kind": e.kind, "author": names.get(e.author_user_id),
            "mine": e.author_user_id == caller.user_id, "writtenOn": e.created_at.date().isoformat(),
            "body": e.body, "watchedOn": e.watched_on.isoformat() if e.watched_on else None,
            "matchLabel": e.match_label, "rating": e.rating, "verdict": e.verdict,
        } for e in case.entries],
    }


def _names(db: Session, cases: list[ScoutCase]) -> dict[uuid.UUID, str]:
    ids = {c.opened_by_user_id for c in cases} | {e.author_user_id for c in cases for e in c.entries}
    ids.discard(None)
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


def for_player(db: Session, caller: Caller, player_id: uuid.UUID) -> dict:
    """The caller's organisation's case on this player, or None in `case`. Raises NotVisible."""
    player = scout_home.visible(db, caller, player_id)
    case = _find(db, caller, player.id)
    if case is None:
        return {"organization": caller.organization_name, "canOpen": caller.organization_id is not None, "case": None}
    return {
        "organization": caller.organization_name, "canOpen": True,
        "case": _view(case, record_checks(db, [player])[player.id], _names(db, [case]),
                      has_consent(db, player.id, ConsentPurpose.ANALYTICS.value), caller),
    }


def listing(db: Session, caller: Caller) -> dict:
    """Every case of the caller's organisation, the longest untouched first."""
    empty = {"organization": caller.organization_name, "cases": [], "withheld": 0}
    if caller.organization_id is None:
        return empty
    rows = db.execute(
        select(ScoutCase, Player).join(Player, Player.id == ScoutCase.player_id)
        .where(ScoutCase.organization_id == caller.organization_id)
        .options(selectinload(ScoutCase.entries))
    ).all()
    seen = [(c, p) for c, p in rows if p.merged_into is None and may_view(db, caller, p)[0]]
    players = [p for _, p in seen]
    checks, clubs = record_checks(db, players), organization_names(db, [p.id for p in players])
    names = _names(db, [c for c, _ in seen])
    consented = set(db.execute(consent_subquery(ConsentPurpose.ANALYTICS.value)).scalars()) if players else set()
    today = date.today()
    seen.sort(key=lambda row: max([row[0].created_at, *(e.created_at for e in row[0].entries)]))
    return empty | {
        "cases": [scout_home.card(p, clubs, today) | _view(c, checks[p.id], names, p.id in consented, caller)
                  for c, p in seen],
        "withheld": len(rows) - len(seen),
    }
