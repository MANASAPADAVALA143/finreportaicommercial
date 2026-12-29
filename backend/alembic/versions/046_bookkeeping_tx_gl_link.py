"""Add an explicit, human-triggered bridge from a reviewed Bookkeeping
Autopilot transaction to the real UAE GL. Bookkeeping Autopilot is a
separate engine (its own client_id-scoped tables) from the UAE GL used
by AP/AR/bank-recon -- this does not merge them, it only lets one
transaction at a time be posted as a real journal entry once a human
explicitly asks for it, same pattern as AP's approve-and-post and
bank-recon's post-to-gl.

Revision ID: 046_bookkeeping_tx_gl_link
Revises: 045_recon_workspace_bank_account_link
Create Date: 2026-12-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "046_bookkeeping_tx_gl_link"
down_revision = "045_recon_workspace_bank_account_link"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("bookkeeping_transactions", sa.Column("journal_entry_id", sa.String(36), nullable=True))
    op.add_column("bookkeeping_transactions", sa.Column("posted_by", sa.String(256), nullable=True))
    op.add_column("bookkeeping_transactions", sa.Column("posted_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("bookkeeping_transactions", "posted_at")
    op.drop_column("bookkeeping_transactions", "posted_by")
    op.drop_column("bookkeeping_transactions", "journal_entry_id")
