from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings

from app.models.ifrs_statement import (
    GeneratedStatement,
    GLMapping,
    IFRSLink,
    IFRSStatementKind,
    StatementLineItem,
    TrialBalance,
    TrialBalanceLine,
)

logger = logging.getLogger(__name__)

STATEMENT_STRUCTURE: dict[str, dict[str, Any]] = {
    # Prism / IFRS line items — mapping names must match GL → IFRS picks and dropdown master seed.
    "financial_position": {
        "Non-current Assets": [
            ("Property plant and equipment (gross)", 1),
            ("Accumulated depreciation — PPE", 2),
            ("Right-of-use assets", 3),
            ("Accumulated depreciation — ROU", 4),
            ("Goodwill", 5),
            ("Other intangible assets", 6),
            ("Accumulated amortisation — intangibles", 7),
            ("Investments in associates", 8),
            ("Other financial assets", 9),
            ("Deferred tax assets", 10),
            ("TOTAL NON-CURRENT ASSETS", 11, True),
        ],
        "Current Assets": [
            ("Inventories", 20),
            ("Trade and other receivables (gross)", 21),
            ("Loss allowance on receivables", 22),
            ("Contract assets", 23),
            ("Prepayments and other current assets", 24),
            ("Cash and cash equivalents", 25),
            ("TOTAL CURRENT ASSETS", 26, True),
        ],
        "Equity": [
            ("Share capital", 30),
            ("Share premium", 31),
            ("Retained earnings", 32),
            ("Other comprehensive income reserve", 33),
            ("Foreign currency translation reserve", 34),
            ("Revaluation reserve", 35),
            ("TOTAL EQUITY", 36, True),
        ],
        "Non-current Liabilities": [
            ("Borrowings — non-current", 40),
            ("Lease liabilities — non-current", 41),
            ("Deferred tax liabilities", 42),
            ("Employee benefit obligations", 43),
            ("Provisions", 44),
            ("Other non-current liabilities", 45),
            ("TOTAL NON-CURRENT LIABILITIES", 46, True),
        ],
        "Current Liabilities": [
            ("Trade and other payables", 50),
            ("Borrowings — current", 51),
            ("Lease liabilities — current", 52),
            ("Contract liabilities", 53),
            ("Income tax payable", 54),
            ("Accruals and other payables", 55),
            ("TOTAL CURRENT LIABILITIES", 56, True),
        ],
        "TOTAL ASSETS": (60, True),
        "TOTAL LIABILITIES": (61, True),
        "TOTAL LIABILITIES AND EQUITY": (62, True),
    },
    "profit_loss": {
        "Revenue": [
            ("Revenue from contracts with customers", 1),
            ("Other income", 2),
            ("Gain on disposal of PPE", 3),
            ("TOTAL REVENUE", 4, True),
        ],
        "Cost of Sales": [
            ("Cost of goods sold", 10),
            ("Changes in inventories", 11),
            ("GROSS PROFIT", 12, True),
        ],
        "Operating Expenses": [
            ("Employee benefits expense", 20),
            ("Depreciation — PPE", 21),
            ("Depreciation — right-of-use assets", 22),
            ("Amortisation of intangibles", 23),
            ("Impairment of goodwill", 24),
            ("Expected credit loss charge", 25),
            ("Research and development expense", 26),
            ("Selling and distribution expense", 27),
            ("General and administrative expense", 28),
            ("Other operating expenses", 29),
            ("OPERATING PROFIT (EBIT)", 30, True),
        ],
        "Finance Items": [
            ("Finance income", 40),
            ("Finance costs — interest on loans", 41),
            ("Finance costs — interest on leases", 42),
            ("Foreign exchange loss", 43),
            ("Share of profit of associates", 44),
            ("PROFIT BEFORE TAX", 45, True),
        ],
        "Tax": [
            ("Income tax expense — current", 50),
            ("Income tax expense — deferred", 51),
            ("PROFIT FOR THE PERIOD", 52, True),
        ],
    },
    "other_comprehensive_income": {
        "OCI — items that may be reclassified": [
            ("Foreign currency translation differences", 1),
        ],
        "OCI — items that will not be reclassified": [
            ("Remeasurement of defined benefit plans", 10),
            ("Fair value changes — equity instruments", 11),
            ("TOTAL OTHER COMPREHENSIVE INCOME", 20, True),
        ],
    },
    "cash_flows": {
        "Operating Activities": [
            ("Profit for the period", 1),
            ("Adjustments for depreciation", 2),
            ("Adjustments for amortisation", 3),
            ("Adjustments for IFRS 16 depreciation", 4),
            ("Adjustments for IFRS 16 interest", 5),
            ("Adjustments for IFRS 9 impairment", 6),
            ("Changes in trade receivables", 7),
            ("Changes in inventories", 8),
            ("Changes in trade payables", 9),
            ("Changes in contract assets", 10),
            ("Changes in deferred revenue", 11),
            ("Income tax paid", 12),
            ("NET CASH FROM OPERATING", 13, True),
        ],
        "Investing Activities": [
            ("Purchase of property plant equipment", 14),
            ("Proceeds from disposal of PPE", 15),
            ("Purchase of intangible assets", 16),
            ("NET CASH FROM INVESTING", 17, True),
        ],
        "Financing Activities": [
            ("Proceeds from borrowings", 18),
            ("Repayment of borrowings", 19),
            ("Repayment of lease liabilities", 20),
            ("Dividends paid", 21),
            ("NET CASH FROM FINANCING", 22, True),
        ],
        "Cash reconciliation": [
            ("Opening cash and cash equivalents", 23),
            ("Net increase/(decrease) in cash", 24),
            ("Closing cash and cash equivalents", 25),
            ("Balance sheet cash and cash equivalents", 26),
            ("Cash reconciling difference", 27),
        ],
        "NET INCREASE IN CASH": (28, True),
    },
    "equity": {
        "Share capital": [
            ("Share capital - opening", 1),
            ("Share capital - closing", 2),
        ],
        "Share premium": [
            ("Share premium - opening", 3),
            ("Share premium - closing", 4),
        ],
        "Retained earnings": [
            ("Retained earnings - opening", 5),
            ("Profit for the period", 6),
            ("Dividends", 7),
            ("Retained earnings - closing", 8),
        ],
        "OCI reserve": [
            ("OCI reserve - opening", 9),
            ("OCI for the period", 10),
            ("OCI reserve - closing", 11),
        ],
        "Total": [
            ("TOTAL EQUITY - opening", 12),
            ("TOTAL EQUITY", 13),
        ],
    },
}


def _to_decimal(v: float | int | Decimal) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"))


def _create_line(
    db: Session,
    statement_id: int,
    section: str,
    name: str,
    amount: Decimal,
    display_order: int,
    *,
    is_subtotal: bool = False,
    is_total: bool = False,
    indent_level: int = 1,
) -> StatementLineItem:
    li = StatementLineItem(
        statement_id=statement_id,
        ifrs_section=section,
        ifrs_line_item=name,
        amount=amount,
        is_calculated=is_subtotal or is_total,
        is_subtotal=is_subtotal,
        is_total=is_total,
        display_order=display_order,
        indent_level=indent_level,
    )
    db.add(li)
    db.flush()
    return li


def _lookup_line_total(line_totals: dict[str, Decimal], name: str) -> Decimal:
    """Exact key, then case-insensitive / whitespace-normalised match (Claude vs STATEMENT_STRUCTURE)."""
    if name in line_totals:
        return line_totals[name]
    target = name.strip().casefold()
    for k, v in line_totals.items():
        if k.strip().casefold() == target:
            return v
    return Decimal("0.00")


def _mapping_refs_lookup(
    refs: dict[str, list[tuple[int, Decimal, IFRSStatementKind]]], name: str
) -> list[tuple[int, Decimal, IFRSStatementKind]]:
    if name in refs:
        return refs[name]
    target = name.strip().casefold()
    for k, v in refs.items():
        if k.strip().casefold() == target:
            return v
    return []


def _pick(line_totals: dict[str, Decimal], candidates: list[str]) -> Decimal:
    for c in candidates:
        v = _lookup_line_total(line_totals, c)
        if v != 0:
            return v
    return Decimal("0.00")


def _derived_amount(
    stmt_type: str,
    name: str,
    line_totals: dict[str, Decimal],
    mappings: list[GLMapping],
) -> Decimal:
    if stmt_type == "cash_flows":
        if name == "Profit for the period":
            return sum(
                _to_decimal(float(m.trial_balance_line.net_amount or 0))
                for m in mappings
                if m.ifrs_statement == IFRSStatementKind.profit_loss and m.trial_balance_line is not None
            )
        if name == "Adjustments for depreciation":
            return (
                _lookup_line_total(line_totals, "Depreciation — PPE")
                + _lookup_line_total(line_totals, "Depreciation — right-of-use assets")
                + _lookup_line_total(line_totals, "Amortisation of intangibles")
            )
        if name == "Adjustments for amortisation":
            return Decimal("0.00")
        if name == "Changes in trade receivables":
            return _pick(
                line_totals,
                ["Trade and other receivables (gross)", "Trade receivables"],
            )
        if name == "Changes in inventories":
            return _pick(line_totals, ["Inventories"])
        if name == "Changes in trade payables":
            return _pick(line_totals, ["Trade and other payables", "Trade payables"])
        if name == "Income tax paid":
            return _pick(
                line_totals,
                [
                    "Income tax expense — current",
                    "Income tax expense — deferred",
                    "Income tax expense",
                    "Income tax payable",
                    "Tax payable",
                ],
            )
        if name == "Purchase of property plant equipment":
            return _pick(
                line_totals,
                ["Property plant and equipment (gross)", "Property plant and equipment"],
            ) * Decimal("-1")
        if name == "Purchase of intangible assets":
            return _pick(
                line_totals,
                ["Other intangible assets", "Intangible assets"],
            ) * Decimal("-1")
        if name == "Proceeds from borrowings":
            b = _lookup_line_total(line_totals, "Borrowings — current") + _lookup_line_total(
                line_totals, "Borrowings — non-current"
            )
            if b != 0:
                return b
            return _pick(line_totals, ["Long-term borrowings", "Short-term borrowings"])
        if name == "Repayment of lease liabilities":
            ll = _lookup_line_total(line_totals, "Lease liabilities — current") + _lookup_line_total(
                line_totals, "Lease liabilities — non-current"
            )
            if ll != 0:
                return ll * Decimal("-1")
            return _pick(line_totals, ["Lease liabilities"]) * Decimal("-1")
        if name == "Dividends paid":
            return Decimal("0.00")

    if stmt_type == "equity":
        if name == "Share capital - opening":
            return Decimal("0.00")
        if name == "Share capital - closing":
            return _pick(line_totals, ["Share capital"])
        if name == "Retained earnings - opening":
            return Decimal("0.00")
        if name == "Profit for the period":
            return sum(
                _to_decimal(float(m.trial_balance_line.net_amount or 0))
                for m in mappings
                if m.ifrs_statement == IFRSStatementKind.profit_loss and m.trial_balance_line is not None
            )
        if name == "Dividends":
            return Decimal("0.00")
        if name == "Retained earnings - closing":
            return _pick(line_totals, ["Retained earnings"])

    return Decimal("0.00")


