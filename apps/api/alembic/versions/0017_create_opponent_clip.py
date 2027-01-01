"""create opponent clip

Clips of the next opponent, and uploads that are kept only to be cut (docs/decisions/0022-opponent-clips.md).

Revision ID: 0017_create_opponent_clip
Revises: 0016_create_fixture
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0017_create_opponent_clip"
down_revision: str | None = "0016_create_fixture"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = "'receiving', 'waiting', 'processing', 'done', 'failed'"


def upgrade() -> None:
    op.drop_constraint("ck_video_upload_status", "video_upload", type_="check")
    op.create_check_constraint("ck_video_upload_status", "video_upload", f"status IN ({STATUSES}, 'kept')")
    op.alter_column("video_upload", "camera", nullable=True)
    op.create_table(
        "opponent_clip",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("opponent_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("video_upload_id", sa.Uuid(), nullable=True),
        sa.Column("video_mark_id", sa.Uuid(), nullable=True),
        sa.Column("start", sa.Float(), nullable=True),
        sa.Column("end", sa.Float(), nullable=True),
        sa.Column("phase", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["opponent_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["video_upload_id"], ["video_upload.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_mark_id"], ["video_mark.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "opponent_id", "video_mark_id", name="uq_opponent_clip_mark"),
        sa.CheckConstraint("phase IN ('attack', 'defence', 'set_piece', 'other')", name="ck_opponent_clip_phase"),
        sa.CheckConstraint("(video_upload_id IS NULL) <> (video_mark_id IS NULL)", name="ck_opponent_clip_one_source"),
        sa.CheckConstraint(
            "(video_upload_id IS NULL AND start IS NULL AND \"end\" IS NULL) OR "
            "(video_upload_id IS NOT NULL AND start IS NOT NULL AND \"end\" IS NOT NULL AND start >= 0 AND \"end\" > start)",
            name="ck_opponent_clip_times"),
    )
    op.create_index("ix_opponent_clip_about", "opponent_clip", ["organization_id", "opponent_id"])
    op.create_index("ix_opponent_clip_video_upload_id", "opponent_clip", ["video_upload_id"])
    op.create_index("ix_opponent_clip_video_mark_id", "opponent_clip", ["video_mark_id"])


def downgrade() -> None:
    op.drop_table("opponent_clip")
    # Uploads kept only for clips have no place in the older schema. Their files stay in VIDEO_DIR.
    op.execute("DELETE FROM video_upload WHERE status = 'kept' OR camera IS NULL")
    op.alter_column("video_upload", "camera", nullable=False)
    op.drop_constraint("ck_video_upload_status", "video_upload", type_="check")
    op.create_check_constraint("ck_video_upload_status", "video_upload", f"status IN ({STATUSES})")
