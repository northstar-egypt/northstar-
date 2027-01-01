"""create fixture

A match still to be played, for the next opponent page (docs/decisions/0021-next-opponent.md).

Revision ID: 0016_create_fixture
Revises: 0015_create_video_mark
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0016_create_fixture"
down_revision: str | None = "0015_create_video_mark"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fixture",
        sa.Column("sport", sa.Text(), nullable=False),
        sa.Column("competition", sa.Text(), nullable=False),
        sa.Column("season", sa.Text(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("home_organization_id", sa.Uuid(), nullable=False),
        sa.Column("away_organization_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["home_organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["away_organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "external_id", name="uq_fixture_source_external_id"),
        sa.CheckConstraint("home_organization_id <> away_organization_id", name="ck_fixture_two_teams"),
    )
    op.create_index("ix_fixture_home", "fixture", ["home_organization_id", "day"])
    op.create_index("ix_fixture_away", "fixture", ["away_organization_id", "day"])


def downgrade() -> None:
    op.drop_table("fixture")