_PRIOR_COL_READY = False


def ensure_prior_tb_column(db: Session) -> None:
    """Additive schema patch — prior_trial_balance_id on trial_balances.

    SQLite only (local/dev/test convenience). On any other dialect (Postgres
    in staging/production) this deliberately does NOT run ALTER TABLE —
    schema changes there must go through the reviewed Alembic migration
    (042_phase345_column_catchup), applied by whoever owns that environment."""
    global _PRIOR_COL_READY
    if _PRIOR_COL_READY:
        return
    from sqlalchemy import inspect, text

    bind = db.get_bind()
    dialect = getattr(bind.dialect, "name", "")
    try:
        cols = {c["name"] for c in inspect(bind).get_columns("trial_balances")}
        if "prior_trial_balance_id" in cols:
            _PRIOR_COL_READY = True
            return
    except Exception:
        pass
    if dialect != "sqlite":
        logger.warning(
            "trial_balances is missing prior_trial_balance_id on dialect=%s — run Alembic "
            "migration 042_phase345_column_catchup; runtime patch is SQLite-only and will "
            "not touch this database.", dialect,
        )
        return
    try:
        db.execute(text("ALTER TABLE trial_balances ADD COLUMN prior_trial_balance_id INTEGER"))
        db.commit()
        _PRIOR_COL_READY = True
    except Exception:
        db.rollback()
        logger.exception("Could not add trial_balances.prior_trial_balance_id")


_COMPANY_ID_COL_READY = False


def ensure_company_id_column(db: Session) -> None:
    """Additive schema patch — company_id on trial_balances (Phase 5,
    Financial Reporting Agent link).

    SQLite only (local/dev/test convenience). On any other dialect (Postgres
    in staging/production) this deliberately does NOT run ALTER TABLE —
    schema changes there must go through the reviewed Alembic migration
    (042_phase345_column_catchup), applied by whoever owns that environment."""
    global _COMPANY_ID_COL_READY
    if _COMPANY_ID_COL_READY:
        return
    from sqlalchemy import inspect, text

    bind = db.get_bind()
    dialect = getattr(bind.dialect, "name", "")
    try:
        cols = {c["name"] for c in inspect(bind).get_columns("trial_balances")}
        if "company_id" in cols:
            _COMPANY_ID_COL_READY = True
            return
    except Exception:
        pass
    if dialect != "sqlite":
        logger.warning(
            "trial_balances is missing company_id on dialect=%s — run Alembic migration "
            "042_phase345_column_catchup; runtime patch is SQLite-only and will not touch "
            "this database.", dialect,
        )
        return
    try:
        db.execute(text("ALTER TABLE trial_balances ADD COLUMN company_id VARCHAR(36)"))
        db.commit()
        _COMPANY_ID_COL_READY = True
    except Exception:
        db.rollback()
        logger.exception("Could not add trial_balances.company_id")


_REVISION_COLS_READY = False


def ensure_revision_columns(db: Session) -> None:
    """Additive schema patch — Phase 3 revised-Trial-Balance tracking columns
    on trial_balances, plus the adjustment_reconciliation_decisions table.

    The column ALTERs are SQLite only (local/dev/test convenience). On any
    other dialect (Postgres in staging/production) they are deliberately
    skipped — schema changes there must go through the reviewed Alembic
    migration (042_phase345_column_catchup), applied by whoever owns that
    environment. The table-create below uses checkfirst and is safe on any
    dialect: it only creates a brand-new table, never alters an existing one."""
    global _REVISION_COLS_READY
    if _REVISION_COLS_READY:
        return
    from sqlalchemy import inspect, text

    bind = db.get_bind()
    dialect = getattr(bind.dialect, "name", "")
    needed = {
        "revises_trial_balance_id": "INTEGER",
        "revision_auto_generated_at": "DATETIME" if dialect == "sqlite" else "TIMESTAMP",
        "last_recalculation_status": "VARCHAR(16)",
        "last_recalculation_error": "TEXT",
        "last_recalculation_at": "DATETIME" if dialect == "sqlite" else "TIMESTAMP",
        "recalculation_in_progress": "BOOLEAN",
    }
    try:
        cols = {c["name"] for c in inspect(bind).get_columns("trial_balances")}
    except Exception:
        cols = set()
    missing = {k: v for k, v in needed.items() if k not in cols}
    if missing and dialect != "sqlite":
        logger.warning(
            "trial_balances is missing columns %s on dialect=%s — run Alembic migration "
            "042_phase345_column_catchup; runtime patch is SQLite-only and will not touch "
            "this database.", sorted(missing), dialect,
        )
    elif missing:
        try:
            for col_name, col_type in missing.items():
                default_clause = " DEFAULT 0" if col_type == "BOOLEAN" else ""
                db.execute(text(f"ALTER TABLE trial_balances ADD COLUMN {col_name} {col_type}{default_clause}"))
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Could not add Phase 3 revision columns to trial_balances")
            return

    try:
        from app.models.adjustment_journal import AdjustmentReconciliationDecision

        AdjustmentReconciliationDecision.__table__.create(bind=bind, checkfirst=True)
        if not missing or dialect == "sqlite":
            _REVISION_COLS_READY = True
    except Exception:
        logger.exception("Could not create adjustment_reconciliation_decisions table")


_ZOHO_COLS_READY = False


def ensure_zoho_columns(db: Session) -> None:
    """Additive schema patch — Phase 4 Zoho Books columns on erp_connections.

    SQLite only (local/dev/test convenience). On any other dialect (Postgres
    in staging/production) this deliberately does NOT run ALTER TABLE —
    schema changes there must go through the reviewed Alembic migration
    (042_phase345_column_catchup), applied by whoever owns that environment."""
    global _ZOHO_COLS_READY
    if _ZOHO_COLS_READY:
        return
    from sqlalchemy import inspect, text

    bind = db.get_bind()
    dialect = getattr(bind.dialect, "name", "")
    needed = {
        "zoho_organization_id": "VARCHAR(128)",
        "zoho_refresh_token": "VARCHAR(1024)",
    }
    try:
        cols = {c["name"] for c in inspect(bind).get_columns("erp_connections")}
    except Exception:
        cols = set()
    missing = {k: v for k, v in needed.items() if k not in cols}
    if not missing:
        _ZOHO_COLS_READY = True
        return
    if dialect != "sqlite":
        logger.warning(
            "erp_connections is missing columns %s on dialect=%s — run Alembic migration "
            "042_phase345_column_catchup; runtime patch is SQLite-only and will not touch "
            "this database.", sorted(missing), dialect,
        )
        return
    try:
        for col_name, col_type in missing.items():
            db.execute(text(f"ALTER TABLE erp_connections ADD COLUMN {col_name} {col_type}"))
        db.commit()
        _ZOHO_COLS_READY = True
    except Exception:
        db.rollback()
        logger.exception("Could not add Phase 4 Zoho columns to erp_connections")


_ERP_SCHEDULE_COLS_READY = False


def ensure_erp_schedule_columns(db: Session) -> None:
    """Additive schema patch — Phase 4 Step 2 scheduler columns on
    erp_connections.

    SQLite only (local/dev/test convenience). On any other dialect (Postgres
    in staging/production) this deliberately does NOT run ALTER TABLE —
    schema changes there must go through the reviewed Alembic migration
    (042_phase345_column_catchup), applied by whoever owns that environment."""
    global _ERP_SCHEDULE_COLS_READY
    if _ERP_SCHEDULE_COLS_READY:
        return
    from sqlalchemy import inspect, text

    bind = db.get_bind()
    dialect = getattr(bind.dialect, "name", "")
    needed = {
        "sync_interval_minutes": "INTEGER",
        "next_sync_at": "DATETIME" if dialect == "sqlite" else "TIMESTAMP",
        "sync_in_progress": "BOOLEAN",
        "sync_retry_count": "INTEGER",
        "last_sync_status": "VARCHAR(16)",
    }
    try:
        cols = {c["name"] for c in inspect(bind).get_columns("erp_connections")}
    except Exception:
        cols = set()
    missing = {k: v for k, v in needed.items() if k not in cols}
    if not missing:
        _ERP_SCHEDULE_COLS_READY = True
        return
    if dialect != "sqlite":
        logger.warning(
            "erp_connections is missing columns %s on dialect=%s — run Alembic migration "
            "042_phase345_column_catchup; runtime patch is SQLite-only and will not touch "
            "this database.", sorted(missing), dialect,
        )
        return
    try:
        for col_name, col_type in missing.items():
            default_clause = ""
            if col_type == "BOOLEAN":
                default_clause = " DEFAULT 0"
            elif col_name == "sync_interval_minutes":
                default_clause = " DEFAULT 60"
            elif col_type == "INTEGER":
                default_clause = " DEFAULT 0"
            db.execute(text(f"ALTER TABLE erp_connections ADD COLUMN {col_name} {col_type}{default_clause}"))
        db.commit()
        _ERP_SCHEDULE_COLS_READY = True
    except Exception:
        db.rollback()
        logger.exception("Could not add Phase 4 scheduler columns to erp_connections")


