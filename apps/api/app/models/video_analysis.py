"""VideoAnalysis: one analysed stretch of match video from a fixed camera.

The shared-core rule holds (CLAUDE.md): the columns are what any sport's video analysis has
(which sport, which match if known, which stretch of the video, where it came from), and the
measured numbers are JSON in `report`, each block validated by the sport module's
`videoPeriods` named in `player_schema_ref` and `team_schema_ref`. ml/vision makes the report;
data/pipelines/video loads it. A tracked player is a track, not a named person: identity can
switch when players cross, so the report never names anyone.
"""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class VideoAnalysis(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "video_analysis"

    sport: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    match_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("match.id", ondelete="SET NULL"))
    # The academy whose match it is. Only its coaches may open it. Empty for outside footage
    # loaded by hand, which every coach may open.
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organization.id", ondelete="CASCADE"), index=True)
    # Which stretch of the video was analysed, in seconds from its start.
    start_seconds: Mapped[float] = mapped_column(Float)
    duration_seconds: Mapped[float] = mapped_column(Float)
    player_schema_ref: Mapped[str] = mapped_column(Text)
    team_schema_ref: Mapped[str] = mapped_column(Text)
    # players, teams, pitch, accuracy: see data/pipelines/video/README.md.
    report: Mapped[dict] = mapped_column(JSONB)
    # See enums.PerformanceSource: where the footage came from.
    source: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_video_analysis_source_external_id"),
        CheckConstraint("start_seconds >= 0 AND duration_seconds > 0", name="ck_video_analysis_time"),
        Index("ix_video_analysis_match", "match_id"),
    )
