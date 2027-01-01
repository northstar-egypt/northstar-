"""VideoUpload: a match video a coach sent in, from its arrival to its analysis.

The file is on disk under VIDEO_DIR, named by this row's id, never in the database or the
repository. It waits until somebody starts the worker (data/pipelines/video/work.py), which
writes a VideoAnalysis belonging to the same academy. Design: docs/decisions/0017-video-upload.md.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import BigInteger, CheckConstraint, Date, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class VideoUpload(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "video_upload"

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), index=True)
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user.id", ondelete="SET NULL"))
    video_analysis_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_analysis.id", ondelete="SET NULL"))
    sport: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    played_on: Mapped[date] = mapped_column(Date)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # Pitch length and width in metres, the frame's size, and the marked points in its pixels.
    # Empty when the video is only for cutting clips from: nothing is measured on it.
    camera: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    # receiving (no complete file yet), waiting, processing, done, failed; kept (arrived, only for clips).
    status: Mapped[str] = mapped_column(Text)
    # When failed: what went wrong, in words for the coach.
    problem: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("status IN ('receiving', 'waiting', 'processing', 'done', 'failed', 'kept')",
                        name="ck_video_upload_status"),
        CheckConstraint("size_bytes > 0", name="ck_video_upload_size"),
    )