_STATEMENT_VERSION_COLS_READY = False

_STATEMENT_VERSION_COLUMNS = {
    "version": "INTEGER NOT NULL DEFAULT 1",
    "is_locked": "BOOLEAN NOT NULL DEFAULT 0",
    "superseded_at": "DATETIME",
    "reviewed_by": "VARCHAR(200)",
    "reviewed_at": "DATETIME",
    "approved_by": "VARCHAR(200)",
    "approved_at": "DATETIME",
    "source_fingerprint": "VARCHAR(64)",
}


def compute_source_fingerprint(
    tb_lines: list[TrialBalanceLine],
    mappings: list[GLMapping],
    adjustment_fingerprint: str | None = None,
) -> str:
    """Deterministic fingerprint of the TB lines + confirmed mappings (+ the
    currently-approved adjustment journals, Phase 3) used to generate a
    statement version — for lineage and staleness detection. Order-independent;
    only gl_code/net_amount and gl_code->ifrs_line_item pairs are hashed, not
    row ids. `adjustment_fingerprint` is optional and defaults to None so
    existing callers/tests that fingerprint TB+mappings alone are unaffected."""
    import hashlib

    tb_part = sorted(
        (ln.gl_code or "", str(_to_decimal(ln.net_amount or 0))) for ln in tb_lines
    )
    map_part = sorted((m.gl_code or "", m.ifrs_line_item or "") for m in mappings)
    payload = repr((tb_part, map_part, adjustment_fingerprint)).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def compute_adjustment_fingerprint(trial_balance_id: int, db: Session) -> str:
    """Deterministic fingerprint of the adjustment journals currently feeding
    the Adjusted Trial Balance for this trial_balance_id (every journal with
    status == approved, reversals included) — changes exactly when an
    adjustment is approved or reversed, which is what should mark previously
    generated statements as stale."""
    import hashlib

    try:
        from app.services.adjustment_journal_service import get_approved_adjustment_lines

        lines = get_approved_adjustment_lines(trial_balance_id, db)
        parts = sorted(
            (
                line.journal_id,
                line.gl_code or "",
                str(_to_decimal(line.debit_amount or 0)),
                str(_to_decimal(line.credit_amount or 0)),
            )
            for line in lines
        )
    except Exception:
        # No adjustment_journals table in this DB (e.g. a test fixture that
        # only creates the statement-generation tables) -- no adjustments can
        # exist either, so fall back to a stable constant rather than failing
        # fingerprint computation for every trial balance.
        return "unavailable"
    return hashlib.sha256(repr(parts).encode("utf-8")).hexdigest()


def current_combined_fingerprint(trial_balance_id: int, db: Session) -> str:
    """The fingerprint generate_all_statements would stamp on a new version if
    run right now for this trial balance — TB lines + confirmed mappings +
    currently-approved adjustment journals. Used to tell whether an already
    generated statement is stale without actually regenerating it."""
    mappings = (
        db.query(GLMapping)
        .filter(GLMapping.trial_balance_id == trial_balance_id, GLMapping.is_confirmed.is_(True))
        .all()
    )
    tb_lines = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == trial_balance_id).all()
    return compute_source_fingerprint(
        tb_lines, mappings, compute_adjustment_fingerprint(trial_balance_id, db)
    )


def recalculation_status(trial_balance_id: int, db: Session) -> dict[str, Any]:
    """Phase 3 — per-statement-type freshness, computed from real stored state
    (source_fingerprint, version, is_locked, generated_at), not simulated.

    For each IFRSStatementKind that has at least one generated row for this
    trial balance: reports the latest (highest-version) row's version,
    locked/approval status, generated_at, and whether its stored
    source_fingerprint still matches the trial balance's current combined
    fingerprint (TB lines + confirmed mappings + approved adjustments). A
    statement type with no rows yet is reported as "not_generated" rather
    than stale, since there is nothing to compare against."""
    current_fp = current_combined_fingerprint(trial_balance_id, db)
    out: dict[str, Any] = {}
    for kind in IFRSStatementKind:
        latest = (
            db.query(GeneratedStatement)
            .filter(
                GeneratedStatement.trial_balance_id == trial_balance_id,
                GeneratedStatement.statement_type == kind,
            )
            .order_by(GeneratedStatement.version.desc())
            .first()
        )
        if latest is None:
            out[kind.value if hasattr(kind, "value") else str(kind)] = {
                "status": "not_generated",
                "version": None,
                "is_locked": False,
                "generated_at": None,
                "is_stale": False,
            }
            continue
        is_stale = bool(latest.source_fingerprint) and latest.source_fingerprint != current_fp
        out[kind.value if hasattr(kind, "value") else str(kind)] = {
            "status": "stale" if is_stale else "up_to_date",
            "version": latest.version,
            "is_locked": bool(latest.is_locked),
            "generated_at": latest.generated_at.isoformat() if latest.generated_at else None,
            "is_stale": is_stale,
            "source_changed_reason": (
                "Trial balance, GL mapping, or an approved/reversed adjustment "
                "journal changed since this version was generated."
                if is_stale
                else None
            ),
        }
    ensure_revision_columns(db)
    tb = db.query(TrialBalance).filter(TrialBalance.id == trial_balance_id).first()
    out["_trial_balance"] = {
        "last_recalculation_status": getattr(tb, "last_recalculation_status", None) if tb else None,
        "last_recalculation_error": getattr(tb, "last_recalculation_error", None) if tb else None,
        "last_recalculation_at": (
            tb.last_recalculation_at.isoformat()
            if tb is not None and getattr(tb, "last_recalculation_at", None)
            else None
        ),
        "recalculation_in_progress": bool(getattr(tb, "recalculation_in_progress", False)) if tb else False,
    }
    return out


def recalculate_if_stale(
    trial_balance_id: int, db: Session, reason: str
) -> dict[str, Any] | None:
    """Phase 3 — automatic draft recalculation trigger. Called after an event
    that can change generated figures (adjustment approved/reversed, GL
    mapping reconfirmed). Only acts if statements already exist for this
    trial balance (nothing to recalculate otherwise) and at least one is
    actually stale (idempotent: a repeated call with no real source change is
    a no-op, so this never creates duplicate versions on its own). Approved/
    locked statements are never touched -- generate_all_statements already
    enforces that (Phase 1); this function only decides *whether* to call it.
    Returns the new generate_all_statements result dict, or None if nothing
    needed recalculating."""
    existing = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.trial_balance_id == trial_balance_id)
        .first()
    )
    if existing is None:
        return None

    status = recalculation_status(trial_balance_id, db)
    if not any(s.get("is_stale") for s in status.values()):
        return None

    logger.info(
        "Phase 3 auto-recalculation triggered for trial_balance_id=%s (%s)",
        trial_balance_id, reason,
    )
    def _do() -> dict[str, Any]:
        from sqlalchemy.exc import IntegrityError

        attempts = 0
        while True:
            attempts += 1
            try:
                result = generate_all_statements(
                    trial_balance_id, db, apply_ifrs16=False, apply_ifrs15=False, apply_ifrs9=False
                )
                result["recalculation_reason"] = reason
                return result
            except IntegrityError:
                # Concurrent caller already generated the next version number.
                # Roll back and retry once against the now-current state; a
                # second collision is raised up as a real failure rather than
                # retried indefinitely.
                db.rollback()
                if attempts >= 2:
                    raise
                continue

    return _with_recalculation_tracking(trial_balance_id, db, reason, _do)


def _with_recalculation_tracking(trial_balance_id: int, db: Session, reason: str, run_fn):
    """Phase 3 reliability hardening — wraps a statement-generation call with:
    (1) a same-process concurrency guard (recalculation_in_progress), so two
    triggers landing at once don't both run generate_all_statements against
    the same trial balance; (2) persisted success/failure tracking on the
    TrialBalance row itself (last_recalculation_status/_error/_at), so a
    failure is never only a log line -- it is readable via
    recalculation_status() and the trial balance stays visibly stale/failed
    until a retry succeeds. Never raises: the caller (an approval, a mapping
    change, a reconciliation decision) has already committed its own change
    successfully and must not be rolled back by a recalculation problem."""
    ensure_revision_columns(db)
    tb = db.query(TrialBalance).filter(TrialBalance.id == trial_balance_id).first()
    if tb is None:
        return None
    if getattr(tb, "recalculation_in_progress", False):
        logger.info(
            "Phase 3 recalculation skipped (already in progress) for trial_balance_id=%s (%s)",
            trial_balance_id, reason,
        )
        return {"recalculation_failed": False, "skipped_in_progress": True, "recalculation_reason": reason}

    tb.recalculation_in_progress = True
    db.add(tb)
    db.commit()
    try:
        result = run_fn()
        tb.last_recalculation_status = "success"
        tb.last_recalculation_error = None
        tb.last_recalculation_at = datetime.utcnow()
        return result
    except Exception as exc:
        db.rollback()
        # Re-fetch: the rollback above discards the in-progress flag we set,
        # so it and the failure fields are written in a fresh, small commit.
        tb = db.query(TrialBalance).filter(TrialBalance.id == trial_balance_id).first()
        logger.exception(
            "Phase 3 recalculation failed for trial_balance_id=%s (%s)", trial_balance_id, reason,
        )
        if tb is not None:
            tb.last_recalculation_status = "failed"
            tb.last_recalculation_error = str(exc)[:2000]
            tb.last_recalculation_at = datetime.utcnow()
            tb.recalculation_in_progress = False
            db.add(tb)
            db.commit()
        return {
            "recalculation_failed": True,
            "recalculation_reason": reason,
            "error": str(exc)[:500],
        }
    finally:
        if tb is not None:
            tb.recalculation_in_progress = False
            db.add(tb)
            db.commit()


