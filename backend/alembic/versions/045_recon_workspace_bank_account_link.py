"""Link a reconciliation workspace to the GL bank account it reconciles,
so reviewer sign-off can write the verified reconciled balance back to
UAEBankAccount / UAEBankStatement -- closing the gap where a locked
reconciliation workspace had no downstream effect on working capital's
bank_accounts cross-check (which was always empty).

Revision ID: 045_recon_workspace_bank_account_link
Revises: 044_recon_adjustment_je_link
Create Date: 2026-12-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "045_recon_workspace_bank_account_link"
down_revision = "044_recon_adjustment_je_link"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("recon_workspaces", sa.Column("bank_gl_account_code", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("recon_workspaces", "bank_gl_account_code")
