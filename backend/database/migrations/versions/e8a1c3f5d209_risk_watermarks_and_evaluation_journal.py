"""risk_watermarks_and_evaluation_journal

Revision ID: e8a1c3f5d209
Revises: d4e8f2a1b901
Create Date: 2026-12-20 19:50:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e8a1c3f5d209"
down_revision = "d4e8f2a1b901"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "risk_watermarks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("environment", sa.String(length=16), nullable=False, server_default="demo"),
        sa.Column("trading_day_utc", sa.String(length=16), nullable=False),
        sa.Column("week_key_utc", sa.String(length=16), nullable=False),
        sa.Column("start_of_day_equity_usd", sa.Float(), nullable=False),
        sa.Column("high_water_mark_equity_usd", sa.Float(), nullable=False),
        sa.Column("weekly_start_equity_usd", sa.Float(), nullable=False),
        sa.Column("daily_realized_pnl_usd", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("weekly_realized_pnl_usd", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "environment", name="uq_risk_watermarks_ws_env"),
    )
    op.create_index("ix_risk_watermarks_workspace_id", "risk_watermarks", ["workspace_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_risk_watermarks_workspace_id", table_name="risk_watermarks")
    op.drop_table("risk_watermarks")