def ensure_statement_version_columns(db: Session) -> None:
    """Additive schema patch — versioning/approval-lock columns on generated_statements.

    SQLite only (local/dev/test convenience). On any other dialect (Postgres in
    staging/production) this deliberately does NOT run ALTER TABLE — schema
    changes there must go through Alembic migration 040_statement_versioning,
    reviewed and applied by whoever owns that environment. If the columns are
    missing on a non-SQLite database, callers will get a normal DB error
    instead of a silent, unreviewed schema change.
    """
    global _STATEMENT_VERSION_COLS_READY
    if _STATEMENT_VERSION_COLS_READY:
        return
    from sqlalchemy import inspect, text

    bind = db.get_bind()
    dialect = getattr(bind.dialect, "name", "")
    try:
        existing = {c["name"] for c in inspect(bind).get_columns("generated_statements")}
    except Exception:
        existing = set()
    missing = {k: v for k, v in _STATEMENT_VERSION_COLUMNS.items() if k not in existing}
    if not missing:
        _STATEMENT_VERSION_COLS_READY = True
        return
    if dialect != "sqlite":
        logger.warning(
            "generated_statements is missing columns %s on dialect=%s — "
            "run Alembic migration 040_statement_versioning; runtime patch is "
            "SQLite-only and will not touch this database.",
            sorted(missing),
            dialect,
        )
        return
    for col_name, col_type in missing.items():
        try:
            db.execute(text(f"ALTER TABLE generated_statements ADD COLUMN {col_name} {col_type}"))
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Could not add generated_statements.%s", col_name)
    _STATEMENT_VERSION_COLS_READY = True


def _adjustment_cash_flow_limitations(trial_balance_id: int, db: Session) -> list[str]:
    try:
        from app.services.adjustment_journal_service import cash_flow_limitations

        return cash_flow_limitations(trial_balance_id, db)
    except Exception:
        logger.exception("Could not compute adjustment cash-flow limitations for tb=%s", trial_balance_id)
        return []


def next_statement_version(trial_balance_id: int, statement_type: str, db: Session) -> int:
    """Next version number for a (trial_balance_id, statement_type) lineage."""
    current_max = (
        db.query(GeneratedStatement.version)
        .filter(
            GeneratedStatement.trial_balance_id == trial_balance_id,
            GeneratedStatement.statement_type == statement_type,
        )
        .order_by(GeneratedStatement.version.desc())
        .first()
    )
    return (current_max[0] + 1) if current_max and current_max[0] else 1


class SeparationOfDutiesError(ValueError):
    """Raised when the same person would both review and approve a statement."""


def mark_statement_reviewed(statement_id: int, reviewed_by: str, db: Session) -> GeneratedStatement:
    """Mark a statement reviewed and lock it against overwrite.

    A reviewed statement is not yet "approved" (final sign-off), but per the
    integrity requirement it must already be protected from being silently
    deleted/overwritten by the next regeneration — not just approved ones.
    """
    ensure_statement_version_columns(db)
    stmt = db.query(GeneratedStatement).filter(GeneratedStatement.id == statement_id).first()
    if not stmt:
        raise ValueError(f"Generated statement {statement_id} not found")
    if stmt.is_locked:
        raise ValueError(f"Statement {statement_id} is already locked ({stmt.status})")
    stmt.status = "reviewed"
    stmt.is_locked = True
    stmt.reviewed_by = reviewed_by
    stmt.reviewed_at = datetime.utcnow()
    db.add(stmt)
    db.commit()
    db.refresh(stmt)
    return stmt


def approve_statement(statement_id: int, approved_by: str, db: Session) -> GeneratedStatement:
    """Mark a statement approved and lock it against future overwrite.

    Approving a statement does not alter financial figures — it only records
    reviewer/approver identity and timestamps and flips `is_locked`, which
    `generate_all_statements` honours by versioning forward instead of
    deleting the locked row.

    Separation of duties: if the statement was reviewed by a named person,
    that same person cannot also be the approver.
    """
    ensure_statement_version_columns(db)
    stmt = db.query(GeneratedStatement).filter(GeneratedStatement.id == statement_id).first()
    if not stmt:
        raise ValueError(f"Generated statement {statement_id} not found")
    if stmt.reviewed_by and approved_by and stmt.reviewed_by.strip().lower() == approved_by.strip().lower():
        raise SeparationOfDutiesError(
            f"{approved_by!r} already reviewed statement {statement_id} and cannot also approve it"
        )
    stmt.status = "approved"
    stmt.is_locked = True
    stmt.approved_by = approved_by
    stmt.approved_at = datetime.utcnow()
    db.add(stmt)
    db.commit()
    db.refresh(stmt)
    return stmt


def _pres_asset(v: Any) -> Decimal:
    return _to_decimal(v)


def _pres_credit_normal(v: Any) -> Decimal:
    d = _to_decimal(v)
    return -d if d < 0 else d


def _amt(totals: dict[str, Decimal], *names: str) -> Decimal:
    for n in names:
        v = _lookup_line_total(totals, n)
        if v != 0:
            return v
    return Decimal("0.00")


def _map_tb_to_ifrs_totals(trial_balance_id: int, db: Session, mappings: list[GLMapping] | None = None) -> dict[str, Decimal]:
    """Roll TB lines into IFRS line items using current-period mappings (match prior by gl_code)."""
    if mappings is None:
        raw = (
            db.query(GLMapping)
            .filter(GLMapping.trial_balance_id == trial_balance_id)
            .order_by(GLMapping.trial_balance_line_id, GLMapping.id.desc())
            .all()
        )
        seen: set[int] = set()
        mappings = []
        for m in raw:
            if m.trial_balance_line_id in seen:
                continue
            seen.add(m.trial_balance_line_id)
            mappings.append(m)
    lines = (
        db.query(TrialBalanceLine)
        .filter(TrialBalanceLine.trial_balance_id == trial_balance_id)
        .all()
    )
    by_code = {ln.gl_code: _to_decimal(ln.net_amount or 0) for ln in lines}
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for m in mappings:
        totals[m.ifrs_line_item] += by_code.get(m.gl_code, Decimal("0.00"))
    return dict(totals)


def check_balance(financial_position: dict[str, Any]) -> dict[str, Any]:
    """Honest IAS 1 check — never plug equity or inflate TLE."""
    total_assets = float(financial_position.get("total_assets") or 0)
    total_liabilities = float(financial_position.get("total_liabilities") or 0)
    total_equity = float(financial_position.get("total_equity") or 0)
    total_liab_equity = total_liabilities + total_equity
    difference = abs(total_assets - total_liab_equity)
    gap_section = None
    if difference >= 1.0:
        if abs(total_assets) < 0.005:
            gap_section = "Assets appear empty — check GL mapping to financial position"
        elif abs(total_equity) < 0.005:
            gap_section = "Equity section"
        elif abs(total_liabilities) < 0.005 and difference > 1:
            gap_section = "Liabilities or equity mapping"
        else:
            gap_section = "Assets vs liabilities + equity"
    return {
        "balanced": difference < 1.0,
        "difference": round(difference, 2),
        "total_assets": round(total_assets, 2),
        "total_liabilities": round(total_liabilities, 2),
        "total_equity": round(total_equity, 2),
        "total_liabilities_and_equity": round(total_liab_equity, 2),
        "gap_section": gap_section,
    }


def integrity_from_grouped_statements(grouped: dict[str, Any]) -> dict[str, Any]:
    """Rebuild badges from persisted statement line items (refresh-safe)."""

    def _exact(stmt_key: str, name: str) -> float:
        block = grouped.get(stmt_key) or {}
        items = block.get("line_items") or block or []
        if isinstance(items, dict):
            items = items.get("line_items") or []
        for li in items:
            label = li.get("ifrs_line_item") or li.get("line_item") or ""
            if label == name:
                return float(li.get("amount") or 0)
        return 0.0

    fp = {
        "total_assets": _exact("financial_position", "TOTAL ASSETS"),
        "total_liabilities": _exact("financial_position", "TOTAL LIABILITIES"),
        "total_equity": _exact("financial_position", "TOTAL EQUITY"),
    }
    # TOTAL EQUITY on FP is a section subtotal name; fall back to equity statement.
    if abs(fp["total_equity"]) < 0.005:
        fp["total_equity"] = _exact("equity", "TOTAL EQUITY")
    closing_cf = _exact("cash_flows", "Closing cash and cash equivalents")
    bs_cash = _exact("cash_flows", "Balance sheet cash and cash equivalents") or _exact(
        "financial_position", "Cash and cash equivalents"
    )
    cash_diff = abs(closing_cf - bs_cash)
    soce_eq = _exact("equity", "TOTAL EQUITY")
    eq_diff = abs(soce_eq - fp["total_equity"])
    return {
        "balance_check": check_balance(fp),
        "cash_flow_reconciliation": {
            "closing_cash": closing_cf,
            "balance_sheet_cash": bs_cash,
            "difference": round(cash_diff, 2),
            "ties": cash_diff < 1.0,
            "opening_cash": _exact("cash_flows", "Opening cash and cash equivalents"),
            "net_movement": _exact("cash_flows", "NET INCREASE IN CASH")
            or _exact("cash_flows", "Net increase/(decrease) in cash"),
        },
        "soce_check": {
            "closing_equity": soce_eq,
            "balance_sheet_equity": fp["total_equity"],
            "difference": round(eq_diff, 2),
            "ties": eq_diff < 1.0,
        },
    }


