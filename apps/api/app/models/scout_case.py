"""ScoutCase and CaseEntry: one organisation's file on one player, from found to decided.

A case belongs to an organisation, so its scouts work on one player together: who found them,
what each scout saw, and what was decided and why. Coaches of the same organisation and scouts
of others do not see it (routers/cases.py). The shortlist stays each scout's own, with its
private note (models/shortlist_entry.py). Design: docs/decisions/0016-scout-cases.md.

Entries are only ever added. A changed mind is a new decision under the old one, so the file
shows how it got there. The step a case is at is worked out from its entries and the player's
record (services/cases.py), never stored, so it cannot disagree with them.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, SmallInteger, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ScoutCase(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "scout_case"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"), index=True)
    opened_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"))
    # CaseSource: what put the player in front of the scout.
    found_via: Mapped[str] = mapped_column(Text)
    # The list's own sentence on the day the case was opened. Empty when a scout found them.
    found_reason: Mapped[str] = mapped_column(Text, default="")

    entries: Mapped[list[CaseEntry]] = relationship(
        back_populates="case", order_by="CaseEntry.created_at", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("organization_id", "player_id", name="uq_scout_case_org_player"),)


class CaseEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "scout_case_entry"

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scout_case.id", ondelete="CASCADE"), index=True)
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"))
    # CaseEntryKind: a report on a match watched, or a decision.
    kind: Mapped[str] = mapped_column(Text)
    # What the scout saw, or the reason for the decision.
    body: Mapped[str] = mapped_column(Text)
    # Reports only: the day and match watched, and how well the player played, 1 to 5.
    watched_on: Mapped[date | None] = mapped_column(Date)
    match_label: Mapped[str | None] = mapped_column(Text)
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    # Decisions only: CaseVerdict.
    verdict: Mapped[str | None] = mapped_column(Text)

    case: Mapped[ScoutCase] = relationship(back_populates="entries")

    __table_args__ = (
        CheckConstraint(
            "(kind = 'report' AND verdict IS NULL AND watched_on IS NOT NULL AND rating BETWEEN 1 AND 5)"
            " OR (kind = 'decision' AND verdict IN ('sign', 'watch', 'drop')"
            " AND watched_on IS NULL AND rating IS NULL)",
            name="ck_scout_case_entry_kind",
        ),
    )
