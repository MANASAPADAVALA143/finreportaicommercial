"""AR cash allocations table — multi-invoice receipt application.

Revision ID: 038_ar_cash_allocations
Revises: 037_ap_settlement_je_uniqueness
Create Date: 2026-12-16
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "038_ar_cash_allocations"
down_revision = "037_ap_settlement_je_uniqueness"
branch_labels = None
depends_on = None

# Production's uae_journal_entries.id and uae_sales_invoices.id are native
# Postgres uuid columns (not the String(36) the model file documents as its
# cross-DB default), so the FK columns below must match that type or
# create_table fails. See docs/release-readiness.md.
_UUID = postgresql.UUID(as_uuid=False)


def upgrade() -> None:
    op.create_table(
        "uae_cash_allocations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("company_id", sa.String(36), nullable=True, index=True),
        # Receipt JE (the DR bank / CR 1100 posting that created the receipt)
        sa.Column("receipt_je_id", _UUID, sa.ForeignKey("uae_journal_entries.id"), nullable=False),
        # Invoice being allocated against
        sa.Column("invoice_id", _UUID, sa.ForeignKey("uae_sales_invoices.id"), nullable=False),
        sa.Column("allocated_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("allocation_date", sa.Date, nullable=False),
        sa.Column("reference", sa.String(200), nullable=True),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("created_by", sa.String(200), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
    )

    # Partial unique index — prevents duplicate idempotency key within tenant/company
    op.execute(
        """
        CREATE UNIQUE INDEX uq_cash_alloc_idem
          ON uae_cash_allocations (
            tenant_id,
            COALESCE(company_id::text, ''),
            idempotency_key
          )
          WHERE idempotency_key IS NOT NULL AND idempotency_key <> ''
        """
    )

    # Speed: look up all allocations for a given receipt JE
    op.create_index("ix_cash_alloc_receipt_je", "uae_cash_allocations", ["receipt_je_id"])
    # Speed: all allocations for a given invoice
    op.create_index("ix_cash_alloc_invoice", "uae_cash_allocations", ["invoice_id"])
    # Supabase offers every table in `public` to browsers. Server-only, as in supabase/migrations/068: the backend
    # connects as the table owner, which row level security does not restrict.
    op.execute(
        """
        DO $$
        DECLARE t text; r text;
        BEGIN
          FOREACH t IN ARRAY ARRAY['uae_cash_allocations'] LOOP
            EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
            FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                EXECUTE format('REVOKE ALL ON %I FROM %I', t, r);
              END IF;
            END LOOP;
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_cash_alloc_invoice", table_name="uae_cash_allocations")
    op.drop_index("ix_cash_alloc_receipt_je", table_name="uae_cash_allocations")
    op.execute("DROP INDEX IF EXISTS uq_cash_alloc_idem")
    op.drop_table("uae_cash_allocations")
