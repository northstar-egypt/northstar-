"""create video_mark

A moment somebody marked on a match video and kept, what the reading said about it, and whether they
agreed (docs/decisions/0020-saved-moments.md). It goes with its clip, its author or their organisation.

Revision ID: 0015_create_video_mark
Revises: 0014_create_video_upload
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0015_create_video_mark"
down_revision: str | None = "0014_create_video_upload"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "video_mark",
        sa.Column("video_analysis_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=True),
        sa.Column("first_track", sa.Integer(), nullable=False),
        sa.Column("second_track", sa.Integer(), nullable=True),
        sa.Column("kick", sa.Float(), nullable=False),
        sa.Column("arrive", sa.Float(), nullable=True),
        sa.Column("reading", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("was_right", sa.Boolean(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["video_analysis_id"], ["video_analysis.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("kick >= 0 AND (arrive IS NULL) = (second_track IS NULL) AND (arrive IS NULL OR arrive > kick)",
                           name="ck_video_mark_times"),
    )
    op.create_index("ix_video_mark_clip", "video_mark", ["video_analysis_id", "kick"])


def downgrade() -> None:
    op.drop_index("ix_video_mark_clip", table_name="video_mark")
    op.drop_table("video_mark")
