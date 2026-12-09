"""create video_analysis

One analysed stretch of match video from a fixed camera (ml/vision): who was tracked, how far
and fast they ran, each team's shape over time and where they stood. The numbers are JSON
validated by the sport module's `videoPeriods` (football: `football.video_player.v1` per tracked
player, `football.video_team.v1` per team), so a new video statistic is a config change. It can
point at a match, but need not: a clip from an outside source has no match row.

Revision ID: 0012_create_video_analysis
Revises: 0011_create_match
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0012_create_video_analysis"
down_revision: str | None = "0011_create_match"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "video_analysis",
        sa.Column("sport", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("match_id", sa.Uuid(), nullable=True),
        sa.Column("start_seconds", sa.Float(), nullable=False),
        sa.Column("duration_seconds", sa.Float(), nullable=False),
        sa.Column("player_schema_ref", sa.Text(), nullable=False),
        sa.Column("team_schema_ref", sa.Text(), nullable=False),
        sa.Column("report", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["match_id"], ["match.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "external_id", name="uq_video_analysis_source_external_id"),
        sa.CheckConstraint("start_seconds >= 0 AND duration_seconds > 0", name="ck_video_analysis_time"),
    )
    op.create_index("ix_video_analysis_match", "video_analysis", ["match_id"])


def downgrade() -> None:
    op.drop_index("ix_video_analysis_match", table_name="video_analysis")
    op.drop_table("video_analysis")
