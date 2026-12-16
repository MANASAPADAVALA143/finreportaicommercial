"""Baseline N — workspace membership with UUID user identity.

Revision ID: 036_baseline_n
Revises: 035_phase97_consolidation_integrity
Create Date: 2026-12-16

Greenfield Baseline N environments restore the reviewed schema dump.
Do not run 001-035 as a substitute for that dump.
This revision is idempotent so it can record membership objects that
Baseline N already contains.
"""

from __future__ import annotations

from alembic import op

revision = "036_baseline_n"
down_revision = "035_phase97_consolidation_integrity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE workspacerole AS ENUM (
            'owner', 'finance_manager', 'accountant', 'auditor', 'viewer'
          );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS workspace_members (
            id            VARCHAR(36) PRIMARY KEY,
            workspace_id  VARCHAR(36) NOT NULL REFERENCES workspaces(id),
            user_id       UUID NOT NULL REFERENCES rbac_users(id),
            role          workspacerole NOT NULL DEFAULT 'accountant',
            created_at    TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT (NOW() AT TIME ZONE 'utc'),
            CONSTRAINT uq_workspace_user UNIQUE (workspace_id, user_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_workspace_members_workspace_id ON workspace_members (workspace_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_workspace_members_user_id ON workspace_members (user_id)"
    )
    op.execute(
        """
        DO $$ BEGIN
          ALTER TABLE workspace_user_roles
            ADD CONSTRAINT fk_wur_workspace
            FOREIGN KEY (workspace_id) REFERENCES workspaces(id);
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    op.execute(
        """
        DO $$ BEGIN
          ALTER TABLE workspace_user_roles
            ADD CONSTRAINT fk_wur_user
            FOREIGN KEY (user_id) REFERENCES rbac_users(id);
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE workspace_user_roles DROP CONSTRAINT IF EXISTS fk_wur_user")
    op.execute("ALTER TABLE workspace_user_roles DROP CONSTRAINT IF EXISTS fk_wur_workspace")
    op.execute("DROP TABLE IF EXISTS workspace_members")
