"""Catch up columns that were only ever added via the dev/local SQLite
runtime schema-patch helpers in app/services/statement_generator.py
(ensure_revision_columns, ensure_zoho_columns, ensure_erp_schedule_columns)
and never got a real migration, plus the new Phase 5 company_id link.

Those helpers exist so a developer running against SQLite never has to stop
and write a migration first; they are not a substitute for one, and must
never run against a managed database -- see each helper's docstring. This
migration is the authorised, reviewed equivalent for trial_balances and
erp_connections, additive only, matching the exact column types the
runtime helpers already use so the two stay consistent.

Revision ID: 042_phase345_column_catchup
Revises: 041_adjustment_journals
Create Date: 2026-12-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "042_phase345_column_catchup"
down_revision = "041_adjustment_journals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Phase 1 — comparative-period linkage (ensure_prior_tb_column).
    op.add_column("trial_balances", sa.Column("prior_trial_balance_id", sa.Integer(), nullable=True))
    op.create_index(
        "ix_trial_balances_prior_trial_balance_id", "trial_balances", ["prior_trial_balance_id"]
    )

    # Phase 3 — revised Trial Balance workflow + dynamic recalculation.
    op.add_column("trial_balances", sa.Column("revises_trial_balance_id", sa.Integer(), nullable=True))
    op.create_index(
        "ix_trial_balances_revises_trial_balance_id", "trial_balances", ["revises_trial_balance_id"]
    )
    op.add_column("trial_balances", sa.Column("revision_auto_generated_at", sa.DateTime(), nullable=True))
    op.add_column("trial_balances", sa.Column("last_recalculation_status", sa.String(16), nullable=True))
    op.add_column("trial_balances", sa.Column("last_recalculation_error", sa.Text(), nullable=True))
    op.add_column("trial_balances", sa.Column("last_recalculation_at", sa.DateTime(), nullable=True))
    op.add_column(
        "trial_balances",
        sa.Column("recalculation_in_progress", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    # Phase 5 — optional link to a UAE company record (agent framework's
    # company_id), so the Financial Reporting Agent can find the IFRS
    # statements prepared for this trial balance. Nullable: most trial
    # balances have no such link.
    op.add_column("trial_balances", sa.Column("company_id", sa.String(36), nullable=True))
    op.create_index("ix_trial_balances_company_id", "trial_balances", ["company_id"])

    # Phase 4 — Zoho Books GL integration + shared background scheduler.
    # erp_connections predates Alembic coverage in this project (created via
    # SQLAlchemy metadata.create_all against dev SQLite); only its newer
    # columns are added here. Recreating the base table is out of scope for
    # this migration and would be destructive against an existing database.
    op.add_column("erp_connections", sa.Column("zoho_organization_id", sa.String(128), nullable=True))
    op.add_column("erp_connections", sa.Column("zoho_refresh_token", sa.String(1024), nullable=True))
    op.add_column("erp_connections", sa.Column("sync_interval_minutes", sa.Integer(), nullable=True))
    op.add_column("erp_connections", sa.Column("next_sync_at", sa.DateTime(), nullable=True))
    op.add_column(
        "erp_connections",
        sa.Column("sync_in_progress", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "erp_connections",
        sa.Column("sync_retry_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("erp_connections", sa.Column("last_sync_status", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("erp_connections", "last_sync_status")
    op.drop_column("erp_connections", "sync_retry_count")
    op.drop_column("erp_connections", "sync_in_progress")
    op.drop_column("erp_connections", "next_sync_at")
    op.drop_column("erp_connections", "sync_interval_minutes")
    op.drop_column("erp_connections", "zoho_refresh_token")
    op.drop_column("erp_connections", "zoho_organization_id")

    op.drop_index("ix_trial_balances_company_id", table_name="trial_balances")
    op.drop_column("trial_balances", "company_id")

    op.drop_column("trial_balances", "recalculation_in_progress")
    op.drop_column("trial_balances", "last_recalculation_at")
    op.drop_column("trial_balances", "last_recalculation_error")
    op.drop_column("trial_balances", "last_recalculation_status")
    op.drop_column("trial_balances", "revision_auto_generated_at")
    op.drop_index("ix_trial_balances_revises_trial_balance_id", table_name="trial_balances")
    op.drop_column("trial_balances", "revises_trial_balance_id")
