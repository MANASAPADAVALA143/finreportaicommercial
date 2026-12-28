"""Financial statement versioning and approval lock.

Phase 1 of the Financial Statement Preparation enhancement: generated
statements must never be silently deleted/overwritten once approved. This
adds a version counter and approval/lock bookkeeping to generated_statements.
Purely additive — existing rows get version=1, is_locked=false, and are left
otherwise untouched. No existing record is treated as having been approved
unless real approval evidence already exists (it does not), so all pre-
existing rows stay unlocked drafts until explicitly approved going forward.

Revision ID: 040_statement_versioning
Revises: 039_agent_framework
Create Date: 2026-12-28
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "040_statement_versioning"
down_revision = "039_agent_framework"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "generated_statements",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "generated_statements",
        sa.Column("is_locked", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("generated_statements", sa.Column("superseded_at", sa.DateTime(), nullable=True))
    op.add_column("generated_statements", sa.Column("reviewed_by", sa.String(200), nullable=True))
    op.add_column("generated_statements", sa.Column("reviewed_at", sa.DateTime(), nullable=True))
    op.add_column("generated_statements", sa.Column("approved_by", sa.String(200), nullable=True))
    op.add_column("generated_statements", sa.Column("approved_at", sa.DateTime(), nullable=True))
    op.add_column("generated_statements", sa.Column("source_fingerprint", sa.String(64), nullable=True))

    # Concurrency guard: two simultaneous regenerations racing to create the
    # same (trial_balance_id, statement_type, version) are resolved by the DB
    # rejecting the second insert, instead of silently producing duplicate
    # "version 2" rows. Callers should treat a unique-violation here as a
    # signal to retry (re-read latest version, recompute next version).
    op.create_unique_constraint(
        "uq_generated_statements_tb_type_version",
        "generated_statements",
        ["trial_balance_id", "statement_type", "version"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_generated_statements_tb_type_version", "generated_statements", type_="unique"
    )
    op.drop_column("generated_statements", "source_fingerprint")
    op.drop_column("generated_statements", "approved_at")
    op.drop_column("generated_statements", "approved_by")
    op.drop_column("generated_statements", "reviewed_at")
    op.drop_column("generated_statements", "reviewed_by")
    op.drop_column("generated_statements", "superseded_at")
    op.drop_column("generated_statements", "is_locked")
    op.drop_column("generated_statements", "version")
