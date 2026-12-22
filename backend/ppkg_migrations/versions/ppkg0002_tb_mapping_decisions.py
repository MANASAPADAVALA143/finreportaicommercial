"""TB account mapping decisions

Revision ID: ppkg0002
Revises: ppkg0001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'ppkg0002'
down_revision = 'ppkg0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tb_mapping_decisions",
        sa.Column("id", postgresql.UUID(), primary_key=True),
        sa.Column("sequence", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("account", sa.String(20), nullable=False),
        sa.Column("signature", sa.String(64), nullable=False),
        sa.Column("master_version", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(10), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("decided_by_user_id", postgresql.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["decided_by_user_id"], ["public.rbac_users.id"]),
        sa.CheckConstraint("decision IN ('APPROVED','REJECTED')", name="ck_tb_mapping_decision"),
        schema="ppkg",
    )
    op.create_index("ix_ppkg_tb_mapping_decisions_workspace_id", "tb_mapping_decisions", ["workspace_id"], schema="ppkg")


def downgrade() -> None:
    op.drop_table("tb_mapping_decisions", schema="ppkg")
