"""AP extraction integration controls: preparer/approver segregation of
duties, review-exception flag, vendor-match confidence and traceability
to the original extracted document on uae_purchase_invoices.

Revision ID: 043_ap_extraction_controls
Revises: 042_phase345_column_catchup
Create Date: 2026-12-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "043_ap_extraction_controls"
down_revision = "042_phase345_column_catchup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("uae_purchase_invoices", sa.Column("created_by", sa.String(200), nullable=True))
    op.add_column("uae_purchase_invoices", sa.Column("approved_by", sa.String(200), nullable=True))
    op.add_column(
        "uae_purchase_invoices",
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("uae_purchase_invoices", sa.Column("vendor_match_confidence", sa.Numeric(3, 2), nullable=True))
    op.add_column("uae_purchase_invoices", sa.Column("source_document_ref", sa.String(200), nullable=True))
    # Concurrency guard against a check-then-insert race creating two drafts
    # for the same vendor+invoice_number. If duplicates already exist in a
    # given environment, this index creation will fail -- resolve those rows
    # first; do not weaken or skip the uniqueness check to work around it.
    op.create_index(
        "uq_uae_purchase_invoices_tenant_vendor_invoice", "uae_purchase_invoices",
        ["tenant_id", "vendor_id", "invoice_number"], unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_uae_purchase_invoices_tenant_vendor_invoice", table_name="uae_purchase_invoices")
    op.drop_column("uae_purchase_invoices", "source_document_ref")
    op.drop_column("uae_purchase_invoices", "vendor_match_confidence")
    op.drop_column("uae_purchase_invoices", "needs_review")
    op.drop_column("uae_purchase_invoices", "approved_by")
    op.drop_column("uae_purchase_invoices", "created_by")
