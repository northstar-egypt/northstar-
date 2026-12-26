"""VideoMark: a moment somebody marked on a match video and kept.

Only the marks come from the person: who had the ball, who had it next, and when. `reading` is what
ml/vision/reading.py said about them at that time, worked out by the server and never sent by the
browser. `was_right` is the person's own verdict on that answer. Design: docs/decisions/0020-saved-moments.md.
"""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Integer
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class VideoMark(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "video_mark"

    video_analysis_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_analysis.id", ondelete="CASCADE"))
    # Whoever marked it, and their club, scouting group or federation, whose people share it.
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    organization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    # Tracks of the clip's report, not people. The second is empty for a shot.
    first_track: Mapped[int] = mapped_column(Integer)
    second_track: Mapped[int | None] = mapped_column(Integer)
    # Seconds from the clip's start.
    kick: Mapped[float] = mapped_column(Float)
    arrive: Mapped[float | None] = mapped_column(Float)
    # kind, verdict, before, after, metres, forward, xg.
    reading: Mapped[dict] = mapped_column(JSONB)
    was_right: Mapped[bool | None]

    __table_args__ = (
        CheckConstraint("kick >= 0 AND (arrive IS NULL) = (second_track IS NULL) AND (arrive IS NULL OR arrive > kick)",
                        name="ck_video_mark_times"),
        Index("ix_video_mark_clip", "video_analysis_id", "kick"),
    )