def generate_cash_flow_statement(
    tb_lines: dict[str, Decimal],
    prior_period_tb_lines: dict[str, Decimal] | None,
    ifrs16_adjustments: list[dict[str, Any]] | None,
    company_id: str,
    period: str,
    db: Session,
    *,
    profit_for_period: Decimal | None = None,
    has_prior: bool = False,
) -> dict[str, Decimal]:
    """IAS 7 indirect method. Amounts are presentation-signed (cash in +, cash out −)."""
    del company_id, db  # signature stability for callers / tests
    cur = tb_lines or {}
    prior = prior_period_tb_lines or {}
    adj = ifrs16_adjustments or []

    def _adj_amount(*needles: str) -> Decimal:
        total = Decimal("0.00")
        for row in adj:
            blob = " ".join(
                str(row.get(k) or "")
                for k in ("gl_code", "ifrs_line_item", "module", "gl_description")
            ).lower()
            if any(n.lower() in blob for n in needles):
                total += abs(_to_decimal(row.get("net_amount") or 0))
        return total

    dep_ppe = abs(_amt(cur, "Depreciation — PPE"))
    dep_rou = abs(_amt(cur, "Depreciation — right-of-use assets"))
    amort = abs(_amt(cur, "Amortisation of intangibles"))
    ifrs16_dep = _adj_amount("IFRS16-DEP", "Depreciation — right-of-use") or dep_rou
    ifrs16_int = _adj_amount("IFRS16-INT", "interest on leases") or abs(
        _amt(cur, "Finance costs — interest on leases")
    )
    ifrs9_imp = _adj_amount("IFRS9-IMP", "Expected credit loss") or abs(
        _amt(cur, "Expected credit loss charge")
    )
    lease_pay = _adj_amount("IFRS16-PAY", "Repayment of lease")
    if lease_pay == 0:
        lease_pay = abs(_amt(cur, "Repayment of lease liabilities"))

    ar = _pres_asset(_amt(cur, "Trade and other receivables (gross)", "Trade receivables"))
    inv = _pres_asset(_amt(cur, "Inventories"))
    ap = _pres_credit_normal(_amt(cur, "Trade and other payables", "Trade payables"))
    ca = _pres_asset(_amt(cur, "Contract assets"))
    dr = _pres_credit_normal(_amt(cur, "Contract liabilities"))
    tax_pay = _pres_credit_normal(_amt(cur, "Income tax payable"))
    cash = _pres_asset(_amt(cur, "Cash and cash equivalents"))
    ppe = _pres_asset(_amt(cur, "Property plant and equipment (gross)", "Property plant and equipment"))
    intang = _pres_asset(_amt(cur, "Other intangible assets", "Intangible assets"))
    borrow = _pres_credit_normal(
        _amt(cur, "Borrowings — current") + _amt(cur, "Borrowings — non-current")
    )
    tax_exp = abs(
        _amt(cur, "Income tax expense — current")
        + _amt(cur, "Income tax expense — deferred")
        + _amt(cur, "Income tax expense")
    )
    dividends = abs(_amt(cur, "Dividends", "Dividends paid"))

    if has_prior:
        ar_p = _pres_asset(_amt(prior, "Trade and other receivables (gross)", "Trade receivables"))
        inv_p = _pres_asset(_amt(prior, "Inventories"))
        ap_p = _pres_credit_normal(_amt(prior, "Trade and other payables", "Trade payables"))
        ca_p = _pres_asset(_amt(prior, "Contract assets"))
        dr_p = _pres_credit_normal(_amt(prior, "Contract liabilities"))
        tax_p = _pres_credit_normal(_amt(prior, "Income tax payable"))
        cash_p = _pres_asset(_amt(prior, "Cash and cash equivalents"))
        ppe_p = _pres_asset(_amt(prior, "Property plant and equipment (gross)", "Property plant and equipment"))
        intang_p = _pres_asset(_amt(prior, "Other intangible assets", "Intangible assets"))
        borrow_p = _pres_credit_normal(
            _amt(prior, "Borrowings — current") + _amt(prior, "Borrowings — non-current")
        )
        ch_ar = ar_p - ar
        ch_inv = inv_p - inv
        ch_ap = ap - ap_p
        ch_ca = ca_p - ca
        ch_dr = dr - dr_p
        tax_paid = -(tax_exp - (tax_pay - tax_p))
        ppe_add = min(Decimal("0.00"), ppe_p - ppe)
        if ppe > ppe_p:
            ppe_add = -(ppe - ppe_p)
            ppe_disp = Decimal("0.00")
        else:
            ppe_add = Decimal("0.00")
            ppe_disp = ppe_p - ppe
        intang_add = -(max(Decimal("0.00"), intang - intang_p))
        borrow_delta = borrow - borrow_p
        proceeds_b = borrow_delta if borrow_delta > 0 else Decimal("0.00")
        repay_b = borrow_delta if borrow_delta < 0 else Decimal("0.00")
        opening_cash = cash_p
    else:
        ch_ar = ch_inv = ch_ap = ch_ca = ch_dr = Decimal("0.00")
        tax_paid = -tax_exp
        ppe_add = Decimal("0.00")
        ppe_disp = Decimal("0.00")
        intang_add = Decimal("0.00")
        proceeds_b = Decimal("0.00")
        repay_b = Decimal("0.00")
        opening_cash = Decimal("0.00")

    profit = profit_for_period if profit_for_period is not None else Decimal("0.00")
    if profit < 0:
        # Credit-normal P&L net profit arrives negative.
        profit = -profit

    dep_total = dep_ppe + (dep_rou if ifrs16_dep == 0 else Decimal("0.00"))
    out: dict[str, Decimal] = {
        "Profit for the period": profit,
        "Adjustments for depreciation": dep_total,
        "Adjustments for amortisation": amort,
        "Adjustments for IFRS 16 depreciation": ifrs16_dep,
        "Adjustments for IFRS 16 interest": ifrs16_int,
        "Adjustments for IFRS 9 impairment": ifrs9_imp,
        "Changes in trade receivables": ch_ar,
        "Changes in inventories": ch_inv,
        "Changes in trade payables": ch_ap,
        "Changes in contract assets": ch_ca,
        "Changes in deferred revenue": ch_dr,
        "Income tax paid": tax_paid,
        "Purchase of property plant equipment": ppe_add,
        "Proceeds from disposal of PPE": ppe_disp,
        "Purchase of intangible assets": intang_add,
        "Proceeds from borrowings": proceeds_b,
        "Repayment of borrowings": repay_b,
        "Repayment of lease liabilities": -abs(lease_pay),
        "Dividends paid": -abs(dividends),
        "Opening cash and cash equivalents": opening_cash,
        "Balance sheet cash and cash equivalents": cash,
    }
    operating = (
        profit
        + dep_total
        + amort
        + ifrs16_dep
        + ifrs16_int
        + ifrs9_imp
        + ch_ar
        + ch_inv
        + ch_ap
        + ch_ca
        + ch_dr
        + tax_paid
    )
    investing = ppe_add + ppe_disp + intang_add
    financing = proceeds_b + repay_b - abs(lease_pay) - abs(dividends)
    net = operating + investing + financing
    closing = opening_cash + net
    recon = cash - closing
    out["NET CASH FROM OPERATING"] = operating
    out["NET CASH FROM INVESTING"] = investing
    out["NET CASH FROM FINANCING"] = financing
    out["Net increase/(decrease) in cash"] = net
    out["NET INCREASE IN CASH"] = net
    out["Closing cash and cash equivalents"] = closing
    out["Cash reconciling difference"] = recon if abs(recon) >= Decimal("1.00") else Decimal("0.00")
    logger.info("IAS 7 cash flow %s profit=%s net=%s closing=%s bs_cash=%s", period, profit, net, closing, cash)
    return out


def generate_equity_statement(
    tb_lines: dict[str, Decimal],
    prior_period_tb_lines: dict[str, Decimal] | None,
    *,
    profit_for_period: Decimal,
    oci_for_period: Decimal,
    has_prior: bool,
    prior_period_end: str | None = None,
) -> dict[str, Decimal]:
    """SOCE — opening from prior TB when available; never hardcode zero as if it were a fact."""
    cur = tb_lines or {}
    prior = prior_period_tb_lines or {}

    sc_c = _pres_credit_normal(_amt(cur, "Share capital"))
    sp_c = _pres_credit_normal(_amt(cur, "Share premium"))
    re_c = _pres_credit_normal(_amt(cur, "Retained earnings"))
    oci_c = _pres_credit_normal(
        _amt(cur, "Other comprehensive income reserve")
        + _amt(cur, "Foreign currency translation reserve")
        + _amt(cur, "Revaluation reserve")
    )
    div = abs(_amt(cur, "Dividends", "Dividends paid"))

    profit = profit_for_period
    if profit < 0:
        profit = -profit
    oci = oci_for_period

    if has_prior:
        sc_o = _pres_credit_normal(_amt(prior, "Share capital"))
        sp_o = _pres_credit_normal(_amt(prior, "Share premium"))
        re_o = _pres_credit_normal(_amt(prior, "Retained earnings"))
        oci_o = _pres_credit_normal(
            _amt(prior, "Other comprehensive income reserve")
            + _amt(prior, "Foreign currency translation reserve")
            + _amt(prior, "Revaluation reserve")
        )
    else:
        # Opening = closing − period movements when prior TB missing (not a silent zero).
        sc_o = sc_c
        sp_o = sp_c
        re_o = re_c - profit + div
        oci_o = oci_c - oci

    re_close = re_o + profit - div
    oci_close = oci_o + oci
    # Prefer BS closing figures when mapped.
    if re_c != 0:
        re_close = re_c
    if oci_c != 0:
        oci_close = oci_c
    if sc_c != 0:
        sc_c_out = sc_c
    else:
        sc_c_out = sc_o
    if sp_c != 0:
        sp_c_out = sp_c
    else:
        sp_c_out = sp_o

    total_open = sc_o + sp_o + re_o + oci_o
    total_close = sc_c_out + sp_c_out + re_close + oci_close
    _ = prior_period_end
    return {
        "Share capital - opening": sc_o,
        "Share capital - closing": sc_c_out,
        "Share premium - opening": sp_o,
        "Share premium - closing": sp_c_out,
        "Retained earnings - opening": re_o,
        "Profit for the period": profit,
        "Dividends": -div,
        "Retained earnings - closing": re_close,
        "OCI reserve - opening": oci_o,
        "OCI for the period": oci,
        "OCI reserve - closing": oci_close,
        "TOTAL EQUITY - opening": total_open,
        "TOTAL EQUITY": total_close,
    }


