"""Generic financial-statement adjustment journals (Phase 2).

Reporting-only overlay tables — never posted to an operational GL. See
app/models/adjustment_journal.py and app/services/adjustment_journal_service.py.

Revision ID: 041_adjustment_journals
Revises: 040_statement_versioning
Create Date: 2026-12-28
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "041_adjustment_journals"
down_revision = "040_statement_versioning"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "adjustment_journals",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("company_id", sa.String(128), nullable=True),
        sa.Column("trial_balance_id", sa.Integer(), sa.ForeignKey("trial_balances.id"), nullable=False),
        sa.Column("reference", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("description", sa.String(512), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("supporting_evidence", sa.Text(), nullable=True),
        sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("prepared_by", sa.String(200), nullable=False),
        sa.Column("submitted_by", sa.String(200), nullable=True),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("reviewed_by", sa.String(200), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by", sa.String(200), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("rejected_by", sa.String(200), nullable=True),
        sa.Column("rejected_at", sa.DateTime(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("reversed_by", sa.String(200), nullable=True),
        sa.Column("reversed_at", sa.DateTime(), nullable=True),
        sa.Column("is_reversed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reversal_of_id", sa.Integer(), sa.ForeignKey("adjustment_journals.id"), nullable=True),
        sa.Column("posted_to_operational_gl", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("trial_balance_id", "reference", name="uq_adj_journal_tb_reference"),
        sa.UniqueConstraint(
            "trial_balance_id", "idempotency_key", name="uq_adj_journal_tb_idempotency"
        ),
    )
    op.create_index(
        "ix_adjustment_journals_tenant_id", "adjustment_journals", ["tenant_id"]
    )
    op.create_index(
        "ix_adjustment_journals_trial_balance_id", "adjustment_journals", ["trial_balance_id"]
    )
    op.create_index(
        "ix_adjustment_journals_company_id", "adjustment_journals", ["company_id"]
    )

    op.create_table(
        "adjustment_journal_lines",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "journal_id", sa.Integer(), sa.ForeignKey("adjustment_journals.id"), nullable=False
        ),
        sa.Column("line_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("gl_code", sa.String(64), nullable=False),
        sa.Column("gl_description", sa.String(512), nullable=True),
        sa.Column("ifrs_statement", sa.String(32), nullable=True),
        sa.Column("ifrs_line_item", sa.String(512), nullable=True),
        sa.Column("ifrs_section", sa.String(512), nullable=True),
        sa.Column("debit_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("credit_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
    )
    op.create_index(
        "ix_adjustment_journal_lines_journal_id", "adjustment_journal_lines", ["journal_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_adjustment_journal_lines_journal_id", table_name="adjustment_journal_lines")
    op.drop_table("adjustment_journal_lines")
    op.drop_index("ix_adjustment_journals_company_id", table_name="adjustment_journals")
    op.drop_index("ix_adjustment_journals_trial_balance_id", table_name="adjustment_journals")
    op.drop_index("ix_adjustment_journals_tenant_id", table_name="adjustment_journals")
    op.drop_table("adjustment_journals")
