"""create video_upload, and give a clip its academy

A coach's match video waiting to be processed, being processed, done or failed, with the pitch
points the coach marked on it (docs/decisions/0017-video-upload.md). The file itself is on disk,
never in the database. `video_analysis.organization_id` is the academy a clip belongs to; clips
loaded by hand from outside footage have none and stay open to every coach.

Revision ID: 0014_create_video_upload
Revises: 0013_create_scout_case
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0014_create_video_upload"
down_revision: str | None = "0013_create_scout_case"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("video_analysis", sa.Column("organization_id", sa.Uuid(), nullable=True))
    # CASCADE, not SET NULL: a clip without an academy is open to every coach.
    op.create_foreign_key("fk_video_analysis_organization", "video_analysis", "organization",
                          ["organization_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_video_analysis_organization_id", "video_analysis", ["organization_id"])
    op.create_table(
        "video_upload",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("video_analysis_id", sa.Uuid(), nullable=True),
        sa.Column("sport", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("played_on", sa.Date(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("camera", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["user.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["video_analysis_id"], ["video_analysis.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("status IN ('receiving', 'waiting', 'processing', 'done', 'failed')",
                           name="ck_video_upload_status"),
        sa.CheckConstraint("size_bytes > 0", name="ck_video_upload_size"),
    )
    op.create_index("ix_video_upload_organization_id", "video_upload", ["organization_id"])


def downgrade() -> None:
    op.drop_index("ix_video_upload_organization_id", table_name="video_upload")
    op.drop_table("video_upload")
    op.drop_index("ix_video_analysis_organization_id", table_name="video_analysis")
    op.drop_constraint("fk_video_analysis_organization", "video_analysis", type_="foreignkey")
    op.drop_column("video_analysis", "organization_id")
