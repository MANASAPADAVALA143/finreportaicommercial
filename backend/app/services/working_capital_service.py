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


# ── 13-week cash forecast (transaction-driven) ────────────────────────────────

def _thirteen_week_forecast_tx(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    opening_cash: float,
) -> list[dict[str, Any]]:
    """Transaction-driven 13-week rolling forecast.

    AR inflows: open sales invoices bucketed by due_date into the week they fall in.
    AP outflows: open purchase invoices bucketed by due_date into the week they fall in.
    Invoices with no due_date or due_date > 13 weeks are placed in week 13 (conservative).
    Overdue invoices (due_date < today) are placed in week 1 (immediate collection/payment).

    This avoids the run-rate double-counting of the previous approach.
    """
    today = date.today()
    week_cutoffs = [today + timedelta(weeks=w) for w in range(14)]  # 0 = today … 13

    # Build week index: given a due_date, return 1-13 bucket
    def _week_bucket(d: date | None) -> int:
        if d is None or d >= week_cutoffs[13]:
            return 13
        if d < today:
            return 1  # overdue — collect/pay now
        for w in range(1, 14):
            if d < week_cutoffs[w]:
                return w
        return 13

    # AR: open sales invoices
    ar_q = (
        db.query(UAESalesInvoice)
        .filter(
            UAESalesInvoice.tenant_id == tenant_id,
            UAESalesInvoice.outstanding > 0,
            UAESalesInvoice.status.in_(["sent", "partial", "overdue", "posted"]),
        )
    )
    if company_id:
        ar_q = ar_q.filter(UAESalesInvoice.company_id == company_id)
    ar_rows = ar_q.all()

    # AP: open purchase invoices
    ap_q = (
        db.query(UAEPurchaseInvoice)
        .filter(
            UAEPurchaseInvoice.tenant_id == tenant_id,
            UAEPurchaseInvoice.outstanding > 0,
            UAEPurchaseInvoice.status.in_(["posted", "approved", "partial"]),
        )
    )
    if company_id:
        ap_q = ap_q.filter(UAEPurchaseInvoice.company_id == company_id)
    ap_rows = ap_q.all()

    ar_by_week: dict[int, float] = {w: 0.0 for w in range(1, 14)}
    ap_by_week: dict[int, float] = {w: 0.0 for w in range(1, 14)}

    for inv in ar_rows:
        ar_by_week[_week_bucket(inv.due_date)] += _m(inv.outstanding)
    for inv in ap_rows:
        ap_by_week[_week_bucket(inv.due_date)] += _m(inv.outstanding)

    cash = opening_cash
    rows = []
    for w in range(1, 14):
        week_start = (today + timedelta(weeks=w - 1)).isoformat()
        inflow  = round(ar_by_week[w], 2)
        outflow = round(ap_by_week[w], 2)
        cash = round(cash + inflow - outflow, 2)
        rows.append({
            "week": w,
            "week_start": week_start,
            "inflow": inflow,
            "outflow": outflow,
            "closing_cash": cash,
            "source": "ACTUAL_INVOICES",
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

    forecast = _thirteen_week_forecast_tx(
        db,
        tenant_id=tenant_id,
        company_id=company_id,
        opening_cash=cash_balance,
    )

    runway_weeks = _runway_weeks(forecast) if forecast else 0

    scenarios = _scenario_forecast(forecast, opening_cash=cash_balance)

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
        "forecast_scenarios": {
            "base": scenarios["base"],
            "optimistic": {
                "weeks": scenarios["optimistic"],
                "runway_weeks": _runway_weeks(scenarios["optimistic"]),
                "assumption": "AR collections +20%, AP payments −15% vs invoice schedule",
            },
            "conservative": {
                "weeks": scenarios["conservative"],
                "runway_weeks": _runway_weeks(scenarios["conservative"]),
                "assumption": "AR collections −25%, AP payments +15% vs invoice schedule",
            },
        },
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


# ── 3-scenario forecast ───────────────────────────────────────────────────────

def _scenario_forecast(
    base_forecast: list[dict[str, Any]],
    *,
    opening_cash: float,
    # Optimistic: collect 20% more AR, pay 15% less AP each week
    # Conservative: collect 25% less AR, 15% more AP (early payments)
    ar_optimistic_factor: float = 1.20,
    ar_conservative_factor: float = 0.75,
    ap_optimistic_factor: float = 0.85,
    ap_conservative_factor: float = 1.15,
) -> dict[str, list[dict[str, Any]]]:
    """Generate optimistic and conservative variants from the base transaction-driven forecast.

    Items labelled source=ACTUAL_INVOICES are real; scenario adjustments are labelled ASSUMPTION.
    The base scenario comes directly from _thirteen_week_forecast_tx (source=ACTUAL_INVOICES).
    """
    def _apply(factor_ar: float, factor_ap: float, label: str) -> list[dict[str, Any]]:
        cash = opening_cash
        rows = []
        for row in base_forecast:
            inflow = round(row["inflow"] * factor_ar, 2)
            outflow = round(row["outflow"] * factor_ap, 2)
            cash = round(cash + inflow - outflow, 2)
            rows.append({
                "week": row["week"],
                "week_start": row["week_start"],
                "inflow": inflow,
                "outflow": outflow,
                "closing_cash": cash,
                "source": "ACTUAL_INVOICES" if (factor_ar == 1.0 and factor_ap == 1.0) else "ASSUMPTION",
                "scenario": label,
                "adjustment_note": (
                    None if (factor_ar == 1.0 and factor_ap == 1.0)
                    else f"AR ×{factor_ar}, AP ×{factor_ap} vs base invoice schedule"
                ),
            })
        return rows

    return {
        "base": _apply(1.0, 1.0, "base"),
        "optimistic": _apply(ar_optimistic_factor, ap_optimistic_factor, "optimistic"),
        "conservative": _apply(ar_conservative_factor, ap_conservative_factor, "conservative"),
    }


def _runway_weeks(forecast: list[dict[str, Any]]) -> int:
    for row in forecast:
        if row["closing_cash"] < 0:
            return row["week"] - 1
    return 13
