"""Agent framework tables. Additive only: six new tables, no change to existing ones.

Revision ID: 039_agent_framework
Revises: 038_ar_cash_allocations
Create Date: 2026-12-28
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "039_agent_framework"
down_revision = "038_ar_cash_allocations"
branch_labels = None
depends_on = None


def _id():
    return sa.Column("id", sa.Integer, primary_key=True, autoincrement=True)


def _scope():
    return (sa.Column("workspace_id", sa.String(50), nullable=False), sa.Column("company_id", sa.String(50), nullable=False))


def _ts(name: str, default: bool = False, nullable: bool = True):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now() if default else None, nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "agent_configs", _id(), *_scope(),
        sa.Column("agent_key", sa.String(40), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("model", sa.String(64)),
        sa.Column("disabled_tools", sa.JSON),
        sa.Column("max_steps", sa.Integer, nullable=False, server_default="14"),
        sa.Column("max_cost_usd", sa.Numeric(10, 4), nullable=False, server_default="0.5"),
        sa.Column("daily_cost_limit_usd", sa.Numeric(10, 4), nullable=False, server_default="5"),
        sa.Column("daily_run_limit", sa.Integer, nullable=False, server_default="20"),
        sa.Column("updated_by", sa.String(255)), _ts("updated_at", True),
        sa.UniqueConstraint("workspace_id", "company_id", "agent_key", name="uq_agent_config"),
    )
    counts = [sa.Column(c, sa.Integer, nullable=False, server_default="0") for c in (
        "steps", "turns", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")]
    op.create_table(
        "agent_executions", _id(), *_scope(),
        sa.Column("agent_key", sa.String(40), nullable=False),
        sa.Column("parent_id", sa.Integer, sa.ForeignKey("agent_executions.id", ondelete="SET NULL")),
        sa.Column("trigger", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("trigger_id", sa.Integer),
        sa.Column("idempotency_key", sa.String(200)),
        sa.Column("request_text", sa.Text, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("cancel_requested", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="1"),
        sa.Column("output_json", sa.JSON), sa.Column("verification_json", sa.JSON),
        sa.Column("error_code", sa.String(40)), sa.Column("error", sa.Text),
        sa.Column("instructions_version", sa.String(20)), sa.Column("instructions_sha", sa.String(64)),
        sa.Column("model", sa.String(64)), sa.Column("provider", sa.String(16)),
        *counts,
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("cost_estimated", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("requested_by", sa.String(255)), sa.Column("requested_by_user_id", sa.String(50)),
        _ts("created_at", True), _ts("started_at"), _ts("finished_at"),
        sa.UniqueConstraint("workspace_id", "company_id", "idempotency_key", name="uq_agent_execution_idem"),
    )
    op.create_index("ix_agent_exec_scope", "agent_executions", ["workspace_id", "company_id", "agent_key", "created_at"])
    op.create_index("ix_agent_exec_status", "agent_executions", ["status"])
    op.create_index("ix_agent_executions_parent_id", "agent_executions", ["parent_id"])
    op.create_table(
        "agent_execution_tools", _id(),
        sa.Column("execution_id", sa.Integer, sa.ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False),
        *_scope(),
        sa.Column("step", sa.Integer, nullable=False), sa.Column("tool_name", sa.String(64), nullable=False),
        sa.Column("action_class", sa.String(16), nullable=False), sa.Column("input_json", sa.JSON),
        sa.Column("output_summary", sa.Text), sa.Column("refs", sa.JSON),
        sa.Column("outcome", sa.String(16), nullable=False, server_default="ok"), sa.Column("duration_ms", sa.Integer),
        _ts("created_at", True),
    )
    op.create_index("ix_agent_execution_tools_execution_id", "agent_execution_tools", ["execution_id"])
    op.create_table(
        "agent_findings", _id(),
        sa.Column("execution_id", sa.Integer, sa.ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False),
        *_scope(),
        sa.Column("agent_key", sa.String(40), nullable=False), sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False), sa.Column("title", sa.String(300), nullable=False),
        sa.Column("detail", sa.Text, nullable=False), sa.Column("amount", sa.Numeric(18, 2)), sa.Column("refs", sa.JSON),
        sa.Column("verified", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("status_note", sa.Text), sa.Column("status_by", sa.String(255)), _ts("created_at", True),
    )
    op.create_index("ix_agent_findings_execution_id", "agent_findings", ["execution_id"])
    op.create_index("ix_agent_finding_scope", "agent_findings", ["workspace_id", "company_id", "status"])
    op.create_table(
        "agent_approvals", _id(),
        sa.Column("execution_id", sa.Integer, sa.ForeignKey("agent_executions.id", ondelete="SET NULL")), *_scope(),
        sa.Column("agent_key", sa.String(40), nullable=False), sa.Column("action_type", sa.String(40), nullable=False),
        sa.Column("title", sa.String(300), nullable=False), sa.Column("rationale", sa.Text, nullable=False),
        sa.Column("amount", sa.Numeric(18, 2)), sa.Column("payload_json", sa.JSON, nullable=False),
        sa.Column("payload_sha", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("requested_by", sa.String(255)), sa.Column("requested_by_user_id", sa.String(50)),
        sa.Column("decided_by", sa.String(255)), sa.Column("decision_note", sa.Text), sa.Column("result_json", sa.JSON),
        _ts("created_at", True), _ts("expires_at", nullable=False), _ts("decided_at"),
    )
    op.create_index("ix_agent_approvals_execution_id", "agent_approvals", ["execution_id"])
    op.create_index("ix_agent_approvals_payload_sha", "agent_approvals", ["payload_sha"])
    op.create_index("ix_agent_approval_scope", "agent_approvals", ["workspace_id", "company_id", "status"])
    op.create_table(
        "agent_triggers", _id(), *_scope(),
        sa.Column("agent_key", sa.String(40), nullable=False), sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("event_type", sa.String(40)), sa.Column("cadence", sa.String(16)),
        sa.Column("run_day", sa.Integer), sa.Column("run_hour", sa.Integer),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Dubai"),
        sa.Column("request_text", sa.Text, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        _ts("next_run_at"), _ts("last_run_at"), sa.Column("last_error", sa.Text),
        sa.Column("created_by", sa.String(255)), sa.Column("created_by_user_id", sa.String(50)), _ts("created_at", True),
    )
    op.create_index("ix_agent_triggers_workspace_id", "agent_triggers", ["workspace_id"])
    op.create_index("ix_agent_trigger_due", "agent_triggers", ["enabled", "kind", "next_run_at"])
    # Supabase offers every table in `public` to browsers. Server-only, as in supabase/migrations/068: the backend
    # connects as the table owner, which row level security does not restrict.
    op.execute(
        """
        DO $$
        DECLARE t text; r text;
        BEGIN
          FOREACH t IN ARRAY ARRAY['agent_configs','agent_executions','agent_execution_tools','agent_findings',
                                   'agent_approvals','agent_triggers'] LOOP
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
    for t in ("agent_triggers", "agent_approvals", "agent_findings", "agent_execution_tools", "agent_executions", "agent_configs"):
        op.drop_table(t)
