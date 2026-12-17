"""Working Capital Intelligence — live AP + AR + Bank cash position.

Data sources (all PostgreSQL, no mock data):
  - AP payables:  uae_purchase_invoices (outstanding > 0, status posted/approved)
  - AR receivables: uae_sales_invoices (outstanding > 0, status sent/partial/overdue/posted)
  - Bank cash:    uae_bank_statements (most recent closing_balance per bank account)
                  + uae_journal_lines on bank accounts (GL cash balance)

Net Working Capital = Current Assets (AR + Cash) - Current Liabilities (AP)
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.uae_accounting_full import (
    UAEBankAccount,
    UAEBankStatement,
    UAEJournalEntry,
    UAEJournalLine,
    UAESalesInvoice,
)
from app.models.uae_ap import UAEPurchaseInvoice

logger = logging.getLogger(__name__)

_TWO = Decimal("0.01")


def _m(v: Any) -> float:
    try:
        return float(Decimal(str(v or 0)).quantize(_TWO, rounding=ROUND_HALF_UP))
    except Exception:
        return 0.0


# ── AP payables ───────────────────────────────────────────────────────────────

def _ap_outstanding(db: Session, *, tenant_id: str, company_id: str | None) -> dict[str, Any]:
    q = (
        db.query(UAEPurchaseInvoice)
        .filter(
            UAEPurchaseInvoice.tenant_id == tenant_id,
            UAEPurchaseInvoice.outstanding > 0,
            UAEPurchaseInvoice.status.in_(["posted", "approved", "partial"]),
        )
    )
    if company_id:
        q = q.filter(UAEPurchaseInvoice.company_id == company_id)
    rows = q.all()
    total = round(sum(_m(r.outstanding) for r in rows), 2)
    today = date.today()
    overdue = round(sum(_m(r.outstanding) for r in rows if r.due_date and r.due_date < today), 2)
    due_30 = round(sum(_m(r.outstanding) for r in rows
                       if r.due_date and today <= r.due_date <= today + timedelta(days=30)), 2)
    return {
        "total": total,
        "overdue": overdue,
        "due_within_30_days": due_30,
        "invoice_count": len(rows),
    }


# ── AR receivables ────────────────────────────────────────────────────────────

def _ar_outstanding(db: Session, *, tenant_id: str, company_id: str | None) -> dict[str, Any]:
    q = (
        db.query(UAESalesInvoice)
        .filter(
            UAESalesInvoice.tenant_id == tenant_id,
            UAESalesInvoice.outstanding > 0,
            UAESalesInvoice.status.in_(["sent", "partial", "overdue", "posted"]),
        )
    )
    if company_id:
        q = q.filter(UAESalesInvoice.company_id == company_id)
    rows = q.all()
    total = round(sum(_m(r.outstanding) for r in rows), 2)
    today = date.today()
    overdue = round(sum(_m(r.outstanding) for r in rows if r.due_date and r.due_date < today), 2)
    collectible_30 = round(sum(_m(r.outstanding) for r in rows
                               if r.due_date and today <= r.due_date <= today + timedelta(days=30)), 2)
    return {
        "total": total,
        "overdue": overdue,
        "collectible_within_30_days": collectible_30,
        "invoice_count": len(rows),
    }


# ── Bank cash balance (GL-based for precision) ────────────────────────────────

def _bank_cash_gl(db: Session, *, tenant_id: str, company_id: str | None) -> dict[str, Any]:
    """GL cash: sum of all posted JE lines on bank accounts (codes starting with 10).

    Bank accounts are debit-normal assets:
      cash = sum(debit lines) - sum(credit lines) on bank account codes.
    """
    q = (
        db.query(UAEJournalLine)
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.status == "posted",
            UAEJournalLine.account_code.like("10%"),
        )
    )
    if company_id:
        q = q.filter(UAEJournalEntry.company_id == company_id)
    rows = q.all()
    debit = sum(_m(r.debit) for r in rows)
    credit = sum(_m(r.credit) for r in rows)
    return {"gl_cash_balance": round(debit - credit, 2), "line_count": len(rows)}


def _bank_statement_cash(db: Session, *, tenant_id: str, company_id: str | None) -> dict[str, Any]:
    """Most-recent statement closing_balance per bank account."""
    ba_q = db.query(UAEBankAccount).filter(UAEBankAccount.tenant_id == tenant_id)
    if company_id:
        ba_q = ba_q.filter(UAEBankAccount.company_id == company_id)
    bank_accounts = ba_q.all()

    total = 0.0
    accounts = []
    for ba in bank_accounts:
        latest = (
            db.query(UAEBankStatement)
            .filter(
                UAEBankStatement.bank_account_id == ba.id,
                UAEBankStatement.status == "reconciled",
            )
            .order_by(UAEBankStatement.statement_date.desc())
            .first()
        )
        if latest:
            bal = _m(latest.closing_balance)
            total += bal
            accounts.append({
                "bank_account_id": ba.id,
                "account_name": ba.account_name,
                "account_number": ba.account_number,
                "balance": bal,
                "as_of": latest.statement_date.isoformat() if latest.statement_date else None,
            })
    return {"total": round(total, 2), "accounts": accounts}


# ── 13-week cash forecast (simple projection) ─────────────────────────────────

def _thirteen_week_forecast(
    *,
    opening_cash: float,
    ar_collectible_30: float,
    ap_due_30: float,
    weekly_ar_run_rate: float = 0.0,
    weekly_ap_run_rate: float = 0.0,
) -> list[dict[str, Any]]:
    """Simple 13-week rolling forward from current cash + AR/AP profile.

    Each week:
      inflow  = weekly_ar_run_rate (average weekly collections based on 30-day AR / 4.3)
      outflow = weekly_ap_run_rate (average weekly payments based on 30-day AP / 4.3)

    Week 1 adds the full AR collectible within 30 days and subtracts AP due within 30 days
    as a lump-sum adjustment (conservative front-loading).
    """
    today = date.today()
    cash = opening_cash
    rows = []
    for w in range(1, 14):
        week_start = today + timedelta(weeks=w - 1)
        inflow = round(weekly_ar_run_rate, 2)
        outflow = round(weekly_ap_run_rate, 2)
        # First week — add immediate AR/AP profile
        if w == 1:
            inflow = round(inflow + ar_collectible_30, 2)
            outflow = round(outflow + ap_due_30, 2)
        cash = round(cash + inflow - outflow, 2)
        rows.append({
            "week": w,
            "week_start": week_start.isoformat(),
            "inflow": inflow,
            "outflow": outflow,
            "closing_cash": cash,
            "source": "ACTUAL_AR_AP" if w == 1 else "RUN_RATE",
        })
    return rows


# ── Main working capital summary ──────────────────────────────────────────────

def build_working_capital(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
) -> dict[str, Any]:
    """Live working capital position from PostgreSQL GL data.

    Returns:
      current_assets  — AR receivables + GL cash
      current_liabilities — AP payables
      net_working_capital — current_assets - current_liabilities
      cash_position   — GL-based + statement-based cash
      ap              — AP detail
      ar              — AR detail
      forecast_13w    — 13-week cash forecast
      data_quality    — flags on data freshness and coverage
    """
    ap = _ap_outstanding(db, tenant_id=tenant_id, company_id=company_id)
    ar = _ar_outstanding(db, tenant_id=tenant_id, company_id=company_id)
    gl_cash = _bank_cash_gl(db, tenant_id=tenant_id, company_id=company_id)
    stmt_cash = _bank_statement_cash(db, tenant_id=tenant_id, company_id=company_id)

    cash_balance = gl_cash["gl_cash_balance"]
    current_assets = round(ar["total"] + cash_balance, 2)
    current_liabilities = ap["total"]
    nwc = round(current_assets - current_liabilities, 2)

    # Run-rate: scale 30-day inflows/outflows to weekly
    weekly_ar = round(ar["collectible_within_30_days"] / 4.3, 2)
    weekly_ap = round(ap["due_within_30_days"] / 4.3, 2)

    forecast = _thirteen_week_forecast(
        opening_cash=cash_balance,
        ar_collectible_30=ar["collectible_within_30_days"],
        ap_due_30=ap["due_within_30_days"],
        weekly_ar_run_rate=weekly_ar,
        weekly_ap_run_rate=weekly_ap,
    )

    # Cash runway: how many weeks until cash goes negative
    runway_weeks = None
    for row in forecast:
        if row["closing_cash"] < 0:
            runway_weeks = row["week"] - 1
            break
    if runway_weeks is None and forecast:
        runway_weeks = 13  # cash positive through full 13 weeks

    data_quality = {
        "gl_cash_lines": gl_cash["line_count"],
        "bank_statements_found": len(stmt_cash["accounts"]),
        "ap_invoices": ap["invoice_count"],
        "ar_invoices": ar["invoice_count"],
        "has_live_data": gl_cash["line_count"] > 0 or ap["invoice_count"] > 0 or ar["invoice_count"] > 0,
    }

    return {
        "as_of": date.today().isoformat(),
        "tenant_id": tenant_id,
        "company_id": company_id,
        "current_assets": current_assets,
        "current_liabilities": current_liabilities,
        "net_working_capital": nwc,
        "nwc_ratio": round(current_assets / current_liabilities, 2) if current_liabilities else None,
        "cash_position": {
            "gl_balance": cash_balance,
            "statement_balance": stmt_cash["total"],
            "bank_accounts": stmt_cash["accounts"],
        },
        "ap": ap,
        "ar": ar,
        "forecast_13w": forecast,
        "cash_runway_weeks": runway_weeks,
        "alerts": _build_alerts(nwc=nwc, ap=ap, ar=ar, cash=cash_balance, runway=runway_weeks),
        "data_quality": data_quality,
    }


def _build_alerts(
    *,
    nwc: float,
    ap: dict[str, Any],
    ar: dict[str, Any],
    cash: float,
    runway: int | None,
) -> list[dict[str, Any]]:
    alerts = []
    if cash < 0:
        alerts.append({"code": "NEGATIVE_CASH", "severity": "critical",
                        "message": f"GL cash balance is negative (AED {cash:,.2f})"})
    if runway is not None and runway < 4:
        alerts.append({"code": "LOW_RUNWAY", "severity": "high",
                        "message": f"Cash runway less than {runway} weeks at current AP run-rate"})
    if nwc < 0:
        alerts.append({"code": "NEGATIVE_NWC", "severity": "high",
                        "message": f"Negative net working capital (AED {nwc:,.2f}) — current liabilities exceed current assets"})
    if ar["overdue"] > 0 and ar["total"] > 0 and ar["overdue"] / ar["total"] > 0.4:
        alerts.append({"code": "HIGH_OVERDUE_AR", "severity": "medium",
                        "message": f"{ar['overdue'] / ar['total'] * 100:.0f}% of AR is overdue — collections risk"})
    if ap["overdue"] > 0:
        alerts.append({"code": "OVERDUE_AP", "severity": "medium",
                        "message": f"AED {ap['overdue']:,.2f} AP is overdue — supplier relationship risk"})
    return alerts
