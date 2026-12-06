"""v127_microstructure_and_session_shield

Revision ID: c9b4d1e2a830
Revises: a517e0f85b72
Create Date: 2026-12-06 13:05:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c9b4d1e2a830"
down_revision = "a517e0f85b72"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "risk_configs",
        sa.Column("max_spread_to_sl_ratio", sa.Float(), nullable=False, server_default="0.45"),
    )
    op.add_column(
        "risk_configs",
        sa.Column("rollover_guard_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "risk_configs",
        sa.Column("enforce_margin_sufficiency", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "risk_configs",
        sa.Column("max_slippage_warning_pips", sa.Float(), nullable=False, server_default="2.0"),
    )
    op.add_column(
        "hybrid_copilot_states",
        sa.Column("session_shield_json", sa.Text(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_column("hybrid_copilot_states", "session_shield_json")
    op.drop_column("risk_configs", "max_slippage_warning_pips")
    op.drop_column("risk_configs", "enforce_margin_sufficiency")
    op.drop_column("risk_configs", "rollover_guard_enabled")
    op.drop_column("risk_configs", "max_spread_to_sl_ratio")
