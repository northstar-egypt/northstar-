"""Match: one played match between two teams in a competition.

The shared-core rule holds (CLAUDE.md): the columns are what every team sport's match has (when,
which competition and season, the two teams, the score, where it came from), and each side's
statistics are a JSON payload validated by the sport module's `teamPeriods`, named by
`schema_ref` (football: `football.team_match.v1`). Match insights read it (ml/pro/insights.py).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Match(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "match"

    sport: Mapped[str] = mapped_column(Text)
    # The competition's name as published ("Egyptian Premier League") and its season ("2025/26").
    competition: Mapped[str] = mapped_column(Text)
    season: Mapped[str] = mapped_column(Text)
    kickoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    home_organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organization.id", ondelete="CASCADE")
    )
    away_organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organization.id", ondelete="CASCADE")
    )
    home_score: Mapped[int] = mapped_column(Integer)
    away_score: Mapped[int] = mapped_column(Integer)
    # The sport module's team period that validates both sides' metrics.
    schema_ref: Mapped[str] = mapped_column(Text)
    home_metrics: Mapped[dict] = mapped_column(JSONB)
    away_metrics: Mapped[dict] = mapped_column(JSONB)
    # See enums.PerformanceSource.
    source: Mapped[str] = mapped_column(Text)
    # The source's own id for the match, so a reload finds it again. None for a manual entry.
    external_id: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_match_source_external_id"),
        CheckConstraint("home_organization_id <> away_organization_id", name="ck_match_two_teams"),
        CheckConstraint("home_score >= 0 AND away_score >= 0", name="ck_match_score"),
        Index("ix_match_competition_season", "competition", "season"),
        Index("ix_match_home", "home_organization_id"),
        Index("ix_match_away", "away_organization_id"),
    )
