"""Fixture: a match still to be played, as the league published it (decision 0021).

A `Match` needs a score, so a match that has none yet is kept here. Once it is played it arrives
as a `Match`, and the next load leaves it out of this table.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Fixture(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "fixture"

    sport: Mapped[str] = mapped_column(Text)
    # As on Match and TeamSeasonStat.
    competition: Mapped[str] = mapped_column(Text)
    season: Mapped[str] = mapped_column(Text)
    # The day only: hours move until late, and sources differ on them.
    day: Mapped[date] = mapped_column(Date)
    home_organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    away_organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    # See enums.PerformanceSource, and the source's own id for the match.
    source: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_fixture_source_external_id"),
        CheckConstraint("home_organization_id <> away_organization_id", name="ck_fixture_two_teams"),
        Index("ix_fixture_home", "home_organization_id", "day"),
        Index("ix_fixture_away", "away_organization_id", "day"),
    )