def inject_ifrs_module_adjustments(
    company_id: str,
    period: str,
    tb_id: str,
    db: Session,
    *,
    apply_ifrs16: bool = True,
    apply_ifrs15: bool = True,
    apply_ifrs9: bool = True,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """
    Before generating statements, pull IFRS 16/15/9
    calculated balances and inject as adjustment lines
    into trial_balance_lines so statement generator
    picks them up automatically.
    """
    from app.services.ifrs_module_bridge import inject_ifrs_module_adjustments as _inject

    return _inject(
        company_id,
        period,
        tb_id,
        db,
        apply_ifrs16=apply_ifrs16,
        apply_ifrs15=apply_ifrs15,
        apply_ifrs9=apply_ifrs9,
        workspace_id=workspace_id,
    )


def generate_all_statements(
    trial_balance_id: int,
    db: Session,
    *,
    apply_ifrs16: bool = True,
    apply_ifrs15: bool = True,
    apply_ifrs9: bool = True,
    company_id: str | None = None,
    workspace_id: str | None = None,
    prior_trial_balance_id: int | None = None,
) -> dict[str, Any]:
    ensure_prior_tb_column(db)
    ensure_statement_version_columns(db)
    tb = db.query(TrialBalance).filter(TrialBalance.id == trial_balance_id).first()
    if not tb:
        raise ValueError("Trial balance not found")
    linked_prior = prior_trial_balance_id or getattr(tb, "prior_trial_balance_id", None)

    ifrs_adj_summary: dict[str, Any] = {
        "applied_count": 0,
        "message": "No IFRS module adjustments applied",
        "adjustments": [],
        "skipped": [],
    }
    try:
        period = str(tb.period_end or tb.period_start or "")
        ifrs_adj_summary = inject_ifrs_module_adjustments(
            company_id or tb.tenant_id,
            period,
            str(trial_balance_id),
            db,
            apply_ifrs16=apply_ifrs16,
            apply_ifrs15=apply_ifrs15,
            apply_ifrs9=apply_ifrs9,
            workspace_id=workspace_id or tb.tenant_id,
        )
    except Exception:
        logger.exception("IFRS module adjustment injection failed for tb=%s", trial_balance_id)

    from app.services.mapping_validator import assert_ready_for_statement_generation

    assert_ready_for_statement_generation(trial_balance_id, db)

    # Statement versioning / approval protection (Phase 1):
    # a locked statement (approved or final) is NEVER deleted or mutated here.
    # Only unlocked draft/in-review statements for this trial balance are
    # replaced in place; locked ones are superseded (timestamped) and the new
    # run creates a fresh version row per statement_type, so approved history
    # is always retrievable.
    existing_statements = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.trial_balance_id == trial_balance_id)
        .all()
    )
    unlocked_ids = [s.id for s in existing_statements if not s.is_locked]
    locked_statements = [s for s in existing_statements if s.is_locked]

    if unlocked_ids:
        existing_line_ids = [
            li.id
            for li in db.query(StatementLineItem.id)
            .filter(StatementLineItem.statement_id.in_(unlocked_ids))
            .all()
        ]
        if existing_line_ids:
            db.query(StatementLineItem).filter(
                StatementLineItem.id.in_(existing_line_ids)
            ).delete(synchronize_session=False)
        db.query(GeneratedStatement).filter(
            GeneratedStatement.id.in_(unlocked_ids)
        ).delete(synchronize_session=False)

    now = datetime.utcnow()
    for locked in locked_statements:
        locked.superseded_at = now
        db.add(locked)
    db.commit()

    raw_mappings = (
        db.query(GLMapping)
        .filter(GLMapping.trial_balance_id == trial_balance_id)
        .order_by(GLMapping.trial_balance_line_id, GLMapping.id.desc())
        .all()
    )
    # Keep newest mapping per trial-balance line to avoid duplicate rerun inflation.
    seen_line_ids: set[int] = set()
    mappings: list[GLMapping] = []
    for m in raw_mappings:
        if m.trial_balance_line_id in seen_line_ids:
            continue
        seen_line_ids.add(m.trial_balance_line_id)
        mappings.append(m)
    # One mapping per gl_code (newest GLMapping.id wins) — extra safety vs duplicate jobs.
    seen_codes: dict[str, GLMapping] = {}
    for m in sorted(mappings, key=lambda x: -x.id):
        gc = (m.gl_code or "").strip()
        if not gc:
            continue
        if gc not in seen_codes:
            seen_codes[gc] = m
    mappings = list(seen_codes.values())

    tb_lines = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == trial_balance_id).all()
    source_fingerprint = compute_source_fingerprint(
        tb_lines, mappings, compute_adjustment_fingerprint(trial_balance_id, db)
    )

    amounts_by_code = {line.gl_code: float(line.net_amount or 0) for line in tb_lines}

    # Phase 2 — approved adjustment-journal overlay (never persisted into
    # trial_balance_lines; recomputed fresh each run, see
    # app.services.adjustment_journal_service for why this can't double-apply).
    try:
        from app.services.adjustment_journal_service import build_adjustment_overlay

        adj_deltas, adj_synthetic_mappings = build_adjustment_overlay(trial_balance_id, db)
        for code, delta in adj_deltas.items():
            amounts_by_code[code] = amounts_by_code.get(code, 0.0) + delta
        mappings = list(mappings) + list(adj_synthetic_mappings)
    except Exception:
        logger.exception("Adjustment journal overlay failed for tb=%s", trial_balance_id)

    line_totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    line_mapping_refs: dict[str, list[tuple[int, Decimal, IFRSStatementKind]]] = defaultdict(list)
    for mapping in mappings:
        amount = _to_decimal(amounts_by_code.get(mapping.gl_code, 0.0))
        line_totals[mapping.ifrs_line_item] += amount
        line_mapping_refs[mapping.ifrs_line_item].append(
            (mapping.trial_balance_line_id, amount, mapping.ifrs_statement)
        )

    if settings.DEBUG:
        for mapping in mappings[:5]:
            match = _lookup_line_total(line_totals, mapping.ifrs_line_item)
            logger.debug(
                "IFRS stmt map check GL %s -> %r line_totals match: %s",
                mapping.gl_code,
                mapping.ifrs_line_item,
                match,
            )

    generated: dict[str, list[dict[str, Any]]] = {}
    fp_rollups: dict[str, Decimal] = {}
    prior_totals: dict[str, Decimal] = {}
    has_prior = False
    if linked_prior:
        try:
            prior_totals = _map_tb_to_ifrs_totals(int(linked_prior), db, mappings)
            has_prior = True
        except Exception:
            logger.exception("Prior TB %s could not be rolled into IFRS totals", linked_prior)
            has_prior = False

    cf_amounts: dict[str, Decimal] = {}
    soce_amounts: dict[str, Decimal] = {}
    balance_check: dict[str, Any] = {
        "balanced": False,
        "difference": 0,
        "total_assets": 0,
        "total_liabilities": 0,
        "total_equity": 0,
        "gap_section": None,
    }
    cash_flow_reconciliation: dict[str, Any] = {}

    for stmt_type in (
        "financial_position",
        "profit_loss",
        "other_comprehensive_income",
        "cash_flows",
        "equity",
    ):
        if stmt_type == "cash_flows":
            profit = Decimal("0.00")
            for r in generated.get("profit_loss") or []:
                if r.get("line_item") == "PROFIT FOR THE PERIOD":
                    profit = _to_decimal(r.get("amount") or 0)
                    break
            cf_amounts = generate_cash_flow_statement(
                line_totals,
                prior_totals if has_prior else None,
                list(ifrs_adj_summary.get("adjustments") or []),
                company_id or tb.tenant_id,
                str(tb.period_end or tb.period_start or ""),
                db,
                profit_for_period=profit,
                has_prior=has_prior,
            )
            closing_cf = float(cf_amounts.get("Closing cash and cash equivalents") or 0)
            bs_cash = float(cf_amounts.get("Balance sheet cash and cash equivalents") or 0)
            cash_diff = abs(closing_cf - bs_cash)
            cash_flow_reconciliation = {
                "has_prior_period": has_prior,
                "opening_cash": float(cf_amounts.get("Opening cash and cash equivalents") or 0),
                "net_movement": float(cf_amounts.get("NET INCREASE IN CASH") or 0),
                "closing_cash": closing_cf,
                "balance_sheet_cash": bs_cash,
                "difference": round(cash_diff, 2),
                "ties": cash_diff < 1.0,
                "note": (
                    None
                    if has_prior
                    else "Prior period TB not uploaded — opening balances not available"
                ),
                "limitations": _adjustment_cash_flow_limitations(trial_balance_id, db),
            }
        elif stmt_type == "equity":
            profit = Decimal("0.00")
            oci = Decimal("0.00")
            for r in generated.get("profit_loss") or []:
                if r.get("line_item") == "PROFIT FOR THE PERIOD":
                    profit = _to_decimal(r.get("amount") or 0)
            for r in generated.get("other_comprehensive_income") or []:
                if r.get("line_item") == "TOTAL OTHER COMPREHENSIVE INCOME":
                    oci = _to_decimal(r.get("amount") or 0)
            soce_amounts = generate_equity_statement(
                line_totals,
                prior_totals if has_prior else None,
                profit_for_period=profit,
                oci_for_period=oci,
                has_prior=has_prior,
                prior_period_end=str(tb.period_end or ""),
            )

        stmt = GeneratedStatement(
            tenant_id=tb.tenant_id,
            trial_balance_id=trial_balance_id,
            statement_type=IFRSStatementKind(stmt_type),
            period_start=tb.period_start,
            period_end=tb.period_end,
            currency=tb.currency,
            status="draft",
            generated_by_ai=True,
            reviewed=False,
            version=next_statement_version(trial_balance_id, stmt_type, db),
            is_locked=False,
            source_fingerprint=source_fingerprint,
        )
        db.add(stmt)
        db.flush()

        out_rows: list[dict[str, Any]] = []
        order = 0
        section_rollups: dict[str, Decimal] = {}

        for section, lines in STATEMENT_STRUCTURE[stmt_type].items():
            if not isinstance(lines, list):
                continue
            section_total = Decimal("0.00")
            for line_def in lines:
                name = line_def[0]
                flagged_total = len(line_def) > 2 and bool(line_def[2])
                if flagged_total:
                    amount = section_total
                    if stmt_type == "financial_position" and section in (
                        "Equity",
                        "Non-current Liabilities",
                        "Current Liabilities",
                    ):
                        amount = _pres_credit_normal(section_total)
                    li = _create_line(
                        db,
                        stmt.id,
                        section,
                        name,
                        amount,
                        order,
                        is_subtotal=True,
                        is_total=False,
                        indent_level=0,
                    )
                else:
                    if stmt_type == "cash_flows" and name in cf_amounts:
                        amount = cf_amounts[name]
                    elif stmt_type == "equity" and name in soce_amounts:
                        amount = soce_amounts[name]
                    else:
                        amount = _lookup_line_total(line_totals, name)
                        if amount == 0:
                            amount = _derived_amount(stmt_type, name, line_totals, mappings)
                    section_total += amount
                    li = _create_line(
                        db,
                        stmt.id,
                        section,
                        name,
                        amount,
                        order,
                        indent_level=1,
                    )
                    refs = _mapping_refs_lookup(line_mapping_refs, name)
                    for trial_balance_line_id, contribution, mapped_stmt in refs:
                        if mapped_stmt != IFRSStatementKind(stmt_type):
                            continue
                        if trial_balance_line_id is None:
                            # Adjustment-journal-only account (no physical TB
                            # line) — its source is the AdjustmentJournalLine,
                            # not a trial_balance_lines row; ifrs_links is
                            # scoped to real TB lines only.
                            continue
                        db.add(
                            IFRSLink(
                                trial_balance_line_id=trial_balance_line_id,
                                statement_line_item_id=li.id,
                                statement_type=stmt_type,
                                amount_contribution=contribution,
                            )
                        )

                out_rows.append(
                    {
                        "section": section,
                        "line_item": name,
                        "amount": float(amount),
                        "is_subtotal": li.is_subtotal,
                        "is_total": li.is_total,
                        "indent_level": li.indent_level,
                    }
                )
                order += 1

            if stmt_type == "financial_position":
                fp_rollups[section] = section_total
            section_rollups[section] = section_total

        if stmt_type == "financial_position":
            total_assets = fp_rollups.get("Current Assets", Decimal("0.00")) + fp_rollups.get(
                "Non-current Assets", Decimal("0.00")
            )
            raw_liab = fp_rollups.get("Current Liabilities", Decimal("0.00")) + fp_rollups.get(
                "Non-current Liabilities", Decimal("0.00")
            )
            raw_equity = fp_rollups.get("Equity", Decimal("0.00"))
            # Presentation: credit-normal liability/equity nets are negative — flip for IAS 1 totals only.
            total_liabilities = _pres_credit_normal(raw_liab)
            total_equity = _pres_credit_normal(raw_equity)
            tle = total_liabilities + total_equity
            balance_check = check_balance(
                {
                    "total_assets": float(total_assets),
                    "total_liabilities": float(total_liabilities),
                    "total_equity": float(total_equity),
                }
            )

            fp_total_lookup = {
                "TOTAL ASSETS": total_assets,
                "TOTAL LIABILITIES": total_liabilities,
                "TOTAL LIABILITIES AND EQUITY": tle,
            }
            for total_name, amount in fp_total_lookup.items():
                li = _create_line(
                    db,
                    stmt.id,
                    "TOTALS",
                    total_name,
                    amount,
                    order,
                    is_total=True,
                    indent_level=0,
                )
                out_rows.append(
                    {
                        "section": "TOTALS",
                        "line_item": total_name,
                        "amount": float(amount),
                        "is_subtotal": li.is_subtotal,
                        "is_total": li.is_total,
                        "indent_level": li.indent_level,
                    }
                )
                order += 1
        elif stmt_type == "cash_flows":
            net_cash = cf_amounts.get("NET INCREASE IN CASH") or (
                section_rollups.get("Operating Activities", Decimal("0.00"))
                + section_rollups.get("Investing Activities", Decimal("0.00"))
                + section_rollups.get("Financing Activities", Decimal("0.00"))
            )
            # Keep cash flow total in section rollups so structured total rows can reuse it.
            section_rollups["NET INCREASE IN CASH"] = net_cash
            li = _create_line(
                db,
                stmt.id,
                "TOTALS",
                "NET INCREASE IN CASH",
                net_cash,
                order,
                is_total=True,
                indent_level=0,
            )
            out_rows.append(
                {
                    "section": "TOTALS",
                    "line_item": "NET INCREASE IN CASH",
                    "amount": float(net_cash),
                    "is_subtotal": li.is_subtotal,
                    "is_total": li.is_total,
                    "indent_level": li.indent_level,
                }
            )

        generated[stmt_type] = out_rows
        db.commit()

    from app.services.board_pack_seed import seed_commentary_and_risks_for_trial_balance

    tb_row = db.query(TrialBalance).filter(TrialBalance.id == trial_balance_id).first()
    if tb_row:
        tb_data_seed = build_tb_data_from_db(trial_balance_id, db)
        pl_stmt = (
            db.query(GeneratedStatement)
            .filter(
                GeneratedStatement.trial_balance_id == trial_balance_id,
                GeneratedStatement.statement_type == IFRSStatementKind.profit_loss,
            )
            .first()
        )
        fp_stmt = (
            db.query(GeneratedStatement)
            .filter(
                GeneratedStatement.trial_balance_id == trial_balance_id,
                GeneratedStatement.statement_type == IFRSStatementKind.financial_position,
            )
            .first()
        )
        pl_lines_seed: list[StatementLineItem] = []
        fp_lines_seed: list[StatementLineItem] = []
        if pl_stmt:
            pl_lines_seed = (
                db.query(StatementLineItem)
                .filter(StatementLineItem.statement_id == pl_stmt.id)
                .order_by(StatementLineItem.display_order)
                .all()
            )
        if fp_stmt:
            fp_lines_seed = (
                db.query(StatementLineItem)
                .filter(StatementLineItem.statement_id == fp_stmt.id)
                .order_by(StatementLineItem.display_order)
                .all()
            )
        ai_commentary = None
        try:
            from app.services.commentary_generator import try_generate_commentary_from_statements_only

            ai_commentary = try_generate_commentary_from_statements_only(
                company_name=tb_row.company_name,
                period_label=str(tb_row.period_end or tb_data_seed.get("period_end") or ""),
                currency=tb_row.currency or "USD",
                pl_lines=pl_lines_seed,
                fp_lines=fp_lines_seed,
                tb_headlines=tb_data_seed,
            )
        except Exception:
            ai_commentary = None

        seed_commentary_and_risks_for_trial_balance(
            db,
            trial_balance_id,
            tb_row.tenant_id,
            tb_data_seed,
            pl_lines_seed,
            fp_lines_seed,
            commentary_texts=ai_commentary,
        )

    soce_close = float(soce_amounts.get("TOTAL EQUITY") or 0)
    fp_equity = float(balance_check.get("total_equity") or 0)
    soce_check = {
        "closing_equity": soce_close,
        "balance_sheet_equity": fp_equity,
        "difference": round(abs(soce_close - fp_equity), 2),
        "ties": abs(soce_close - fp_equity) < 1.0,
        "has_prior_period": has_prior,
        "opening_note": (
            None
            if has_prior
            else "Opening as per prior TB — not uploaded"
        ),
    }

    return {
        "trial_balance_id": trial_balance_id,
        "statements": generated,
        "generated_at": datetime.utcnow().isoformat(),
        "ifrs_module_adjustments": ifrs_adj_summary,
        "balance_check": balance_check,
        "cash_flow_reconciliation": cash_flow_reconciliation,
        "soce_check": soce_check,
        "prior_trial_balance_id": int(linked_prior) if linked_prior else None,
    }


