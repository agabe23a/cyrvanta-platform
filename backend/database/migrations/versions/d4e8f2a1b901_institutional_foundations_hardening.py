"""institutional_foundations_hardening

Revision ID: d4e8f2a1b901
Revises: c9b4d1e2a830
Create Date: 2026-12-20 15:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d4e8f2a1b901"
down_revision = "c9b4d1e2a830"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Refresh-token rotation version counter on server sessions (Foundation 10)
    op.add_column(
        "user_sessions",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="1"),
    )

    # 2. Explicit business/regulatory operating mode segregation (Foundation 12)
    op.add_column(
        "workspaces",
        sa.Column("operating_mode", sa.String(length=32), nullable=False, server_default="paper_demo"),
    )

    # 3. Complete deterministic RiskConfig persistence columns (Foundation 2)
    op.add_column(
        "risk_configs",
        sa.Column("max_weekly_loss_pct", sa.Float(), nullable=False, server_default="6.0"),
    )
    op.add_column(
        "risk_configs",
        sa.Column("max_currency_concentration_pct", sa.Float(), nullable=False, server_default="25.0"),
    )
    op.add_column(
        "risk_configs",
        sa.Column("max_strategy_exposure_pct", sa.Float(), nullable=False, server_default="25.0"),
    )
    op.add_column(
        "risk_configs",
        sa.Column("max_correlation_threshold", sa.Float(), nullable=False, server_default="0.8"),
    )
    op.add_column(
        "risk_configs",
        sa.Column("leverage", sa.Float(), nullable=False, server_default="30.0"),
    )
    op.add_column(
        "risk_configs",
        sa.Column("economic_blackout_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "risk_configs",
        sa.Column("economic_pre_event_minutes", sa.Integer(), nullable=False, server_default="15"),
    )
    op.add_column(
        "risk_configs",
        sa.Column("economic_post_event_minutes", sa.Integer(), nullable=False, server_default="15"),
    )
    op.add_column(
        "risk_configs",
        sa.Column("market_hours_guard_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "risk_configs",
        sa.Column("volatility_scaling_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    # 4. Unique sequence integrity & time-range index on append-only audit hash chain (Foundation 10)
    op.create_index(
        "uq_audit_hash_chain_ws_seq",
        "audit_hash_chain",
        ["workspace_id", "seq"],
        unique=True,
    )
    op.create_index(
        "ix_audit_hash_chain_ws_created",
        "audit_hash_chain",
        ["workspace_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_audit_hash_chain_ws_created", table_name="audit_hash_chain")
    op.drop_index("uq_audit_hash_chain_ws_seq", table_name="audit_hash_chain")
    op.drop_column("risk_configs", "volatility_scaling_enabled")
    op.drop_column("risk_configs", "market_hours_guard_enabled")
    op.drop_column("risk_configs", "economic_post_event_minutes")
    op.drop_column("risk_configs", "economic_pre_event_minutes")
    op.drop_column("risk_configs", "economic_blackout_enabled")
    op.drop_column("risk_configs", "leverage")
    op.drop_column("risk_configs", "max_correlation_threshold")
    op.drop_column("risk_configs", "max_strategy_exposure_pct")
    op.drop_column("risk_configs", "max_currency_concentration_pct")
    op.drop_column("risk_configs", "max_weekly_loss_pct")
    op.drop_column("workspaces", "operating_mode")
    op.drop_column("user_sessions", "token_version")
