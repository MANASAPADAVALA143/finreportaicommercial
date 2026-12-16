# Stateful R2R: company-specific learning (MindBridge-style)
import logging

from .models import Company, JournalHistory, CompanyProfile, ScoringResult, IFRSLineItemLegacy, IFRSLinkLegacy
from app.core.database import engine, Base, SessionLocal

logger = logging.getLogger(__name__)


def init_db():
    """Create DB tables on startup (R2R + IFRS Week 1 + reference models)."""
    import app.db.models  # noqa: F401 - register tables on Base
    import app.models.ifrs_statement  # noqa: F401 - Week 1 TB / GL mapping
    import app.models.bank_recon  # noqa: F401 - enterprise bank reconciliation
    import app.models.bookkeeping  # noqa: F401 - bookkeeping autopilot
    import app.models.connector_client  # noqa: F401 - Tally connector API keys
    import app.models.r2r_learning  # noqa: F401 - R2R client learning loop
    import app.models.fpa_suite  # noqa: F401 - FP&A extended suite snapshots
    import app.models.ifrs_agentic  # noqa: F401 - multi-agent IFRS orchestration
    import app.models.financial_statement_vault  # noqa: F401 - IAS 1 comparative vault
    import app.models.cfo_command_center  # noqa: F401 - CFO Command Center agent runs / briefings
    import app.models.audit_intelligence  # noqa: F401 - Audit Intelligence agent runs
    import app.models.history_models  # noqa: F401 - Historical Intelligence baselines
    import app.models.month_end_close  # noqa: F401 - Month-end close runs
    import app.models.earnings_review  # noqa: F401 - Earnings Reviewer
    import app.models.gl_reconciliation  # noqa: F401 - GL Reconciler
    import app.models.financial_model  # noqa: F401 - FP&A Model Builder
    import app.models.users  # noqa: F401 - RBAC users/companies/audit
    import app.models.uae_accounting  # noqa: F401 - UAE Accounting (Zoho/QBO integration)
    import app.models.uae_accounting_full  # noqa: F401 - UAE Full Accounting Suite
    import app.models.fpa_master  # noqa: F401 - FP&A Master Upload (one file → all modules)
    import app.models.pipeline  # noqa: F401 - Connected bookkeeping pipeline (GL, accruals, recon)
    # R2RHistoricalEntry is already in r2r_learning (imported above) — no extra import needed
    import app.models.workspace  # noqa: F401 - Multi-tenant workspaces
    import app.models.uae_ap  # noqa: F401 - UAE AP vendors & purchase invoices
    import app.models.company_setup  # noqa: F401 - Company onboarding wizard
    import app.models.group_finance  # noqa: F401 - Group CFO intelligence snapshots
    import app.models.workspace_notification  # noqa: F401 - In-app notifications
    import app.models.workspace_audit  # noqa: F401 - Workspace audit log
    import app.models.ifrs16_lease  # noqa: F401 - IFRS 16 lease register
    import app.models.ifrs15_contract  # noqa: F401 - IFRS 15 contracts
    import app.models.ifrs9_ecl  # noqa: F401 - IFRS 9 ECL portfolios
    import app.models.uae_account_classification  # noqa: F401 - GL account FS/CIT classification
    import app.models.client_data  # noqa: F401 - AP + GulfTax client data (AWS RDS)
    import app.models.ap_payment_run  # noqa: F401 - AP Payment Run Center
    import app.models.industry_config  # noqa: F401 - Industry-aware workspace
    from app.core.startup_guard import schema_mutation_decision, skip_unless_allowed

    if skip_unless_allowed(schema_mutation_decision(), "STARTUP SCHEMA MUTATION SKIPPED"):
        Base.metadata.create_all(bind=engine)

        # ── Safe column / table additions for SQLite (create_all skips existing tables)
        try:
            with engine.connect() as conn:
                # meta_json column on je_account_baseline
                existing_cols = {
                    row[1]
                    for row in conn.execute(
                        __import__("sqlalchemy").text("PRAGMA table_info(je_account_baseline)")
                    )
                }
                if "meta_json" not in existing_cols:
                    conn.execute(
                        __import__("sqlalchemy").text(
                            "ALTER TABLE je_account_baseline ADD COLUMN meta_json TEXT"
                        )
                    )
                    conn.commit()
                ar_cols = {
                    row[1]
                    for row in conn.execute(
                        __import__("sqlalchemy").text("PRAGMA table_info(uae_sales_invoices)")
                    )
                }
                for col, ddl in (
                    ("sent_at", "ALTER TABLE uae_sales_invoices ADD COLUMN sent_at DATETIME"),
                    ("paid_date", "ALTER TABLE uae_sales_invoices ADD COLUMN paid_date DATE"),
                    ("payment_reference", "ALTER TABLE uae_sales_invoices ADD COLUMN payment_reference VARCHAR(100)"),
                    ("updated_at", "ALTER TABLE uae_sales_invoices ADD COLUMN updated_at DATETIME"),
                    ("overdue_notified_at", "ALTER TABLE uae_sales_invoices ADD COLUMN overdue_notified_at DATETIME"),
                    ("last_dunning_level", "ALTER TABLE uae_sales_invoices ADD COLUMN last_dunning_level INTEGER DEFAULT 0"),
                    ("last_dunning_sent_at", "ALTER TABLE uae_sales_invoices ADD COLUMN last_dunning_sent_at DATETIME"),
                    ("dunning_count", "ALTER TABLE uae_sales_invoices ADD COLUMN dunning_count INTEGER DEFAULT 0"),
                    ("recurring_template_id", "ALTER TABLE uae_sales_invoices ADD COLUMN recurring_template_id VARCHAR(36)"),
                ):
                    if ar_cols and col not in ar_cols:
                        conn.execute(__import__("sqlalchemy").text(ddl))
                if ar_cols:
                    conn.commit()
                je_cols = {
                    row[1]
                    for row in conn.execute(
                        __import__("sqlalchemy").text("PRAGMA table_info(uae_journal_entries)")
                    )
                }
                for col, ddl in (
                    ("approved_by", "ALTER TABLE uae_journal_entries ADD COLUMN approved_by VARCHAR(200)"),
                    ("approved_at", "ALTER TABLE uae_journal_entries ADD COLUMN approved_at DATETIME"),
                    ("rejection_reason", "ALTER TABLE uae_journal_entries ADD COLUMN rejection_reason VARCHAR(500)"),
                ):
                    if je_cols and col not in je_cols:
                        conn.execute(__import__("sqlalchemy").text(ddl))
                if je_cols:
                    conn.commit()
                pc_cols = {
                    row[1]
                    for row in conn.execute(
                        __import__("sqlalchemy").text("PRAGMA table_info(uae_period_closes)")
                    )
                }
                for col, ddl in (
                    ("multi_currency_revaluation", "ALTER TABLE uae_period_closes ADD COLUMN multi_currency_revaluation BOOLEAN DEFAULT 0"),
                    ("intercompany_balances_reconciled", "ALTER TABLE uae_period_closes ADD COLUMN intercompany_balances_reconciled BOOLEAN DEFAULT 0"),
                    ("ifrs_adjustments_posted", "ALTER TABLE uae_period_closes ADD COLUMN ifrs_adjustments_posted BOOLEAN DEFAULT 0"),
                    ("audit_trail_exported", "ALTER TABLE uae_period_closes ADD COLUMN audit_trail_exported BOOLEAN DEFAULT 0"),
                ):
                    if pc_cols and col not in pc_cols:
                        conn.execute(__import__("sqlalchemy").text(ddl))
                if pc_cols:
                    conn.commit()

                mt_cols = {
                    row[1]
                    for row in conn.execute(
                        __import__("sqlalchemy").text("PRAGMA table_info(mapping_templates)")
                    )
                }
                if mt_cols and "is_system_template" not in mt_cols:
                    conn.execute(
                        __import__("sqlalchemy").text(
                            "ALTER TABLE mapping_templates ADD COLUMN is_system_template BOOLEAN DEFAULT 0"
                        )
                    )
                    conn.commit()

                rbac_cols = {
                    row[1]
                    for row in conn.execute(
                        __import__("sqlalchemy").text("PRAGMA table_info(rbac_users)")
                    )
                }
                if rbac_cols and "product_role" not in rbac_cols:
                    conn.execute(
                        __import__("sqlalchemy").text(
                            "ALTER TABLE rbac_users ADD COLUMN product_role VARCHAR(32) DEFAULT 'full_access'"
                        )
                    )
                    conn.commit()
                if rbac_cols and "tenant_id" not in rbac_cols:
                    conn.execute(
                        __import__("sqlalchemy").text(
                            "ALTER TABLE rbac_users ADD COLUMN tenant_id VARCHAR(36)"
                        )
                    )
                    conn.commit()
        except Exception:
            pass  # Non-SQLite or table doesn't exist yet — create_all handles it

        # ORM columns missing on existing DBs (SQLite + PostgreSQL)
        # Each ALTER TABLE runs in its own transaction so one failure doesn't roll back others.
        try:
            from sqlalchemy import inspect, text

            insp = inspect(engine)
            if insp.has_table("rbac_users"):
                rbac_cols = {c["name"] for c in insp.get_columns("rbac_users")}
                if "product_role" not in rbac_cols:
                    try:
                        with engine.begin() as conn:
                            conn.execute(
                                text(
                                    "ALTER TABLE rbac_users ADD COLUMN product_role VARCHAR(32) DEFAULT 'full_access'"
                                )
                            )
                    except Exception:
                        pass
                if "tenant_id" not in rbac_cols:
                    try:
                        with engine.begin() as conn:
                            conn.execute(text("ALTER TABLE rbac_users ADD COLUMN tenant_id VARCHAR(36)"))
                    except Exception:
                        pass
            # Stateful R2R companies are listed per workspace
            if insp.has_table("companies"):
                if "workspace_id" not in {c["name"] for c in insp.get_columns("companies")}:
                    try:
                        with engine.begin() as conn:
                            conn.execute(text("ALTER TABLE companies ADD COLUMN workspace_id VARCHAR(64)"))
                    except Exception:
                        pass
            # UAE fixed assets — dashboard/_apply_company filters company_id; column missing on some RDS DBs
            if insp.has_table("uae_company_profiles"):
                profile_cols = {c["name"] for c in insp.get_columns("uae_company_profiles")}
                if "parent_company_id" not in profile_cols:
                    try:
                        with engine.begin() as conn:
                            conn.execute(text("ALTER TABLE uae_company_profiles ADD COLUMN parent_company_id VARCHAR(36)"))
                    except Exception:
                        pass
            if insp.has_table("uae_fixed_assets"):
                fa_cols = {c["name"] for c in insp.get_columns("uae_fixed_assets")}
                if "company_id" not in fa_cols:
                    with engine.begin() as conn:
                        conn.execute(
                            text("ALTER TABLE uae_fixed_assets ADD COLUMN company_id VARCHAR(36)")
                        )
                        try:
                            conn.execute(
                                text(
                                    "CREATE INDEX IF NOT EXISTS ix_uae_fixed_assets_company_id "
                                    "ON uae_fixed_assets (company_id)"
                                )
                            )
                        except Exception:
                            pass
        except Exception:
            pass

    db = SessionLocal()
    try:
        from app.core.startup_guard import reference_seed_decision
        from app.services.seed_ifrs_master import seed_if_empty, upsert_missing_master_lines
        from app.services.seed_industry_templates import seed_industry_templates
        from app.services.auth_service import demo_seed_decision, ensure_seed_data

        if skip_unless_allowed(reference_seed_decision(), "REFERENCE SEED SKIPPED"):
            seed_if_empty(db)
            upsert_missing_master_lines(db)
            seed_industry_templates(db)
        allowed, reason = demo_seed_decision()
        if allowed:
            ensure_seed_data()
        else:
            msg = f"DEMO SEED SKIPPED: {reason}"
            logger.warning(msg)
            print(msg)
    finally:
        db.close()


__all__ = [
    "Company",
    "JournalHistory",
    "CompanyProfile",
    "ScoringResult",
    "IFRSLineItemLegacy",
    "IFRSLinkLegacy",
    "engine",
    "SessionLocal",
    "init_db",
]
