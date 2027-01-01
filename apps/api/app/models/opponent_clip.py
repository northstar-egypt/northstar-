"""OpponentClip: a few seconds of match video a coach kept about another club (decision 0022).

It points into a video and holds no video itself: either a stretch of a file the academy sent in
(`video_upload_id`, with its start and end), or a moment saved on an analysed clip (`video_mark_id`,
which has its own times). Only the academy's coaches see it.
"""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class OpponentClip(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "opponent_clip"

    # The academy whose work this is, and the club it is about.
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    opponent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"))
    video_upload_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_upload.id", ondelete="CASCADE"), index=True)
    video_mark_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_mark.id", ondelete="CASCADE"), index=True)
    # Seconds from the start of the uploaded file. Empty for a saved moment.
    start: Mapped[float | None] = mapped_column(Float)
    end: Mapped[float | None] = mapped_column(Float)
    # attack, defence, set_piece or other: what the opponent is doing in it.
    phase: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("phase IN ('attack', 'defence', 'set_piece', 'other')", name="ck_opponent_clip_phase"),
        CheckConstraint("(video_upload_id IS NULL) <> (video_mark_id IS NULL)", name="ck_opponent_clip_one_source"),
        CheckConstraint(
            "(video_upload_id IS NULL AND start IS NULL AND \"end\" IS NULL) OR "
            "(video_upload_id IS NOT NULL AND start IS NOT NULL AND \"end\" IS NOT NULL AND start >= 0 AND \"end\" > start)",
            name="ck_opponent_clip_times"),
        UniqueConstraint("organization_id", "opponent_id", "video_mark_id", name="uq_opponent_clip_mark"),
        Index("ix_opponent_clip_about", "organization_id", "opponent_id"),
    )