SUPPORTING_SCHEDULE_CATEGORIES: list[tuple[str, str]] = [
    ("ppe_cost", "Property, plant and equipment"),
    ("rou_asset", "Right-of-use assets"),
    ("trade_receivables", "Trade and other receivables"),
    ("trade_payables", "Trade and other payables"),
    ("inventories", "Inventories"),
    ("provisions", "Provisions"),
    ("total_borrowings", "Borrowings"),
    ("deferred_tax_liability", "Deferred tax (net)"),
    ("total_equity", "Equity"),
]


def build_net_movement_schedules(tb_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Phase 5 — supporting schedules. Opening/closing/net movement per
    category, built only from the comparative-period figures build_tb_data_from_db
    already merges in under a prior_ prefix -- no new source of data, no
    transaction-level detail, so only a net movement is reported. Returns
    [] if there is no comparative period (nothing to compute a movement
    from, and reporting a schedule of zeros would misleadingly imply
    "confirmed no movement" rather than "no prior period on file")."""
    if not tb_data.get("has_comparative"):
        return []
    currency = tb_data.get("currency", "USD")
    rows: list[dict[str, Any]] = []
    for key, label in SUPPORTING_SCHEDULE_CATEGORIES:
        closing = float(tb_data.get(key) or 0.0)
        opening = float(tb_data.get(f"prior_{key}") or 0.0)
        if closing == 0.0 and opening == 0.0:
            continue
        rows.append(
            {
                "category": label,
                "currency": currency,
                "opening_balance": round(opening, 2),
                "closing_balance": round(closing, 2),
                "net_movement": round(closing - opening, 2),
                "movement_type": "net",
                "note": (
                    "Net movement only — a trial balance holds closing balances, not "
                    "transaction detail, so a breakdown into specific causes (e.g. "
                    "additions vs. disposals, new borrowings vs. repayments) is not "
                    "available from this data and is not estimated."
                ),
            }
        )
    return rows


def build_tb_data_from_db(
    trial_balance_id: int,
    db: Session,
    *,
    prior_trial_balance_id: int | None = None,
    manual_prior: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build tb_data for disclosure_generator / compliance_checker from TB lines
    and latest GL mappings per line.

    Optional ``prior_trial_balance_id`` merges prior-year metrics with a ``prior_`` prefix
    for IAS 1 comparative disclosure prompts (additive; does not change statement DB rows).
    ``manual_prior`` supplies Option C key totals when no prior TB exists.
    """
    tb = db.query(TrialBalance).filter(TrialBalance.id == trial_balance_id).first()
    if not tb:
        raise ValueError("Trial balance not found")

    if prior_trial_balance_id is None:
        prior_trial_balance_id = getattr(tb, "prior_trial_balance_id", None)

    lines = (
        db.query(TrialBalanceLine)
        .filter(TrialBalanceLine.trial_balance_id == trial_balance_id)
        .all()
    )
    raw_mappings = (
        db.query(GLMapping)
        .filter(GLMapping.trial_balance_id == trial_balance_id)
        .order_by(GLMapping.trial_balance_line_id, GLMapping.id.desc())
        .all()
    )
    seen_line_ids: set[int] = set()
    mappings: list[GLMapping] = []
    for m in raw_mappings:
        if m.trial_balance_line_id in seen_line_ids:
            continue
        seen_line_ids.add(m.trial_balance_line_id)
        mappings.append(m)

    amounts_by_code = {line.gl_code: float(line.net_amount or 0) for line in lines}
    amounts: dict[str, float] = {}
    ecl_from_mapping = 0.0
    ecl_keys = (
        "loss allowance",
        "ecl provision",
        "allowance for doubtful",
        "expected credit loss",
    )
    for m in mappings:
        amt = amounts_by_code.get(m.gl_code, 0.0)
        key = m.ifrs_line_item
        amounts[key] = amounts.get(key, 0.0) + amt
        low = key.lower()
        if any(k in low for k in ecl_keys):
            ecl_from_mapping += abs(amt)

    def get(key: str, default: float = 0.0) -> float:
        return float(amounts.get(key, default))

    trade_rec = get("Trade and other receivables (gross)") + get("Trade receivables")
    loss_allowance = abs(get("Loss allowance on receivables"))
    default_ecl = trade_rec * 0.03 if trade_rec else 0.0
    ecl_provision = ecl_from_mapping if ecl_from_mapping > 0 else (loss_allowance if loss_allowance else default_ecl)

    def fp_section_sum(section: str) -> float:
        block = STATEMENT_STRUCTURE["financial_position"].get(section)
        if not isinstance(block, list):
            return 0.0
        s = 0.0
        for line_def in block:
            if len(line_def) > 2 and line_def[2]:
                continue
            s += get(line_def[0])
        return s

    ca = fp_section_sum("Current Assets")
    nca = fp_section_sum("Non-current Assets")
    cl = fp_section_sum("Current Liabilities")
    ncl = fp_section_sum("Non-current Liabilities")
    eq = fp_section_sum("Equity")

    out: dict[str, Any] = {
        "company_name": tb.company_name,
        "period_end": str(tb.period_end) if tb.period_end else "",
        "period_start": str(tb.period_start) if tb.period_start else "",
        "currency": tb.currency or "USD",
        "cash": get("Cash and cash equivalents"),
        "trade_receivables": trade_rec,
        "trade_payables": get("Trade and other payables") + get("Trade payables"),
        "inventories": get("Inventories"),
        "provisions": get("Provisions"),
        "has_inventory": get("Inventories") > 0,
        "ppe_cost": get("Property plant and equipment (gross)") + get("Property plant and equipment"),
        "ppe_accumulated_depreciation": 0.0,
        "ppe_additions": 0.0,
        "ppe_disposals": 0.0,
        "dep_on_disposals": 0.0,
        "rou_asset": get("Right-of-use assets"),
        "total_assets": ca + nca,
        "total_liabilities": cl + ncl,
        "total_equity": eq,
        "short_term_borrowings": get("Borrowings — current") + get("Short-term borrowings"),
        "long_term_borrowings": get("Borrowings — non-current") + get("Long-term borrowings"),
        "total_borrowings": get("Borrowings — current")
        + get("Borrowings — non-current")
        + get("Short-term borrowings")
        + get("Long-term borrowings"),
        "has_borrowings": (
            get("Borrowings — current")
            + get("Borrowings — non-current")
            + get("Short-term borrowings")
            + get("Long-term borrowings")
        )
        > 0,
        "has_leases": get("Right-of-use assets") > 0
        or (
            get("Lease liabilities — current")
            + get("Lease liabilities — non-current")
            + get("Lease liabilities")
        )
        > 0,
        "lease_liability_current": get("Lease liabilities — current") + get("Current portion of lease liabilities"),
        "lease_liability_non_current": get("Lease liabilities — non-current") + get("Lease liabilities"),
        "revenue": get("Revenue from contracts with customers"),
        "other_income": get("Other income"),
        "depreciation_charge": get("Depreciation — PPE")
        + get("Depreciation — right-of-use assets")
        + get("Amortisation of intangibles")
        + get("Depreciation and amortisation"),
        "interest_expense": get("Finance costs — interest on loans")
        + get("Finance costs — interest on leases")
        + get("Foreign exchange loss")
        + get("Finance costs"),
        "profit_before_tax": get("PROFIT BEFORE TAX"),
        "income_tax_expense": get("Income tax expense — current")
        + get("Income tax expense — deferred")
        + get("Income tax expense"),
        "deferred_tax_liability": get("Deferred tax liabilities") - get("Deferred tax assets"),
        "deferred_tax_charge": 0.0,
        "has_current_assets": ca > 0,
        "has_non_current_assets": nca > 0,
        "has_current_liabilities": cl > 0,
        "has_non_current_liabilities": ncl > 0,
        "has_comparative": False,
        "tax_rate": 25,
        "ecl_provision": ecl_provision,
        "rou_depreciation": get("Depreciation — right-of-use assets")
        or (get("Depreciation — PPE") + get("Depreciation — right-of-use assets") + get("Amortisation of intangibles"))
        * 0.4,
        "lease_interest": get("Finance costs — interest on leases")
        or (
            get("Finance costs — interest on loans")
            + get("Finance costs — interest on leases")
            + get("Foreign exchange loss")
        )
        * 0.3,
        "has_investments": get("Other financial assets") > 0
        or get("Investments in associates") > 0
        or get("Contract assets") > 0
        or get("Other current assets") > 0
        or trade_rec > 0,
        "revenue_types": ["goods/services"],
        "related_parties": [],
        "director_remuneration": 0.0,
        "legal_proceedings": [],
        "capital_commitments": 0.0,
        "subsequent_events": [],
        "approval_date": str(tb.period_end) if tb.period_end else "[DATE]",
        "avg_interest_rate": 5.5,
    }

    if prior_trial_balance_id and prior_trial_balance_id != trial_balance_id:
        try:
            prior_d = build_tb_data_from_db(
                prior_trial_balance_id,
                db,
                prior_trial_balance_id=None,
                manual_prior=None,
            )
            for k, v in prior_d.items():
                if k in ("trial_balance_id", "statements", "generated_at"):
                    continue
                nk = k if str(k).startswith("prior_") else f"prior_{k}"
                out[nk] = v
            out["prior_period_end"] = prior_d.get("period_end")
            out["has_comparative"] = True
        except Exception:
            pass

    if manual_prior:
        for k, v in manual_prior.items():
            key = k if str(k).startswith("prior_") else f"prior_{k}"
            if isinstance(v, (int, float)):
                out[key] = float(v)
            else:
                out[key] = v
        out["has_comparative"] = True

    # Phase 5 — supporting schedules. Only a *net* movement is computable
    # from trial-balance-level data (opening vs closing balance); a trial
    # balance has no transaction-level detail, so a gross split into
    # additions/disposals, or into specific causes of a borrowings or
    # deferred-tax movement, is not derivable here without inventing
    # figures. Each schedule row says so explicitly rather than presenting
    # a fabricated breakdown as if it were verified.
    out["supporting_schedules"] = build_net_movement_schedules(out) if out.get("has_comparative") else []
    out["ppe_net_movement"] = next(
        (r["net_movement"] for r in out["supporting_schedules"] if r["category"] == "Property, plant and equipment"),
        0.0,
    )
    # ppe_additions/ppe_disposals/dep_on_disposals are deliberately left at
    # 0.0 above rather than inferred from the net movement: a net increase
    # in PPE cost does not tell us the actual additions figure (disposals
    # could still have occurred alongside larger additions), so assigning
    # any part of the net movement to "additions" would itself be an
    # invented figure, not a verified one. generate_n2_fixed_assets instead
    # reads out["ppe_net_movement"] to present the one number this data
    # grain actually supports, with an explicit caveat, instead of a
    # fabricated gross rollforward.

    try:
        from app.services.ifrs_module_bridge import enrich_tb_data_from_ifrs_modules

        out = enrich_tb_data_from_ifrs_modules(out, db, trial_balance_id)
    except Exception:
        logger.exception("IFRS module note enrichment failed for tb=%s", trial_balance_id)

    return out
