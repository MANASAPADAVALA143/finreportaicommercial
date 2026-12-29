"""Link a reconciliation adjustment to the real UAEJournalEntry created when
it is actually posted to GL (closing the bank-recon JE-posting gap: je_posted
was previously a flag nothing ever set).

Revision ID: 044_recon_adjustment_je_link
Revises: 043_ap_extraction_controls
Create Date: 2026-12-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "044_recon_adjustment_je_link"
down_revision = "043_ap_extraction_controls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("recon_adjustments", sa.Column("journal_entry_id", sa.String(36), nullable=True))


def downgrade() -> None:
    op.drop_column("recon_adjustments", "journal_entry_id")
