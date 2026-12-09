"""create match

One played match between two teams: when, which competition and season, the two clubs and the
score. Each side's statistics are a JSON payload validated by the sport module (`teamPeriods`,
for football `football.team_match.v1`), as team seasons are, so a new match statistic is a
config change. Match insights (ml/pro/insights.py) read it; video events can point at it later.

Revision ID: 0011_create_match
Revises: 0010_create_player_submission
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0011_create_match"
down_revision: str | None = "0010_create_player_submission"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "match",
        sa.Column("sport", sa.Text(), nullable=False),
        sa.Column("competition", sa.Text(), nullable=False),
        sa.Column("season", sa.Text(), nullable=False),
        sa.Column("kickoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("home_organization_id", sa.Uuid(), nullable=False),
        sa.Column("away_organization_id", sa.Uuid(), nullable=False),
        sa.Column("home_score", sa.Integer(), nullable=False),
        sa.Column("away_score", sa.Integer(), nullable=False),
        sa.Column("schema_ref", sa.Text(), nullable=False),
        sa.Column("home_metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("away_metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["home_organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["away_organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "external_id", name="uq_match_source_external_id"),
        sa.CheckConstraint("home_organization_id <> away_organization_id", name="ck_match_two_teams"),
        sa.CheckConstraint("home_score >= 0 AND away_score >= 0", name="ck_match_score"),
    )
    op.create_index("ix_match_competition_season", "match", ["competition", "season"])
    op.create_index("ix_match_home", "match", ["home_organization_id"])
    op.create_index("ix_match_away", "match", ["away_organization_id"])


def downgrade() -> None:
    op.drop_index("ix_match_away", table_name="match")
    op.drop_index("ix_match_home", table_name="match")
    op.drop_index("ix_match_competition_season", table_name="match")
    op.drop_table("match")
