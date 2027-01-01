"""ReleaseDecision: what an academy decided about keeping a young player, and why (services/release.py).

Read only by the coaches of that academy. Rows are only ever added: a changed mind is a new row.
"""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ReleaseRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "release_decision"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"), index=True)
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"))
    # enums.ReleaseDecision: keep, release or wait.
    decision: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    # What the screen said that day: its headline, the place when it showed one, and the questions open.
    shown: Mapped[dict] = mapped_column(JSONB)

    __table_args__ = (
        CheckConstraint("decision IN ('keep', 'release', 'wait')", name="ck_release_decision_decision"),
        Index("ix_release_decision_organization_id", "organization_id"),
    )
