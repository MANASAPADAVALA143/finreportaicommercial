"""H2 — AP settlement JE uniqueness: partial unique index on (tenant, company, source, reference).

Revision ID: 037_ap_settlement_je_uniqueness
Revises: 036_baseline_n
Create Date: 2026-12-16

Adds a partial unique index on uae_journal_entries restricting to posted
AP_SETTLEMENT and ap_payment_run journals with a non-null, non-empty reference.
This makes duplicate settlement retries idempotent at the database layer.

The index is additive (no data loss) and is excluded from rows with blank references,
so existing clean data is not affected.

APPLY ONLY TO: 127.0.0.1:55434 / ap_slice1_baseline_n (Baseline N)
DO NOT apply to 55433, 55435, production, or RDS.
"""
from __future__ import annotations

from alembic import op

revision = "037_ap_settlement_je_uniqueness"
down_revision = "036_baseline_n"
branch_labels = None
depends_on = None

_INDEX_NAME = "uq_je_ap_settlement_ref"

# Sources covered by this uniqueness constraint
_COVERED_SOURCES = ("'AP_SETTLEMENT'", "'ap_payment_run'")


def upgrade() -> None:
    # Preflight: abort if any duplicate settlement references already exist.
    # This should never fire on a clean Baseline N, but fail visibly if it does.
    op.execute(
        f"""
        DO $$ DECLARE dup_count INTEGER;
        BEGIN
          SELECT COUNT(*) INTO dup_count FROM (
            SELECT tenant_id, COALESCE(company_id::text,''), source, reference
            FROM uae_journal_entries
            WHERE source IN ({', '.join(_COVERED_SOURCES)})
              AND status = 'posted'
              AND reference IS NOT NULL AND reference <> ''
            GROUP BY 1,2,3,4
            HAVING COUNT(*) > 1
          ) t;
          IF dup_count > 0 THEN
            RAISE EXCEPTION
              'Migration 037 preflight failed: % duplicate posted settlement '
              'references found. Resolve duplicates before applying this migration.',
              dup_count;
          END IF;
        END $$;
        """
    )

    # Partial unique index — excludes NULL/empty references and non-settlement sources.
    # Cannot use CONCURRENTLY inside a migration transaction; drop IF EXISTS first for idempotency.
    op.execute(f"DROP INDEX IF EXISTS {_INDEX_NAME}")
    op.execute(
        f"""
        CREATE UNIQUE INDEX {_INDEX_NAME}
          ON uae_journal_entries (
            tenant_id,
            COALESCE(company_id::text, ''),
            source,
            reference
          )
          WHERE source IN ({', '.join(_COVERED_SOURCES)})
            AND status = 'posted'
            AND reference IS NOT NULL
            AND reference <> ''
        """
    )


def downgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS {_INDEX_NAME}")
