"""create scout_case and scout_case_entry

One organisation's file on one player: who found them, the match reports its scouts wrote, and
the decision with its reason (docs/decisions/0016-scout-cases.md). Players already on a
shortlist get a case, opened by whoever saved them first; private notes are not copied.

Revision ID: 0013_create_scout_case
Revises: 0012_create_video_analysis
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0013_create_scout_case"
down_revision: str | None = "0012_create_video_analysis"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _common() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "scout_case",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("player_id", sa.Uuid(), nullable=False),
        sa.Column("opened_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("found_via", sa.Text(), nullable=False),
        sa.Column("found_reason", sa.Text(), nullable=False),
        *_common(),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["player_id"], ["player.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["opened_by_user_id"], ["user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "player_id", name="uq_scout_case_org_player"),
    )
    op.create_index("ix_scout_case_player_id", "scout_case", ["player_id"])
    op.create_table(
        "scout_case_entry",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("author_user_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("watched_on", sa.Date(), nullable=True),
        sa.Column("match_label", sa.Text(), nullable=True),
        sa.Column("rating", sa.SmallInteger(), nullable=True),
        sa.Column("verdict", sa.Text(), nullable=True),
        *_common(),
        sa.ForeignKeyConstraint(["case_id"], ["scout_case.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_user_id"], ["user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "(kind = 'report' AND verdict IS NULL AND watched_on IS NOT NULL AND rating BETWEEN 1 AND 5)"
            " OR (kind = 'decision' AND verdict IN ('sign', 'watch', 'drop')"
            " AND watched_on IS NULL AND rating IS NULL)",
            name="ck_scout_case_entry_kind",
        ),
    )
    op.create_index("ix_scout_case_entry_case_id", "scout_case_entry", ["case_id"])
    op.execute(
        """
        INSERT INTO scout_case (organization_id, player_id, opened_by_user_id, found_via, found_reason,
                                created_at, updated_at)
        SELECT DISTINCT ON (u.organization_id, s.player_id)
               u.organization_id, s.player_id, s.user_id, 'scout', '', s.created_at, s.created_at
        FROM shortlist_entry s
        JOIN "user" u ON u.id = s.user_id
        JOIN player p ON p.id = s.player_id
        WHERE u.organization_id IS NOT NULL AND u.role IN ('scout', 'federation') AND p.merged_into IS NULL
        ORDER BY u.organization_id, s.player_id, s.created_at
        """
    )


def downgrade() -> None:
    op.drop_index("ix_scout_case_entry_case_id", table_name="scout_case_entry")
    op.drop_table("scout_case_entry")
    op.drop_index("ix_scout_case_player_id", table_name="scout_case")
    op.drop_table("scout_case")
