"""CFO Live Financial Statements — Trial Balance, P&L, Balance Sheet, Cash Flow from the live GL.

Source of truth: POSTED journal lines only (uae_journal_entries.status = 'posted').
Classification comes from the chart of accounts (account_type / sub_type), never from guessed
code ranges.

Conventions
  * period = 'YYYY-MM'. P&L is that month; balance sheet and trial balance are cumulative
    through the END of that month (later periods never leak in).
  * No closing entries are assumed. Cumulative P&L is presented in equity as
    "Retained earnings (prior periods, unclosed)" + "Profit for the period", so
    Assets = Liabilities + Equity holds exactly.
  * Cash flow is the indirect method from period movements; closing cash is checked against the
    GL cash accounts (reconciles_to_gl_cash).
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.models.fpa_master import FpaMasterRow
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine

_TWO = Decimal("0.01")
_ZERO = Decimal("0.00")
_PL_TYPES = {"income", "revenue", "expense"}
_BS_TYPES = {"asset", "liability", "equity"}


def _d(v: Any) -> Decimal:
    try:
        return Decimal(str(v or 0)).quantize(_TWO, rounding=ROUND_HALF_UP)
    except Exception:
        return _ZERO


def _f(v: Any) -> float:
    return float(_d(v))


# ── CoA lookup ────────────────────────────────────────────────────────────────

def _load_accounts(db: Session, tenant_id: str, company_id: str | None) -> dict[str, dict]:
    q = db.query(UAEAccount).filter(UAEAccount.tenant_id == tenant_id, UAEAccount.is_active == True)  # noqa: E712
    if company_id:
        # A NULL company_id predates company-scoped CoA seeding (the default
        # chart seeded at workspace creation, before any company profile
        # existed) — it is this tenant's shared CoA, not "no company's", so
        # it stays visible once a company filter is applied; an account
        # already tagged to a specific company keeps that exact scope.
        q = q.filter(or_(UAEAccount.company_id == company_id, UAEAccount.company_id.is_(None)))
    out: dict[str, dict] = {}
    for a in q.all():
        out.setdefault(a.code, {
            "type": (a.account_type or "").lower(),
            "sub": (a.sub_type or "").lower(),
            "name": a.name or a.code,
            "code": a.code,
        })
    return out


def _is_cash(code: str, acct: dict) -> bool:
    n = acct.get("name", "").lower()
    return acct.get("type") == "asset" and ("cash" in n or "bank" in n)


# ── GL aggregation ────────────────────────────────────────────────────────────

def _aggregate(db: Session, tenant_id: str, company_id: str | None, period: str) -> dict[str, dict[str, Decimal]]:
    """Per account: debit/credit sums cumulative-to-period-end, within the period, and before it."""
    in_period = UAEJournalEntry.period == period
    before = UAEJournalEntry.period < period

    def _sum(col, cond):
        return func.coalesce(func.sum(case((cond, col), else_=0)), 0)

    q = (
        db.query(
            UAEJournalLine.account_code,
            func.coalesce(func.sum(UAEJournalLine.debit), 0),
            func.coalesce(func.sum(UAEJournalLine.credit), 0),
            _sum(UAEJournalLine.debit, in_period), _sum(UAEJournalLine.credit, in_period),
            _sum(UAEJournalLine.debit, before), _sum(UAEJournalLine.credit, before),
        )
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.status == "posted",
            UAEJournalEntry.period <= period,
        )
        .group_by(UAEJournalLine.account_code)
    )
    if company_id:
        q = q.filter(UAEJournalEntry.company_id == company_id)
    rows: dict[str, dict[str, Decimal]] = {}
    for code, cdr, ccr, pdr, pcr, bdr, bcr in q.all():
        rows[code or ""] = {
            "cum_dr": _d(cdr), "cum_cr": _d(ccr),
            "per_dr": _d(pdr), "per_cr": _d(pcr),
            "pri_dr": _d(bdr), "pri_cr": _d(bcr),
        }
    return rows


def _net(r: dict[str, Decimal], kind: str) -> Decimal:
    """Debit-minus-credit for 'cum' (to period end), 'per' (in period) or 'pri' (before period)."""
    return r[f"{kind}_dr"] - r[f"{kind}_cr"]


# ── Trial balance ─────────────────────────────────────────────────────────────

def _build_trial_balance(agg: dict, accounts: dict) -> dict[str, Any]:
    lines = []
    tot_dr = tot_cr = _ZERO
    for code in sorted(agg):
        r = agg[code]
        a = accounts.get(code, {})
        closing = _net(r, "cum")
        opening = _net(r, "pri")
        dr = closing if closing > 0 else _ZERO
        cr = -closing if closing < 0 else _ZERO
        tot_dr += dr
        tot_cr += cr
        lines.append({
            "code": code, "name": a.get("name", code), "type": a.get("type") or "unmapped",
            "mapped": code in accounts,
            "opening": _f(opening), "period_debit": _f(r["per_dr"]), "period_credit": _f(r["per_cr"]),
            "closing_debit": _f(dr), "closing_credit": _f(cr),
        })
    return {
        "basis": "Cumulative to period end (no closing entries assumed)",
        "lines": lines,
        "total_debit": _f(tot_dr), "total_credit": _f(tot_cr),
        "balanced": abs(tot_dr - tot_cr) < Decimal("0.01"),
    }


# ── P&L ───────────────────────────────────────────────────────────────────────

def _build_pnl(agg: dict, accounts: dict) -> dict[str, Any]:
    revenue = cogs = opex = depreciation = other_income = finance = tax = _ZERO
    lines = []
    for code, r in agg.items():
        a = accounts.get(code)
        if not a or a["type"] not in _PL_TYPES:
            continue
        net = _net(r, "per")
        if net == 0 and r["per_dr"] == 0 and r["per_cr"] == 0:
            continue
        if a["type"] in ("income", "revenue"):
            amt = -net
            if "other" in a["sub"]:
                other_income += amt; cat = "other_income"
            else:
                revenue += amt; cat = "revenue"
        else:
            amt = net
            if a["sub"] == "cogs":
                cogs += amt; cat = "cogs"
            elif a["sub"] == "depreciation":
                depreciation += amt; cat = "depreciation"
            elif a["sub"] == "finance":
                finance += amt; cat = "finance_costs"
            elif a["sub"] == "tax":
                tax += amt; cat = "tax"
            else:
                opex += amt; cat = "opex"
        lines.append({"code": code, "name": a["name"], "category": cat, "amount": _f(amt)})

    gross_profit = revenue - cogs
    ebitda = gross_profit - opex
    ebit = ebitda - depreciation
    pbt = ebit + other_income - finance
    pat = pbt - tax
    return {
        "revenue": _f(revenue), "cogs": _f(cogs), "gross_profit": _f(gross_profit),
        "gross_margin_pct": float(gross_profit / revenue * 100) if revenue else None,
        "opex": _f(opex), "ebitda": _f(ebitda), "depreciation": _f(depreciation), "ebit": _f(ebit),
        "other_income": _f(other_income), "finance_costs": _f(finance), "pbt": _f(pbt),
        "tax_expense": _f(tax), "pat": _f(pat),
        "net_margin_pct": float(pat / revenue * 100) if revenue else None,
        "lines": sorted(lines, key=lambda x: x["code"]),
    }


# ── Balance sheet ─────────────────────────────────────────────────────────────

def _build_bs(agg: dict, accounts: dict, pnl: dict) -> dict[str, Any]:
    ca: dict[str, float] = {}
    nca: dict[str, float] = {}
    cl: dict[str, float] = {}
    ncl: dict[str, float] = {}
    eq: dict[str, float] = {}
    pl_cum = _ZERO       # cumulative P&L (credit-positive profit) through period end
    unmapped = _ZERO

    for code, r in agg.items():
        a = accounts.get(code)
        net = _net(r, "cum")
        if a is None:
            unmapped += net
            continue
        label = f"{code} {a['name']}"
        if a["type"] == "asset":
            if net != 0:
                (ca if a["sub"] == "current asset" else nca)[label] = _f(net)
        elif a["type"] == "liability":
            if net != 0:
                (cl if a["sub"] == "current liability" else ncl)[label] = _f(-net)
        elif a["type"] == "equity":
            if net != 0:
                eq[label] = _f(-net)
        elif a["type"] in _PL_TYPES:
            pl_cum += -net

    profit_period = _d(pnl["pat"])
    retained_prior = pl_cum - profit_period
    if retained_prior != 0:
        eq["Retained earnings (prior periods, unclosed)"] = _f(retained_prior)
    if profit_period != 0:
        eq["Profit for the period"] = _f(profit_period)

    tca, tnca = sum(ca.values()), sum(nca.values())
    tcl, tncl = sum(cl.values()), sum(ncl.values())
    teq = sum(eq.values())
    total_assets = round(tca + tnca, 2)
    total_le = round(tcl + tncl + teq, 2)
    diff = round(total_assets - total_le, 2)
    return {
        "current_assets": ca, "total_current_assets": round(tca, 2),
        "noncurrent_assets": nca, "total_noncurrent_assets": round(tnca, 2),
        "total_assets": total_assets,
        "current_liabilities": cl, "total_current_liabilities": round(tcl, 2),
        "noncurrent_liabilities": ncl, "total_noncurrent_liabilities": round(tncl, 2),
        "total_liabilities": round(tcl + tncl, 2),
        "equity": eq, "total_equity": round(teq, 2),
        "total_liabilities_and_equity": total_le,
        "unmapped_balance": _f(unmapped),
        "balance_check": {"balanced": abs(diff) < 0.01 and unmapped == 0, "difference": diff},
    }


# ── Cash flow (indirect, from period movements) ───────────────────────────────

def _build_cash_flow(agg: dict, accounts: dict, pnl: dict) -> dict[str, Any]:
    opening = closing = _ZERO
    d_noncash_ca = d_cl = d_nca = d_ncl = d_eq = _ZERO
    for code, r in agg.items():
        a = accounts.get(code)
        if a is None:
            continue
        mv = _net(r, "per")   # debit-positive movement in the period
        if _is_cash(code, a):
            opening += _net(r, "pri")
            closing += _net(r, "cum")
        elif a["type"] == "asset":
            if a["sub"] == "current asset":
                d_noncash_ca += mv
            else:
                d_nca += mv
        elif a["type"] == "liability":
            if a["sub"] == "current liability":
                d_cl += -mv
            else:
                d_ncl += -mv
        elif a["type"] == "equity":
            d_eq += -mv

    pat = _d(pnl["pat"])
    dep = _d(pnl["depreciation"])
    operating = pat + dep - d_noncash_ca + d_cl
    investing = -(d_nca + dep)          # net movement in non-current assets = capex - depreciation
    financing = d_ncl + d_eq
    net_change = operating + investing + financing
    computed_closing = opening + net_change
    return {
        "opening_cash": _f(opening),
        "operating": {
            "net_profit": _f(pat), "add_depreciation": _f(dep),
            "movement_ar": _f(-d_noncash_ca),
            "movement_ap": _f(d_cl),
            "net_operating": _f(operating),
        },
        "investing": {"capex": _f(-(d_nca + dep)), "net_investing": _f(investing)},
        "financing": {"net_debt_movement": _f(d_ncl), "equity_movement": _f(d_eq), "net_financing": _f(financing)},
        "net_change_in_cash": _f(net_change),
        "closing_cash": _f(computed_closing),
        "gl_closing_cash": _f(closing),
        "reconciles_to_gl_cash": abs(computed_closing - closing) < Decimal("0.01"),
        "note": (
            "IAS 7 indirect. 'movement_ar' = change in all non-cash current assets; 'movement_ap' = change in "
            "all current liabilities; both from GL period movements."
        ),
    }


# ── Entity-level summary ──────────────────────────────────────────────────────

def _entity_summaries(db: Session, tenant_id: str, period: str) -> list[dict[str, Any]]:
    ids = [r[0] for r in db.query(UAEJournalEntry.company_id)
           .filter(UAEJournalEntry.tenant_id == tenant_id, UAEJournalEntry.status == "posted",
                   UAEJournalEntry.period <= period)
           .distinct().all() if r[0]]
    out = []
    for cid in sorted(ids):
        acc = _load_accounts(db, tenant_id, cid)
        agg = _aggregate(db, tenant_id, cid, period)
        pnl = _build_pnl(agg, acc)
        bs = _build_bs(agg, acc, pnl)
        out.append({"company_id": cid, "revenue": pnl["revenue"], "pat": pnl["pat"],
                    "total_assets": bs["total_assets"], "total_liabilities": bs["total_liabilities"],
                    "total_equity": bs["total_equity"], "balanced": bs["balance_check"]["balanced"]})
    return out


# ── Entry point ───────────────────────────────────────────────────────────────

def build_live_financial_statements(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    period: str | None = None,
) -> dict[str, Any]:
    """Trial balance, P&L, balance sheet and cash flow from posted GL. period = YYYY-MM (default: now)."""
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    period = period or date.today().strftime("%Y-%m")
    company_id = resolve_company_id_for_reporting(db, tenant_id, company_id)
    accounts = _load_accounts(db, tenant_id, company_id)
    agg = _aggregate(db, tenant_id, company_id, period)

    pnl = _build_pnl(agg, accounts)
    bs = _build_bs(agg, accounts, pnl)
    cf = _build_cash_flow(agg, accounts, pnl)
    tb = _build_trial_balance(agg, accounts)
    has_data = bool(agg)

    return {
        "as_of": date.today().isoformat(),
        "period": period,
        "tenant_id": tenant_id,
        "company_id": company_id,
        "currency": "AED",
        "source": "LIVE_GL",
        "scope": {"balance_sheet": f"CUMULATIVE_THROUGH_{period}", "pnl": f"PERIOD_{period}"},
        "has_data": has_data,
        "trial_balance": tb,
        "income_statement": pnl,
        "balance_sheet": bs,
        "cash_flow": cf,
        "by_entity": [] if company_id else _entity_summaries(db, tenant_id, period),
        "data_quality": {
            "account_count": len(accounts),
            "gl_accounts_with_activity": len(agg),
            "unmapped_gl_accounts": sorted(c for c in agg if c not in accounts),
            "bs_account_lines": sum(1 for c in agg if accounts.get(c, {}).get("type") in _BS_TYPES),
            "pl_account_lines": len(pnl["lines"]),
            "has_live_data": has_data,
        },
    }


# ── Headline figures for dashboards ───────────────────────────────────────────

def build_cfo_kpis(db: Session, *, tenant_id: str, company_id: str | None, period: str | None = None) -> dict[str, Any]:
    """Dashboard figures taken from the statements themselves, so the two cannot disagree."""
    live = build_live_financial_statements(db, tenant_id=tenant_id, company_id=company_id, period=period)
    pnl, bs = live["income_statement"], live["balance_sheet"]
    revenue = round(pnl["revenue"] + pnl["other_income"], 2)
    margin = pnl["gross_margin_pct"]
    return {
        "period": live["period"],
        "has_data": live["has_data"],
        "scope": live["scope"],
        "company_id": live["company_id"],
        "revenue": revenue,
        "expenses": round(revenue - pnl["pat"], 2),
        "net_profit": pnl["pat"],
        "gross_margin_pct": None if margin is None else round(margin, 1),
        "total_assets": bs["total_assets"],
        "total_liabilities": bs["total_liabilities"],
        "total_equity": bs["total_equity"],
        "unmapped_balance": bs["unmapped_balance"],
        "balance_check": bs["balance_check"],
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
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    period = period or date.today().strftime("%Y-%m")
    company_id = resolve_company_id_for_reporting(db, tenant_id, company_id)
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

    # Budget: rows of the most recent FP&A upload for this company (section PL).
    q = db.query(FpaMasterRow).filter(FpaMasterRow.section == "PL")
    if company_id:
        q = q.filter(FpaMasterRow.company_id == company_id)
    # Budget rows carry no workspace, so without a company there is nothing safe to show.
    latest = q.order_by(FpaMasterRow.uploaded_at.desc(), FpaMasterRow.id.desc()).first() if company_id else None
    fpa_rows = q.filter(FpaMasterRow.upload_id == latest.upload_id).order_by(FpaMasterRow.id).all() if latest else []

    # Actuals: live GL per account code. Month = this period; YTD = Jan..period.
    def _gl_amounts(per: str) -> dict[str, float]:
        out: dict[str, float] = {}
        for code, r in _aggregate(db, tenant_id, company_id, per).items():
            t = accounts.get(code, {}).get("type", "")
            if t in _PL_TYPES:
                net = _net(r, "per")
                out[code] = float(-net if t in ("income", "revenue") else net)
        return out

    accounts = _load_accounts(db, tenant_id, company_id)
    month_gl = _gl_amounts(period)
    ytd_gl: dict[str, float] = {}
    for m in range(1, month_idx + 2):
        for code, amt in _gl_amounts(f"{year}-{m:02d}").items():
            ytd_gl[code] = ytd_gl.get(code, 0.0) + amt

    budget_lines: list[dict[str, Any]] = []
    for row in fpa_rows:
        budgets = row.budgets_list()
        budget_month = budgets[month_idx] if month_idx < len(budgets) else None
        ytd_budget = round(sum(budgets[:month_idx + 1]), 2) if budgets else None
        code = (row.account_code or "").strip()
        matched = bool(code) and code in accounts
        actual_month = round(month_gl.get(code, 0.0), 2) if matched else None
        ytd_actual = round(ytd_gl.get(code, 0.0), 2) if matched else None
        is_income = (row.account_type or "").lower() in ("income", "revenue")
        variance = variance_pct = None
        favourable = None
        if actual_month is not None and budget_month is not None:
            variance = round(actual_month - budget_month, 2)
            variance_pct = round(variance / budget_month * 100, 1) if budget_month else None
            favourable = None if variance == 0 else (variance > 0 if is_income else variance < 0)
        budget_lines.append({
            "label": row.account_name,
            "account_code": code or None,
            "account_type": row.account_type,
            "section": row.section,
            "gl_matched": matched,
            "budget_set": budget_month is not None,
            "actual": actual_month,
            "budget": None if budget_month is None else round(budget_month, 2),
            "variance": variance,
            "variance_pct": variance_pct,
            "favourable": favourable,
            "ytd_actual": ytd_actual,
            "ytd_budget": ytd_budget,
        })

    has_budget = len(budget_lines) > 0

    # Accounts with actuals but no budget line, so they are not silently left out.
    budgeted = {line["account_code"] for line in budget_lines}
    unbudgeted = [
        {"account_code": code, "label": accounts[code]["name"],
         "actual": round(month_gl.get(code, 0.0), 2), "ytd_actual": round(ytd_gl[code], 2)}
        for code in sorted(ytd_gl) if has_budget and code not in budgeted and round(ytd_gl[code], 2) != 0
    ]

    return {
        "period": period,
        "as_of": date.today().isoformat(),
        "tenant_id": tenant_id,
        "company_id": company_id,
        "has_budget": has_budget,
        "has_live_data": live["has_data"],
        "gl_actuals_summary": gl_actuals,
        "budget_lines": budget_lines,
        "unbudgeted_actuals": unbudgeted,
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
            if company_id else "Select a company to see its budget."
        ),
    }
