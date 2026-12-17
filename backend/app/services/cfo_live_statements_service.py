"""CFO Live Financial Statements — P&L, Balance Sheet, Cash Flow from live PostgreSQL GL.

Reads posted journal entries directly from uae_journal_entries/uae_journal_lines.
No file upload required. Balance sheet accounts are cumulative (all periods);
P&L accounts are period-scoped (current YYYY-MM only).

Output structure mirrors the IFRS presentation used by the existing statement_generator
so the same frontend components can consume it.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.fpa_master import FPALineItem
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine

_TWO = Decimal("0.01")
_ZERO = Decimal("0.00")


def _d(v: Any) -> Decimal:
    try:
        return Decimal(str(v or 0)).quantize(_TWO, rounding=ROUND_HALF_UP)
    except Exception:
        return _ZERO


def _f(v: Any) -> float:
    return float(_d(v))


# ── CoA lookup ────────────────────────────────────────────────────────────────

def _load_accounts(db: Session, tenant_id: str, company_id: str | None) -> dict[str, dict]:
    q = db.query(UAEAccount).filter(
        UAEAccount.tenant_id == tenant_id,
        UAEAccount.is_active == True,
    )
    if company_id:
        q = q.filter(UAEAccount.company_id == company_id)
    return {
        a.code: {
            "type": (a.account_type or "").lower(),
            "name": a.name or a.code,
            "code": a.code,
        }
        for a in q.all()
    }


# ── GL scan (cumulative BS, period P&L) ──────────────────────────────────────

def _scan_gl(
    db: Session,
    tenant_id: str,
    period: str,
    company_id: str | None,
    accounts: dict[str, dict],
) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    """Returns (bs_net, pl_net) keyed by account_code.

    bs_net — net debit balance (dr - cr) across ALL periods for BS accounts.
    pl_net — net for P&L accounts in `period` only.
    """
    BS_TYPES = {"asset", "liability", "equity"}
    PL_TYPES = {"income", "revenue", "expense"}

    # Balance sheet: all posted JEs, no period filter
    bs_q = (
        db.query(UAEJournalLine, UAEJournalEntry)
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(UAEJournalEntry.tenant_id == tenant_id, UAEJournalEntry.status == "posted")
    )
    if company_id:
        bs_q = bs_q.filter(UAEJournalEntry.company_id == company_id)

    # P&L: only current period
    pl_q = (
        db.query(UAEJournalLine, UAEJournalEntry)
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.status == "posted",
            UAEJournalEntry.period == period,
        )
    )
    if company_id:
        pl_q = pl_q.filter(UAEJournalEntry.company_id == company_id)

    bs_net: dict[str, Decimal] = {}
    pl_net: dict[str, Decimal] = {}

    for line, _je in bs_q.all():
        code = line.account_code or ""
        at = accounts.get(code, {}).get("type", "")
        if at in BS_TYPES:
            net = _d(line.debit) - _d(line.credit)
            bs_net[code] = bs_net.get(code, _ZERO) + net

    for line, _je in pl_q.all():
        code = line.account_code or ""
        at = accounts.get(code, {}).get("type", "")
        if at in PL_TYPES:
            net = _d(line.debit) - _d(line.credit)
            pl_net[code] = pl_net.get(code, _ZERO) + net

    return bs_net, pl_net


# ── P&L (Income Statement) ────────────────────────────────────────────────────

def _build_pnl(pl_net: dict[str, Decimal], accounts: dict[str, dict]) -> dict[str, Any]:
    revenue = _ZERO
    cogs = _ZERO
    opex = _ZERO
    other_income = _ZERO
    finance_costs = _ZERO
    tax_expense = _ZERO
    lines = []

    for code, net in pl_net.items():
        at = accounts.get(code, {}).get("type", "")
        name = accounts.get(code, {}).get("name", code)
        if at in ("income", "revenue"):
            # Revenues are credit-normal: net = dr - cr → revenue amount = -net
            amt = -net
            revenue += amt
            lines.append({"code": code, "name": name, "category": "revenue", "amount": float(amt)})
        elif at == "expense":
            # Expenses are debit-normal: net = dr - cr → expense amount = net
            amt = net
            code_int = int(code) if code.isdigit() else 0
            if 5000 <= code_int <= 5999:
                cogs += amt
                cat = "cogs"
            elif 6000 <= code_int <= 6999:
                opex += amt
                cat = "opex"
            elif "finance" in name.lower() or "interest" in name.lower():
                finance_costs += amt
                cat = "finance_costs"
            elif "tax" in name.lower():
                tax_expense += amt
                cat = "tax"
            else:
                opex += amt
                cat = "opex"
            lines.append({"code": code, "name": name, "category": cat, "amount": float(amt)})

    gross_profit = revenue - cogs
    ebitda = gross_profit - opex
    ebit = ebitda
    pbt = ebit - finance_costs
    pat = pbt - tax_expense

    return {
        "revenue": float(revenue),
        "cogs": float(cogs),
        "gross_profit": float(gross_profit),
        "gross_margin_pct": float(gross_profit / revenue * 100) if revenue else None,
        "opex": float(opex),
        "ebitda": float(ebitda),
        "ebit": float(ebit),
        "finance_costs": float(finance_costs),
        "pbt": float(pbt),
        "tax_expense": float(tax_expense),
        "pat": float(pat),
        "net_margin_pct": float(pat / revenue * 100) if revenue else None,
        "lines": lines,
    }


# ── Balance Sheet ─────────────────────────────────────────────────────────────

def _build_bs(bs_net: dict[str, Decimal], accounts: dict[str, dict]) -> dict[str, Any]:
    # Bucket by account code ranges (UAE CoA seed)
    # 10xx = current assets (cash/bank)
    # 1100 = trade receivables
    # 1200+ = other current assets
    # 15xx = non-current assets
    # 20xx = current liabilities
    # 30xx = AP / trade payables
    # 40xx = long-term debt
    # 50xx+ = equity
    current_assets: dict[str, float] = {}
    noncurrent_assets: dict[str, float] = {}
    current_liab: dict[str, float] = {}
    noncurrent_liab: dict[str, float] = {}
    equity: dict[str, float] = {}

    for code, net in bs_net.items():
        at = accounts.get(code, {}).get("type", "")
        name = accounts.get(code, {}).get("name", code)
        ci = int(code) if code.isdigit() else 0

        if at == "asset":
            # Debit-normal: net = dr - cr (positive = asset balance)
            if ci < 1500:
                current_assets[f"{code} {name}"] = float(net)
            else:
                noncurrent_assets[f"{code} {name}"] = float(net)
        elif at == "liability":
            # Credit-normal: net = dr - cr (negative = liability balance; flip sign for presentation)
            if ci < 4000:
                current_liab[f"{code} {name}"] = float(-net)
            else:
                noncurrent_liab[f"{code} {name}"] = float(-net)
        elif at == "equity":
            equity[f"{code} {name}"] = float(-net)

    total_ca = sum(v for v in current_assets.values())
    total_nca = sum(v for v in noncurrent_assets.values())
    total_assets = total_ca + total_nca
    total_cl = sum(v for v in current_liab.values())
    total_ncl = sum(v for v in noncurrent_liab.values())
    total_liab = total_cl + total_ncl
    total_eq = sum(v for v in equity.values())
    total_liab_eq = total_liab + total_eq

    # Retained earnings plug to balance (net profit from P&L adds to equity)
    balance_diff = round(total_assets - total_liab_eq, 2)

    return {
        "current_assets": current_assets,
        "total_current_assets": round(total_ca, 2),
        "noncurrent_assets": noncurrent_assets,
        "total_noncurrent_assets": round(total_nca, 2),
        "total_assets": round(total_assets, 2),
        "current_liabilities": current_liab,
        "total_current_liabilities": round(total_cl, 2),
        "noncurrent_liabilities": noncurrent_liab,
        "total_noncurrent_liabilities": round(total_ncl, 2),
        "total_liabilities": round(total_liab, 2),
        "equity": equity,
        "total_equity": round(total_eq, 2),
        "total_liabilities_and_equity": round(total_liab_eq, 2),
        "balance_check": {
            "balanced": abs(balance_diff) < 1.0,
            "difference": balance_diff,
        },
    }


# ── Cash Flow (IAS 7 indirect method simplified) ─────────────────────────────

def _build_cash_flow(
    pnl: dict[str, Any],
    bs_net: dict[str, Decimal],
    pl_net: dict[str, Decimal],
    accounts: dict[str, dict],
    opening_cash: float,
) -> dict[str, Any]:
    """IAS 7 indirect — start from net profit, adjust for non-cash + WC movements.

    Simplified approach: estimate WC movements from subledger balances.
    AR, AP, inventory movements are approximated from GL account movements.
    """
    pat = pnl["pat"]

    # Depreciation add-back (non-cash): sum of expense lines with 'depreciation' in name
    depreciation = sum(
        abs(v)
        for code, v in pl_net.items()
        if "deprec" in accounts.get(code, {}).get("name", "").lower()
    )

    # Working capital movements from BS (net change in AR/AP/inventory)
    # We use the cumulative BS balances as proxies since we don't have prior period
    ar_balance = sum(
        float(net) for code, net in bs_net.items()
        if code == "1100" or accounts.get(code, {}).get("name", "").lower().find("receivable") >= 0
    )
    ap_balance = sum(
        float(-net) for code, net in bs_net.items()
        if accounts.get(code, {}).get("type", "") == "liability"
        and (code in ("3001", "2100") or "payable" in accounts.get(code, {}).get("name", "").lower())
    )

    # Cash flows — operating
    operating = round(pat + depreciation - ar_balance + ap_balance, 2)

    # Cash flows — investing (CapEx proxy: non-current asset debit movements)
    capex = sum(
        float(net) for code, net in bs_net.items()
        if accounts.get(code, {}).get("type", "") == "asset"
        and (int(code) >= 1500 if code.isdigit() else False)
    )
    investing = round(-capex, 2)

    # Cash flows — financing (debt repayments proxy)
    lt_debt = sum(
        float(-net) for code, net in bs_net.items()
        if accounts.get(code, {}).get("type", "") == "liability"
        and (int(code) >= 4000 if code.isdigit() else False)
    )
    financing = round(lt_debt, 2)

    net_change = round(operating + investing + financing, 2)
    closing_cash = round(opening_cash + net_change, 2)

    return {
        "opening_cash": round(opening_cash, 2),
        "operating": {
            "net_profit": round(pat, 2),
            "add_depreciation": round(float(depreciation), 2),
            "movement_ar": round(-ar_balance, 2),
            "movement_ap": round(ap_balance, 2),
            "net_operating": operating,
        },
        "investing": {
            "capex": round(-capex, 2),
            "net_investing": investing,
        },
        "financing": {
            "net_debt_movement": round(lt_debt, 2),
            "net_financing": financing,
        },
        "net_change_in_cash": net_change,
        "closing_cash": closing_cash,
        "note": "IAS 7 indirect — simplified from GL balances. Use full statement_generator for IFRS-mapped statements.",
    }


# ── Entry point ───────────────────────────────────────────────────────────────

def build_live_financial_statements(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    period: str | None = None,
) -> dict[str, Any]:
    """Generate P&L, Balance Sheet and Cash Flow from live PostgreSQL GL.

    Returns a fully-structured financial statements package. Balance sheet
    accounts are cumulative (all posted JEs); P&L is period-scoped.

    Parameters
    ----------
    period : YYYY-MM string. Defaults to current month.
    """
    period = period or date.today().strftime("%Y-%m")
    accounts = _load_accounts(db, tenant_id, company_id)
    bs_net, pl_net = _scan_gl(db, tenant_id, period, company_id, accounts)

    pnl = _build_pnl(pl_net, accounts)
    bs = _build_bs(bs_net, accounts)
    # Opening cash = sum of all cash/bank asset accounts from BS
    opening_cash = sum(
        v for k, v in bs["current_assets"].items()
        if "cash" in k.lower() or "bank" in k.lower() or k.startswith("100")
    )
    cf = _build_cash_flow(pnl, bs_net, pl_net, accounts, opening_cash=opening_cash)

    has_data = bool(bs_net) or bool(pl_net)

    return {
        "as_of": date.today().isoformat(),
        "period": period,
        "tenant_id": tenant_id,
        "company_id": company_id,
        "currency": "AED",
        "source": "LIVE_GL",
        "scope": {
            "balance_sheet": "ALL_PERIODS_CUMULATIVE",
            "pnl": f"PERIOD_{period}",
        },
        "has_data": has_data,
        "income_statement": pnl,
        "balance_sheet": bs,
        "cash_flow": cf,
        "data_quality": {
            "account_count": len(accounts),
            "bs_account_lines": len(bs_net),
            "pl_account_lines": len(pl_net),
            "has_live_data": has_data,
        },
    }


# ── Budget vs Actual ──────────────────────────────────────────────────────────

def build_budget_vs_actual(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    period: str | None = None,
) -> dict[str, Any]:
    """Compare uploaded FP&A budget data against live GL actuals.

    Budget data comes from fpa_master_data (uploaded via the FP&A module).
    Actuals come from the live GL via build_live_financial_statements.
    Period format: YYYY-MM.

    Returns per-line variance: actual, budget, variance, variance_pct, status.
    """
    period = period or date.today().strftime("%Y-%m")
    year, month_str = period.split("-")
    month_idx = int(month_str) - 1  # 0-based Jan=0

    # Live GL actuals
    live = build_live_financial_statements(db, tenant_id=tenant_id, company_id=company_id, period=period)
    pnl = live["income_statement"]

    # Actual totals from GL (P&L only — BvA is a P&L-level comparison)
    gl_actuals = {
        "revenue": pnl["revenue"],
        "cogs": pnl["cogs"],
        "gross_profit": pnl["gross_profit"],
        "opex": pnl["opex"],
        "ebitda": pnl["ebitda"],
        "net_profit": pnl["pat"],
    }

    # FP&A budget rows for this company / section=PL
    q = db.query(FPALineItem).filter(FPALineItem.section == "PL")
    if company_id:
        q = q.filter(FPALineItem.company_id == company_id)
    fpa_rows = q.order_by(FPALineItem.row_order).all()

    budget_lines: list[dict[str, Any]] = []
    for row in fpa_rows:
        budgets = row.budgets_list()
        budget_month = budgets[month_idx] if month_idx < len(budgets) else 0.0
        actuals = row.actuals_list()
        actual_month = actuals[month_idx] if month_idx < len(actuals) else 0.0
        variance = round(actual_month - budget_month, 2)
        variance_pct = round((variance / budget_month * 100) if budget_month else 0.0, 1)
        budget_lines.append({
            "label": row.label,
            "section": row.section,
            "actual": round(actual_month, 2),
            "budget": round(budget_month, 2),
            "variance": variance,
            "variance_pct": variance_pct,
            "status": "over" if variance > 0 else ("under" if variance < 0 else "on_budget"),
            "ytd_actual": round(sum(actuals[:month_idx + 1]), 2),
            "ytd_budget": round(sum(budgets[:month_idx + 1]), 2),
        })

    has_budget = len(budget_lines) > 0

    return {
        "period": period,
        "as_of": date.today().isoformat(),
        "tenant_id": tenant_id,
        "company_id": company_id,
        "has_budget": has_budget,
        "has_live_data": live["has_data"],
        "gl_actuals_summary": gl_actuals,
        "budget_lines": budget_lines,
        "source": {
            "actuals": "LIVE_GL",
            "budget": "FPA_UPLOAD" if has_budget else "NONE",
        },
        "note": (
            "Budget data uploaded via FP&A module. "
            "Actuals from live GL (posted journal entries). "
            "Variance = Actual − Budget."
            if has_budget
            else "No FP&A budget data found for this company/period. Upload budget via FP&A module."
        ),
    }
