"""Who may see what.

This module is the whole of the API's access control, reads and writes. It is deliberately one file: the
security workstream has to be able to read every rule in one sitting, and every rule here is
meant to become a test in the RBAC suite.

The rules come from `docs/schema.md` ("Role is the anchor of the access-control workstream")
and `docs/threat-model.md` (threat 1, broken access control), not from invention:

  coach        log and edit players within their academy or club
  scout        search and view across scope, cannot edit player records
  federation   oversight and review dashboards, broad read, review actions
  player       view and manage their own profile and self-submissions
  admin        system administration

Two principles the rest of the API depends on:

**Consent gates minors, not adults.** `docs/schema.md`: "The application must check relevant
consent before exposing a minor's profile to scouts." Consent is signed at sign-up (a guardian
signs for a minor when the academy registers them), so in normal operation every minor is
visible to scouts and this check passes. It still runs on every request, because a guardian
can withdraw consent, and a minor without a granted, in-date `scouting_visibility` consent is
then not visible to a scout. Their own coach still sees them, because consent for scouting
visibility is not consent to exist.

**Withheld is not the same as absent.** A scout who matches a minor whose consent was
withdrawn gets a result marked `withheld` with the identifying fields stripped, rather than a
silently shorter list. The shape makes the other choice a one-line change in the search
service.

What is deliberately NOT here: authentication. `app.security` and `app.deps` establish who is
calling (a signed session, re-checked against the database on every request); this module
only decides what that caller may see and do. The two are kept apart so the rules can be read
without reading the cryptography, and the other way round.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.models.consent import Consent
from app.models.enums import ConsentPurpose, PlayerStatus, UserRole
from app.models.player import Player
from app.models.player_organization import PlayerOrganization
from app.models.user import User


@dataclass(frozen=True)
class Caller:
    """The resolved identity a request acts as."""

    user_id: uuid.UUID
    role: str
    organization_id: uuid.UUID | None
    linked_player_id: uuid.UUID | None
    full_name: str = ""
    email: str = ""
    organization_name: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN

    @property
    def is_federation(self) -> bool:
        return self.role == UserRole.FEDERATION

    @property
    def is_scout(self) -> bool:
        return self.role == UserRole.SCOUT

    @property
    def is_coach(self) -> bool:
        return self.role == UserRole.COACH

    @property
    def is_player(self) -> bool:
        return self.role == UserRole.PLAYER


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------


def consent_subquery(purpose: str, on_date: date | None = None):
    """Player ids holding a granted, in-date consent for one purpose."""
    on_date = on_date or date.today()
    return (
        select(Consent.player_id)
        .where(Consent.purpose == purpose)
        .where(Consent.granted.is_(True))
        .where(Consent.valid_from <= on_date)
        .where(or_(Consent.valid_until.is_(None), Consent.valid_until >= on_date))
    )


def has_consent(
    db: Session, player_id: uuid.UUID, purpose: str, on_date: date | None = None
) -> bool:
    """Whether one player holds a granted, in-date consent for one purpose."""
    row = db.execute(
        consent_subquery(purpose, on_date).where(Consent.player_id == player_id).limit(1)
    ).first()
    return row is not None


def consent_signature(db: Session, purpose: str, on_date: date | None = None) -> tuple:
    """A cheap fingerprint of the consent table, for caches built from consented players only.

    The row count and the latest edit catch most changes. The number of players holding
    `purpose` also catches a withdrawal written in the same transaction as the grant, where
    updated_at (the transaction's now()) does not move.
    """
    rows = tuple(db.execute(select(func.count(), func.max(Consent.updated_at))).one())
    holders = db.execute(
        select(func.count()).select_from(consent_subquery(purpose, on_date).subquery())
    ).scalar_one()
    return (*rows, holders)


def consent_state(db: Session, player_id: uuid.UUID) -> dict[str, bool]:
    """Current granted state per purpose for one player.

    A purpose with no row at all is False rather than missing. Absence of consent is not
    consent, and a UI that renders a missing key as blank would show nothing where it should
    show a warning.
    """
    today = date.today()
    rows = db.execute(
        select(Consent.purpose, Consent.granted)
        .where(Consent.player_id == player_id)
        .where(Consent.valid_from <= today)
        .where(or_(Consent.valid_until.is_(None), Consent.valid_until >= today))
    ).all()
    state = {purpose.value: False for purpose in ConsentPurpose}
    for purpose, granted in rows:
        state[purpose] = state.get(purpose, False) or bool(granted)
    return state


def consent_complete(state: dict[str, bool]) -> bool:
    """True when every purpose the platform needs is granted.

    Storage and analytics are what the platform itself runs on. Scouting visibility is
    excluded on purpose: declining to be visible to scouts is a legitimate choice and must not
    show up on a coach's dashboard as an incomplete record to chase.
    """
    return bool(
        state.get(ConsentPurpose.DATA_STORAGE.value)
        and state.get(ConsentPurpose.ANALYTICS.value)
    )


# ---------------------------------------------------------------------------
# Visibility
# ---------------------------------------------------------------------------


def visible_players(caller: Caller, *, stmt: Select | None = None) -> Select:
    """Narrow a Player query to the rows this caller may see at all.

    Coaches and players get a hard filter: rows outside their scope do not exist as far as
    the query is concerned. Scouts and federation staff get the full active population here,
    and consent gating for minors is applied per row afterwards, because a scout is told that
    a withheld player exists rather than having them vanish.
    """
    stmt = select(Player) if stmt is None else stmt
    stmt = stmt.where(Player.status != PlayerStatus.MERGED)

    if caller.is_admin or caller.is_federation or caller.is_scout:
        return stmt

    if caller.is_coach:
        if caller.organization_id is None:
            # A coach with no organization can see nobody. Failing closed beats failing
            # open, and it surfaces the broken account instead of leaking a squad.
            return stmt.where(Player.id.is_(None))
        return stmt.where(
            Player.id.in_(
                select(PlayerOrganization.player_id)
                .where(PlayerOrganization.organization_id == caller.organization_id)
                .where(PlayerOrganization.end_date.is_(None))
            )
        )

    if caller.is_player:
        if caller.linked_player_id is None:
            return stmt.where(Player.id.is_(None))
        return stmt.where(Player.id == caller.linked_player_id)

    # Unknown role. Fail closed rather than guessing.
    return stmt.where(Player.id.is_(None))


def may_view(db: Session, caller: Caller, player: Player) -> tuple[bool, str | None]:
    """Whether this caller may see this player's identifying data, and why not.

    Returns (allowed, reason_when_withheld). A scout looking at a minor without scouting
    consent gets (False, reason), which the search service renders as a locked card.
    """
    if caller.is_admin or caller.is_federation:
        return True, None

    if caller.is_player:
        allowed = caller.linked_player_id == player.id
        return allowed, None if allowed else "Not your record."

    if caller.is_coach:
        if caller.organization_id is None:
            return False, "Your account is not attached to an organization."
        in_squad = db.execute(
            select(PlayerOrganization.id)
            .where(PlayerOrganization.player_id == player.id)
            .where(PlayerOrganization.organization_id == caller.organization_id)
            .where(PlayerOrganization.end_date.is_(None))
            .limit(1)
        ).first()
        if in_squad:
            return True, None
        return False, "This player is not in your organization."

    if caller.is_scout:
        if not player.is_minor:
            return True, None
        state = consent_state(db, player.id)
        if state.get(ConsentPurpose.SCOUTING_VISIBILITY.value):
            return True, None
        return False, (
            "This player is a minor and their guardian's consent to be seen by scouts is not "
            "in effect, usually because it was withdrawn."
        )

    return False, "Your role does not permit viewing player records."


def permissions(db: Session, caller: Caller, player: Player) -> dict[str, bool]:
    """The permissions object the player profile renders from.

    The frontend is explicitly not allowed to derive this from the role. See the comment at
    the top of `apps/web/app/(app)/players/[id]/page.tsx`.
    """
    viewable, _ = may_view(db, caller, player)
    if not viewable:
        return {"can_edit": False, "can_log": False, "can_see_flags": False}

    if caller.is_admin:
        return {"can_edit": True, "can_log": True, "can_see_flags": True}

    if caller.is_coach:
        # Coaches only reach here for players in their own organization.
        return {"can_edit": True, "can_log": True, "can_see_flags": True}

    if caller.is_federation:
        # Broad read and review actions, but federations do not edit club records.
        return {"can_edit": False, "can_log": False, "can_see_flags": True}

    if caller.is_scout:
        return {"can_edit": False, "can_log": False, "can_see_flags": True}

    if caller.is_player:
        # A player may manage their own record but does not see the models' flags about
        # themselves. There is no route for them to dispute one yet, so showing it would be
        # telling a child a machine has doubts about them with nothing they can do. Noted as
        # an open fairness question in the player profile wireframe.
        return {"can_edit": True, "can_log": False, "can_see_flags": False}

    return {"can_edit": False, "can_log": False, "can_see_flags": False}


def may_release(db: Session, caller: Caller, player: Player) -> bool:
    """Whether this caller may open a release check on this player: a coach, on a young player of
    their own academy. Nobody else, not even staff: that an academy is thinking of letting a child
    go is not something the child's guardian agreed to share."""
    return caller.is_coach and (player.is_minor or player.tier == "youth") and may_view(db, caller, player)[0]


def may_create_player(
    caller: Caller, organization_id: uuid.UUID | None
) -> tuple[uuid.UUID | None, str | None]:
    """Which organization a new player joins, or why this caller may not add one.

    Returns (organization_id, reason_when_refused). Only coaches and admins add players.

    A coach always adds to their own organization. Naming another one is refused rather than
    quietly corrected, because a coach who typed a different academy believes the player went
    there, and silently putting the child somewhere else is how records end up in the wrong
    squad. An admin has no organization of their own, so must name one.

    The organization matters more than it looks: a player with no current affiliation is
    invisible to every coach, so a player created without one would be saved and then lost.
    """
    if caller.is_coach:
        if caller.organization_id is None:
            return None, "Your account is not attached to an organization."
        if organization_id is not None and organization_id != caller.organization_id:
            return None, "A coach can only add players to their own organization."
        return caller.organization_id, None

    if caller.is_admin:
        if organization_id is None:
            return None, "An admin adding a player must say which organization they join."
        return organization_id, None

    return None, "Your role does not permit adding players."


def redact(player: Player) -> dict:
    """The fields that survive when a player is withheld.

    Enough to say a record exists and roughly who it is about, and nothing that identifies
    the child. No name, no date of birth, no external ids.
    """
    return {
        "id": player.id,
        "full_name": "Withheld",
        "known_as": None,
        "date_of_birth": None,
        "sex": player.sex,
        "nationality": [],
        "is_egypt_eligible": player.is_egypt_eligible,
        "primary_sport": player.primary_sport,
        "tier": player.tier,
        "position": player.position,
        "is_minor": player.is_minor,
        "status": player.status,
    }


def load_caller(db: Session, user: User) -> Caller:
    return Caller(
        user_id=user.id,
        role=user.role,
        organization_id=user.organization_id,
        linked_player_id=user.linked_player_id,
        full_name=user.full_name,
        email=user.email,
        organization_name=user.organization.name if user.organization else None,
    )
