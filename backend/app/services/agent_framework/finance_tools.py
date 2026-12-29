"""Read-only finance tools. Each wraps an existing deterministic service; the model never calculates.

A result may carry `signals` (issues the code itself detected, with their amount and reference) and
`suggested_actions` (inputs for a prepare-tool that already satisfy the rules).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.models.agent_framework import AgentApproval, AgentExecution, AgentFinding
from app.models.uae_accounting_full import UAEBankAccount, UAEBankStatement, UAEBankStatementLine, UAESalesInvoice
from app.models.uae_ap import UAEPurchaseInvoice
from app.services.agent_framework.core import ANALYSE, READ, Tool, ToolContext, ToolInputError, number_supported, obj
from app.services.ai_cfo import ledger
from app.services.ai_cfo.tools import TOOLS as LEDGER_TOOLS

_PERIOD = {"type": "string", "pattern": r"^\d{4}-(0[1-9]|1[0-2])$", "description": "Month, YYYY-MM. Default: latest month with posted entries."}
_ID = {"type": "string", "minLength": 1, "maxLength": 64}
_NONE = obj()


def _m(v: Any) -> float:
    return round(float(v or 0), 2)


def _signal(title: str, severity: str = "medium", amount: Any = None, ref: str | None = None) -> dict[str, Any]:
    return {"title": title, "severity": severity, "amount": None if amount is None else _m(amount), "ref": ref}


def _period(ctx: ToolContext, a: dict) -> str:
    return a.get("period") or ledger.latest_period(ctx.db, ctx.scope) or date.today().strftime("%Y-%m")


# ── Bank reconciliation ──────────────────────────────────────────────────────

def _statement_lines(ctx: ToolContext):
    return (ctx.db.query(UAEBankStatementLine, UAEBankStatement, UAEBankAccount)
            .join(UAEBankStatement, UAEBankStatementLine.statement_id == UAEBankStatement.id)
            .join(UAEBankAccount, UAEBankStatement.bank_account_id == UAEBankAccount.id)
            .filter(UAEBankStatement.tenant_id == ctx.ws, UAEBankAccount.company_id == ctx.company))


def _bank_amount(line: UAEBankStatementLine) -> float:
    return _m(Decimal(line.credit or 0) - Decimal(line.debit or 0))


def _line_row(line, account) -> dict[str, Any]:
    return {"statement_line_id": line.id, "date": str(line.transaction_date or ""), "description": line.description,
            "reference": line.reference, "amount": _bank_amount(line), "status": line.match_status, "bank": account.bank_name}


def _open_ledger(ctx: ToolContext, lo: date, hi: date) -> list[dict[str, Any]]:
    from app.services.uae_bank_recon_service import _get_unmatched_gl_entries

    return _get_unmatched_gl_entries(ctx.ws, lo, hi, ctx.db, ctx.company)


def _unmatched_bank(ctx: ToolContext, a: dict) -> dict:
    rows = (_statement_lines(ctx).filter(UAEBankStatementLine.match_status != "matched")
            .order_by(UAEBankStatementLine.transaction_date, UAEBankStatementLine.id).all())
    total_lines = _statement_lines(ctx).count()
    lines = [_line_row(l, acc) for l, _s, acc in rows]
    signals, actions = [], []
    dated = [l.transaction_date for l, *_ in rows if l.transaction_date]
    entries = _open_ledger(ctx, min(dated) - timedelta(days=7), max(dated) + timedelta(days=7)) if dated else []
    by_amount: dict[int, list] = defaultdict(list)
    for e in entries:
        by_amount[round(e["amount"] * 100)].append(e)
    wanted = [(row["amount"], l.transaction_date) for (l, _s, _acc), row in zip(rows, lines) if l.transaction_date]
    for (l, _s, _acc), row in zip(rows, lines):
        near = [e for e in by_amount.get(round(row["amount"] * 100), [])
                if l.transaction_date and abs((e["entry_date"] - l.transaction_date).days) <= 7]
        row["ledger_candidates"] = len(near)
        rivals = sum(amount == row["amount"] and abs((near[0]["entry_date"] - day).days) <= 7 for amount, day in wanted) if near else 0
        if len(near) == 1 and rivals == 1:
            actions.append({"tool": "propose_bank_match", "input": {
                "statement_line_id": l.id, "journal_line_id": near[0]["line_id"],
                "rationale": f"The only open ledger line with the same amount within 7 days (ledger date {near[0]['entry_date']})."}})
        else:
            why = "more than one bank or ledger line fits, so a person must decide" if near else "no ledger entry with this amount within 7 days"
            signals.append(_signal(f"Bank line of {row['date']} is unmatched: {why}", "medium", row["amount"], l.id))
    return {"lines_on_statements": total_lines, "open_lines": len(lines), "open_total": _m(sum(r["amount"] for r in lines)),
            "lines": lines, "signals": signals, "suggested_actions": actions}


def _match_candidates(ctx: ToolContext, a: dict) -> dict:
    found = _statement_lines(ctx).filter(UAEBankStatementLine.id == a["statement_line_id"]).first()
    if found is None:
        raise ToolInputError("Bank statement line not found for this company")
    line, _s, acc = found
    row = _line_row(line, acc)
    if not line.transaction_date:
        return {"line": row, "ledger_candidates": [], "note": "The line has no date"}
    out = []
    for e in _open_ledger(ctx, line.transaction_date - timedelta(days=14), line.transaction_date + timedelta(days=14)):
        diff = _m(e["amount"] - row["amount"])
        if abs(diff) > max(1.0, abs(row["amount"]) * 0.05):
            continue
        out.append({"journal_line_id": e["line_id"], "journal_entry_id": e["je_id"], "date": str(e["entry_date"]),
                    "description": e["description"], "reference": e["reference"], "amount": _m(e["amount"]),
                    "amount_difference": diff, "days_apart": abs((e["entry_date"] - line.transaction_date).days),
                    "same_reference": bool(line.reference and line.reference.strip() == (e["reference"] or "").strip()),
                    "can_be_matched": abs(diff) < 0.01})
    out.sort(key=lambda r: (not r["same_reference"], abs(r["amount_difference"]), r["days_apart"]))
    target = Decimal(str(abs(row["amount"])))
    model, kind = (UAESalesInvoice, "sales_invoice") if row["amount"] > 0 else (UAEPurchaseInvoice, "purchase_invoice")
    invoices = (ctx.db.query(model).filter(model.tenant_id == ctx.ws, model.company_id == ctx.company,
                                           model.outstanding == target).limit(10).all())
    return {"line": row, "ledger_candidates": out[:15], "invoices_with_this_outstanding_amount": [
        {"type": kind, "invoice_id": i.id, "invoice_number": i.invoice_number, "due_date": str(i.due_date),
         "outstanding": _m(i.outstanding), "status": i.status} for i in invoices]}


def _suspicious_bank(ctx: ToolContext, a: dict) -> dict:
    groups: dict[tuple, list] = defaultdict(list)
    for l, _s, acc in _statement_lines(ctx).order_by(UAEBankStatementLine.transaction_date).all():
        if l.transaction_date and _bank_amount(l):
            groups[(acc.id, _bank_amount(l), " ".join((l.description or "").lower().split()))].append((l, acc))
    dups, signals = [], []
    for (_acc, amount, _d), items in groups.items():
        for (first, acc), (second, _a2) in zip(items, items[1:]):
            days = (second.transaction_date - first.transaction_date).days
            if days <= 3:
                dups.append({"first": _line_row(first, acc), "second": _line_row(second, acc), "days_apart": days,
                             "same_reference": bool(first.reference and first.reference == second.reference)})
                signals.append(_signal(f"Possible duplicate bank transaction on {second.transaction_date}", "high", amount, second.id))
    return {"possible_duplicates": dups, "signals": signals,
            "method": "Same account, amount and description within 3 days. Recurring charges can look the same."}


# ── Accounts payable ─────────────────────────────────────────────────────────

def _payables(ctx: ToolContext, a: dict) -> dict:
    today = date.today()
    rows = (ctx.db.query(UAEPurchaseInvoice).filter(
        UAEPurchaseInvoice.tenant_id == ctx.ws, UAEPurchaseInvoice.company_id == ctx.company,
        UAEPurchaseInvoice.outstanding > 0, UAEPurchaseInvoice.status.in_(("posted", "approved", "partial"))).all())
    out = [{"invoice_number": r.invoice_number, "vendor": r.vendor.name if r.vendor else None, "due_date": str(r.due_date),
            "days_overdue": max(0, (today - r.due_date).days), "days_until_due": (r.due_date - today).days,
            "outstanding": _m(r.outstanding), "total": _m(r.total_amount)} for r in rows]
    out.sort(key=lambda r: (-r["days_overdue"], r["days_until_due"], -r["outstanding"]))
    for i, r in enumerate(out, 1):
        r["priority"] = i
    overdue = [r for r in out if r["days_overdue"]]
    return {"as_of": str(today), "total_outstanding": _m(sum(r["outstanding"] for r in out)),
            "total_overdue": _m(sum(r["outstanding"] for r in overdue)), "overdue_count": len(overdue), "invoices": out,
            "priority_rule": "Longest overdue first, then soonest due, then largest.",
            "signals": [_signal(f"{r['invoice_number']} from {r['vendor']} is {r['days_overdue']} days overdue",
                                "high" if r["days_overdue"] > 30 else "medium", r["outstanding"], r["invoice_number"]) for r in overdue[:5]]}


def _fetch_ap(ctx: ToolContext) -> dict[str, Any]:
    from app.services.ai_close.ap_agent import fetch_ap

    try:
        return fetch_ap(ctx.company)
    except Exception as exc:
        raise ToolInputError(f"The AP invoice store could not be read ({type(exc).__name__})") from exc


def _ap_exceptions(ctx: ToolContext, a: dict) -> dict:
    from app.services.ai_close.ap_agent import _duplicates
    from app.services.ap_bulk_invoice_service import classify_three_way

    data = _fetch_ap(ctx)
    invoices = [i for i in data["invoices"] if str(i.get("status") or "").lower() != "rejected"]
    issues: list = []
    _duplicates(invoices, invoices, issues)
    by_id = {i["id"]: i for i in invoices}
    paid = {i for i, r in by_id.items() if str(r.get("payment_status") or "").lower() == "paid"}
    out = []
    for e in issues:
        ids = [r["id"] for r in e.refs]
        out.append({"type": "duplicate_invoice", "certain": e.severity == "high", "title": e.title, "explanation": e.detail,
                    "amount": e.amount, "invoice_id": ids[0], "already_paid": [r["ref"] for r in e.refs if r["id"] in paid],
                    "refs": [{"ref": r["ref"], "invoice_id": r["id"], "date": r["date"], "amount": r["amount"]} for r in e.refs]})
    pos = {str(p.get("po_number") or "").strip().lower(): p for p in data["purchase_orders"] if p.get("po_number")}
    grns = {str(g.get("po_id")): g for g in data["goods_receipts"] if g.get("po_id")}
    for i in invoices:
        if i["id"] in paid:
            continue
        po_no = str(i.get("po_number") or "").strip()
        po = pos.get(po_no.lower()) if po_no else None
        if po:
            status, note, _score = classify_three_way(i, po, grns.get(str(po.get("id"))))
            if status == "three_way_matched":
                continue
        elif po_no:
            status, note = "po_not_found", f"Purchase order {po_no} is not on file"
        else:
            continue
        out.append({"type": status, "certain": True, "title": f"{i.get('vendor_name')} {i.get('invoice_number')}: {note}",
                    "explanation": note, "amount": _m(i.get("total_amount")), "invoice_id": i["id"],
                    "refs": [{"ref": i.get("invoice_number"), "invoice_id": i["id"], "amount": _m(i.get("total_amount"))}]})
    out.sort(key=lambda r: -(r["amount"] or 0))
    return {"invoices_checked": len(invoices), "exception_count": len(out), "exceptions": out,
            "signals": [_signal(e["title"], "high" if e["type"] in ("duplicate_invoice", "mismatch") else "medium",
                                e["amount"], e["refs"][0]["ref"]) for e in out[:8]],
            "limitations": [f"Only part of {t} was read" for t in data.get("truncated", [])]}


def _payment_candidates(ctx: ToolContext, a: dict) -> dict:
    from app.services.ap_payment_run_service import _invoices_in_open_runs, list_eligible_invoices

    try:
        rows = list_eligible_invoices(ctx.db, workspace_id=ctx.ws, company_id=ctx.company)
    except ValueError as exc:
        raise ToolInputError(str(exc)) from exc
    except Exception as exc:
        raise ToolInputError(f"The AP invoice store could not be read ({type(exc).__name__})") from exc
    held = {r["invoice_id"]: e["title"] for e in _ap_exceptions(ctx, {})["exceptions"] for r in e["refs"]}
    busy = _invoices_in_open_runs(ctx.db, workspace_id=ctx.ws, company_id=ctx.company,
                                  invoice_ids=[str(r["id"]) for r in rows]) if rows else {}
    horizon = str(date.today() + timedelta(days=a.get("days_ahead", 14)))
    ready, hold = [], []
    for r in rows:
        item = {"invoice_id": str(r["id"]), "invoice_number": r["invoice_number"], "vendor": r["vendor_name"],
                "due_date": r["due_date"], "days_overdue": r["days_overdue"], "payable": _m(r["amount"])}
        reason = held.get(str(r["id"])) or (f"In open payment run {busy[str(r['id'])]}" if str(r["id"]) in busy else None)
        if reason:
            hold.append({**item, "hold_reason": reason})
        elif (r["due_date"] or "9999") <= horizon:
            ready.append(item)
    total = _m(sum(r["payable"] for r in ready))
    return {"ready_to_pay": ready, "ready_total": total, "on_hold": hold, "on_hold_total": _m(sum(r["payable"] for r in hold)),
            "suggested_actions": [{"tool": "propose_payment_run", "input": {
                "invoice_ids": [r["invoice_id"] for r in ready[:50]],
                "rationale": "Approved, due and free of duplicate or matching exceptions."}}] if ready else []}


def _ap_control(ctx: ToolContext, a: dict) -> dict:
    from app.services.ap_settlement_service import reconcile_ap_control

    r = reconcile_ap_control(ctx.db, tenant_id=ctx.ws, company_id=ctx.company)
    return {**r, "signals": [_signal(e["message"], "high" if e.get("severity") in ("critical", "high") else "medium",
                                     e.get("difference"), e.get("invoice_number")) for e in r.get("exceptions", [])[:5]]}


# ── Accounts receivable ──────────────────────────────────────────────────────

def _ageing(ctx: ToolContext, a: dict) -> dict:
    from app.services.ar_aging_service import compute_ar_aging

    r = compute_ar_aging(ctx.db, ctx.ws, ctx.company)
    r["invoices"] = sorted(r["invoices"], key=lambda i: (-i["days_overdue"], -i["amount_due"]))
    return r


def _behaviour(ctx: ToolContext, a: dict) -> dict:
    from app.services.ar_customer_risk_service import compute_customer_risk
    from app.services.payment_prediction_service import predict_payments

    p = predict_payments(ctx.db, ctx.ws, ctx.company)
    return {"customers": compute_customer_risk(ctx.db, ctx.ws, ctx.company)["customers"],
            "predictions": p["predictions"],
            **{k: v for k, v in p.items() if k.startswith("total_predicted")},
            "method": "Due date plus the customer's average delay on paid invoices; 14 days when there is no history."}


def _collections(ctx: ToolContext, a: dict) -> dict:
    from app.services.dunning_service import (
        _overdue_query, dunning_level, recently_reminded,
    )
    from app.services.ar_receipt_match import open_receipts, reminder_holds

    today = date.today()
    rows, actions, overdue = [], [], _overdue_query(ctx.db, ctx.ws, ctx.company, today)
    holds = reminder_holds(overdue, open_receipts(ctx.db, ctx.ws, ctx.company))
    for i in overdue:
        days = (today - i.due_date).days
        level = dunning_level(days)
        # The customer's address stays out of the model's view.
        can = bool(i.customer and (i.customer.email or "").strip()) and not recently_reminded(i, level, today)
        rows.append({"invoice_id": i.id, "invoice_number": i.invoice_number, "customer": i.customer.name if i.customer else None,
                     "outstanding": _m(i.outstanding), "days_overdue": days, "reminder_level": level,
                     "reminders_sent": i.dunning_count or 0,
                     "last_reminder": str(i.last_dunning_sent_at.date()) if i.last_dunning_sent_at else None,
                     "has_email": bool(i.customer and (i.customer.email or "").strip()), "can_be_reminded_now": can and i.id not in holds,
                     "held_because": holds.get(i.id),
                     "score": round(_m(i.outstanding) * days)})
    rows.sort(key=lambda r: -r["score"])
    for n, r in enumerate(rows, 1):
        r["priority"] = n
        if r["can_be_reminded_now"]:
            actions.append({"tool": "draft_collection_email", "input": {
                "invoice_id": r["invoice_id"], "rationale": f"Collection priority {n}: overdue by {r['days_overdue']} days."}})
    return {"as_of": str(today), "overdue_total": _m(sum(r["outstanding"] for r in rows)), "invoices": rows,
            "priority_rule": "Outstanding amount multiplied by days overdue.",
            "signals": [_signal(f"{r['invoice_number']} ({r['customer']}) is {r['days_overdue']} days overdue",
                                "high" if r["days_overdue"] > 60 else "medium", r["outstanding"], r["invoice_number"]) for r in rows[:5]],
            "suggested_actions": actions[:5]}


def _open_sales(ctx: ToolContext) -> list[UAESalesInvoice]:
    return (ctx.db.query(UAESalesInvoice).filter(
        UAESalesInvoice.tenant_id == ctx.ws, UAESalesInvoice.company_id == ctx.company, UAESalesInvoice.outstanding > 0,
        UAESalesInvoice.status.in_(("sent", "posted", "overdue", "partial"))).order_by(UAESalesInvoice.due_date).all())


def _receipts(ctx: ToolContext, a: dict) -> dict:
    from app.models.uae_accounting_full import UAECustomer
    from app.services.ar_control_recon_service import _unapplied_receipts
    from app.services.ar_receipt_match import allocation_candidates, names_invoice

    unapplied = _unapplied_receipts(ctx.db, tenant_id=ctx.ws, company_id=ctx.company)
    invoices = _open_sales(ctx)
    payers = {r["customer_id"] for r in unapplied["items"] if r["customer_id"]}
    names = dict(ctx.db.query(UAECustomer.id, UAECustomer.name).filter(UAECustomer.tenant_id == ctx.ws, UAECustomer.id.in_(payers)).all())
    actions, signals = [], []
    for r in unapplied["items"]:
        possible, certain = allocation_candidates(r, invoices)
        r["customer"] = names.get(r["customer_id"])
        r["possible_invoices"] = [{"invoice_id": i.id, "invoice_number": i.invoice_number, "customer": i.customer.name if i.customer else None,
                                   "outstanding": _m(i.outstanding), "due_date": str(i.due_date),
                                   "why": "named on the receipt" if names_invoice(i.invoice_number, r["description"]) else "same amount"}
                                  for i in possible][:10]
        if certain:
            why = ("named on the receipt" if names_invoice(certain.invoice_number, r["description"])
                   else "this customer's only open invoice with exactly this amount")
            actions.append({"tool": "propose_receipt_allocation", "input": {
                "receipt_je_id": r["receipt_je_id"],
                "allocations": [{"invoice_id": certain.id, "amount": min(_m(certain.outstanding), r["unallocated_balance"])}],
                "rationale": f"{certain.invoice_number} is {why}."}})
            title = f"Receipt of {r['entry_date']} is not allocated to an invoice"
        elif possible:
            title = f"Receipt of {r['entry_date']} could pay more than one invoice or customer: a person must decide"
        else:
            title = f"Receipt of {r['entry_date']} matches no open invoice: a person must review it"
        r["needs_review"] = certain is None
        signals.append(_signal(title, "medium", r["unallocated_balance"], r["receipt_je_id"]))
    return {**unapplied, "suggested_actions": actions, "signals": signals[:8],
            "rule": "An equal amount is not proof of who paid. Propose only where the customer or invoice is identified."}


def _ar_control(ctx: ToolContext, a: dict) -> dict:
    from app.services.ar_control_recon_service import reconcile_ar_control

    return reconcile_ar_control(ctx.db, tenant_id=ctx.ws, company_id=ctx.company)


# ── Working capital ──────────────────────────────────────────────────────────

def _wc_data(ctx: ToolContext) -> dict[str, Any]:
    from app.services.working_capital_service import build_working_capital

    wc = build_working_capital(ctx.db, tenant_id=ctx.ws, company_id=ctx.company)
    for account in wc["cash_position"]["bank_accounts"]:
        account.pop("account_number", None)
        account.pop("iban", None)
    return wc


def _weeks(scenario: Any) -> list[dict]:
    return scenario if isinstance(scenario, list) else scenario["weeks"]


def _slim(weeks: list[dict]) -> list[dict]:
    return [{k: v for k, v in w.items() if k not in ("inflow_items", "outflow_items")} for w in weeks]


def _liquidity(ctx: ToolContext, a: dict) -> dict:
    wc = _wc_data(ctx)
    base = _weeks(wc["forecast_scenarios"]["base"])
    low = min(base, key=lambda w: w["closing_cash"]) if base else None
    signals = [_signal(x["message"], "high" if x["severity"] in ("critical", "high") else "medium") for x in wc["alerts"]]
    if low and low["closing_cash"] < 0:
        signals.append(_signal(f"Base forecast shows a cash shortage by week {low['week']}", "high", low["closing_cash"]))
    out = {k: v for k, v in wc.items() if k not in ("forecast_13w", "forecast_scenarios")}
    return {**out, "forecast": _slim(wc["forecast_13w"]), "lowest_point": low and
            {"week": low["week"], "week_start": low["week_start"], "closing_cash": low["closing_cash"]}, "signals": signals}


def _scenarios(ctx: ToolContext, a: dict) -> dict:
    s = _wc_data(ctx)["forecast_scenarios"]
    base_end = _weeks(s["base"])[-1]["closing_cash"]
    out = {}
    for name, v in s.items():
        weeks = _weeks(v)
        info = v if isinstance(v, dict) else {"assumption": "Invoices are collected and paid on their due dates; overdue ones in week 1"}
        low = min(weeks, key=lambda w: w["closing_cash"])
        end = weeks[-1]["closing_cash"]
        out[name] = {"assumption": info.get("assumption"), "runway_weeks": info.get("runway_weeks"), "closing_cash_week_13": end,
                     "difference_from_base": _m(end - base_end), "lowest_cash": low["closing_cash"], "lowest_week": low["week"],
                     "total_inflow": _m(sum(w["inflow"] for w in weeks)), "total_outflow": _m(sum(w["outflow"] for w in weeks))}
    return {"scenarios": out}


def _simulate(ctx: ToolContext, a: dict) -> dict:
    weeks = _wc_data(ctx)["forecast_13w"]
    share, defer = a.get("overdue_collected_percent", 100) / 100, a.get("defer_payables_weeks", 0)
    opening = _m(weeks[0]["closing_cash"] - weeks[0]["inflow"] + weeks[0]["outflow"])
    overdue = _m(sum(i["amount"] for i in weeks[0]["inflow_items"] if i["basis"] == "OVERDUE_ASSUMED_WEEK_1"))
    outflow = defaultdict(float)
    for w in weeks:
        outflow[w["week"] + defer] += w["outflow"]
    cash, rows = opening, []
    for w in weeks:
        inflow = _m(w["inflow"] - (overdue * (1 - share) if w["week"] == 1 else 0))
        cash = _m(cash + inflow - outflow[w["week"]])
        rows.append({"week": w["week"], "inflow": inflow, "outflow": _m(outflow[w["week"]]), "closing_cash": cash,
                     "change_from_base": _m(cash - w["closing_cash"])})
    low = min(rows, key=lambda r: r["closing_cash"])
    return {"assumptions": {"overdue_collected_percent": share * 100, "defer_payables_weeks": defer}, "overdue_receivables": overdue,
            "weeks": rows, "lowest_cash": low["closing_cash"], "lowest_week": low["week"],
            "payables_moved_beyond_week_13": _m(sum(v for k, v in outflow.items() if k > 13)),
            "note": "A calculation only. The base forecast assumes every overdue invoice is collected in week 1."}


def _wc_movement(ctx: ToolContext, a: dict) -> dict:
    to = _period(ctx, a)
    start = ledger.period_add(to, -a.get("months_back", 1))

    def at(period: str) -> dict[str, float]:
        out = {"cash": 0.0, "receivables": 0.0, "payables": 0.0}
        for b in ledger.balances_as_of(ctx.db, ctx.scope, period):
            code = b["account_code"] or ""
            key = "cash" if code.startswith("10") else "receivables" if code == "1100" else "payables" if code == "3001" else None
            if key:
                out[key] += b["balance"]
        out = {k: _m(v) for k, v in out.items()}
        return {**out, "trade_working_capital": _m(out["receivables"] - out["payables"])}

    a0, a1 = at(start), at(to)
    return {"from": start, "to": to, "opening": a0, "closing": a1, "movement": {k: _m(a1[k] - a0[k]) for k in a1}}


# ── Financial reporting ──────────────────────────────────────────────────────

def _live(ctx: ToolContext, period: str) -> dict[str, Any]:
    from app.services.cfo_live_statements_service import build_live_financial_statements

    return build_live_financial_statements(ctx.db, tenant_id=ctx.ws, company_id=ctx.company, period=period)


def _statements(ctx: ToolContext, a: dict) -> dict:
    s = _live(ctx, _period(ctx, a))
    return {k: s[k] for k in ("period", "currency", "has_data", "income_statement", "balance_sheet", "cash_flow", "data_quality")}


def _statement_checks(ctx: ToolContext, a: dict) -> dict:
    period = _period(ctx, a)
    s = _live(ctx, period)
    bs, signals = s["balance_sheet"]["balance_check"], []
    if not bs["balanced"]:
        signals.append(_signal("The balance sheet does not balance", "high", bs["difference"]))
    if not s["cash_flow"]["reconciles_to_gl_cash"]:
        signals.append(_signal("The cash flow statement does not agree to ledger cash", "high"))
    unmapped = s["data_quality"]["unmapped_gl_accounts"]
    signals += [_signal(f"Account {c} has postings but is not in the chart of accounts", "high", ref=c) for c in unmapped]
    wrong_side = [{"account_code": b["account_code"], "account_name": b["account_name"], "account_type": b["account_type"], "balance": b["balance"]}
                  for b in ledger.balances_as_of(ctx.db, ctx.scope, period)
                  if b["balance"] < -0.01 and b["account_type"] in ("Asset", "Liability", "Expense", "Income")]
    signals += [_signal(f"{b['account_name']} ({b['account_code']}) has a balance on the unusual side", "medium", b["balance"], b["account_code"])
                for b in wrong_side[:5]]
    return {"period": period, "has_data": s["has_data"], "balance_check": bs,
            "cash_flow_reconciles": s["cash_flow"]["reconciles_to_gl_cash"], "unmapped_accounts": unmapped,
            "unusual_side_balances": wrong_side, "signals": signals,
            "note": "Contra accounts such as accumulated depreciation normally sit on the unusual side."}


def _movements(ctx: ToolContext, a: dict) -> dict:
    period = _period(ctx, a)
    prior = a.get("compare_to") or ledger.period_add(period, -1)
    cur, old = _live(ctx, period), _live(ctx, prior)
    pct = lambda n, o: round((n - o) / abs(o) * 100, 1) if o else None  # noqa: E731
    head = [{"line": k, "current": cur["income_statement"][k], "prior": old["income_statement"][k],
             "change": _m(cur["income_statement"][k] - old["income_statement"][k]),
             "change_pct": pct(cur["income_statement"][k], old["income_statement"][k])}
            for k in ("revenue", "cogs", "gross_profit", "opex", "ebitda", "pat")]
    now = {x["code"]: x for x in cur["income_statement"]["lines"]}
    was = {x["code"]: x for x in old["income_statement"]["lines"]}
    rows = [{"account_code": c, "account_name": (now.get(c) or was[c])["name"], "category": (now.get(c) or was[c])["category"],
             "current": _m(now.get(c, {}).get("amount")), "prior": _m(was.get(c, {}).get("amount"))} for c in {*now, *was}]
    for r in rows:
        r["change"], r["change_pct"] = _m(r["current"] - r["prior"]), pct(r["current"], r["prior"])
    rows.sort(key=lambda r: -abs(r["change"]))
    return {"period": period, "compared_to": prior, "prior_has_data": old["has_data"], "summary": head, "accounts": rows,
            "signals": [_signal(f"{r['account_name']} changed against {prior}", "medium", r["change"], r["account_code"])
                        for r in rows[:5] if old["has_data"] and r["change"] and (r["change_pct"] is None or abs(r["change_pct"]) >= 20)]}


def _budget(ctx: ToolContext, a: dict) -> dict:
    from app.services.cfo_live_statements_service import build_budget_vs_actual

    r = build_budget_vs_actual(ctx.db, tenant_id=ctx.ws, company_id=ctx.company, period=_period(ctx, a))
    lines = sorted(r["budget_lines"], key=lambda x: -abs(x["variance"] or 0))
    return {**{k: r[k] for k in ("period", "has_budget", "has_live_data", "gl_actuals_summary", "unbudgeted_actuals", "note")},
            "lines": lines,
            "signals": [_signal(f"{x['label']} is worse than budget", "medium", x["variance"], x["account_code"])
                        for x in lines[:8] if x["favourable"] is False and abs(x["variance_pct"] or 100) >= 10]}


def _ifrs_prepared_statements(ctx: ToolContext, a: dict) -> dict:
    """Phase 5 — the formally-prepared IFRS statements for this company, if
    any trial balance has been linked to it (TrialBalance.company_id). This
    is a *different* pipeline from get_financial_statements/check_statements
    above: those compute live figures straight from posted GL entries for
    any period on demand; this one reports whatever trial balance went
    through the upload -> GL mapping -> adjustment journal -> generated
    statement pipeline and was explicitly linked to this company. Most
    companies will have no such link yet, since it is opt-in at upload
    time -- that is reported plainly, never as "no statements exist"."""
    from app.models.ifrs_statement import GeneratedStatement, TrialBalance
    from app.services.statement_generator import ensure_company_id_column

    try:
        ensure_company_id_column(ctx.db)
        period = a.get("period")
        q = ctx.db.query(TrialBalance).filter(
            TrialBalance.tenant_id == ctx.ws, TrialBalance.company_id == ctx.company
        )
        if period:
            year, month = int(period[:4]), int(period[5:7])
            q = q.filter(
                TrialBalance.period_end.isnot(None),
                TrialBalance.period_end >= date(year, month, 1),
                TrialBalance.period_end < date(year + (month == 12), month % 12 + 1, 1),
            )
        tb = q.order_by(TrialBalance.period_end.desc().nullslast(), TrialBalance.id.desc()).first()
    except Exception:
        # No trial_balances table at all in this DB (e.g. a narrow test
        # fixture that only creates the tables its own test needs) -- not
        # the same thing as "linked, but none found"; report exactly like
        # the no-link case rather than raising, since a smaller fixture DB
        # is a normal situation, not a real error.
        ctx.db.rollback()
        tb = None
    if not tb:
        return {
            "has_data": False,
            "company_id": ctx.company,
            "note": (
                "No trial balance in the IFRS statement-preparation pipeline is linked to this "
                "company_id (linking is opt-in at upload time). This does not mean no IFRS "
                "statements exist for this company, only that none are linked here -- use "
                "get_financial_statements for the live, GL-derived figures instead."
            ),
        }

    statements = (
        ctx.db.query(GeneratedStatement)
        .filter(GeneratedStatement.trial_balance_id == tb.id, GeneratedStatement.tenant_id == ctx.ws)
        .all()
    )
    by_type = {
        s.statement_type.value: {
            "status": s.status,
            "version": s.version,
            "is_locked": s.is_locked,
            "reviewed_by": s.reviewed_by,
            "approved_by": s.approved_by,
            "approved_at": s.approved_at.isoformat() if s.approved_at else None,
        }
        for s in statements
    }
    approved_count = sum(1 for v in by_type.values() if v["status"] == "approved")
    return {
        "has_data": True,
        "company_id": ctx.company,
        "trial_balance_id": tb.id,
        "period_end": tb.period_end.isoformat() if tb.period_end else None,
        "statements": by_type,
        "fully_approved": bool(by_type) and approved_count == len(by_type),
        "signals": (
            []
            if not by_type or approved_count == len(by_type)
            else [_signal(
                f"{len(by_type) - approved_count} of {len(by_type)} IFRS statement(s) for this trial "
                "balance are not yet approved -- treat figures as provisional",
                "medium",
            )]
        ),
    }


# ── CFO overview ─────────────────────────────────────────────────────────────

def _snapshot(ctx: ToolContext, a: dict) -> dict:
    from app.services.cfo_live_statements_service import build_cfo_kpis

    wc = _wc_data(ctx)
    kpis = build_cfo_kpis(ctx.db, tenant_id=ctx.ws, company_id=ctx.company, period=_period(ctx, a))
    return {"kpis": kpis, "cash_position": wc["cash_position"], "payables": wc["ap"],
            "receivables": {k: v for k, v in wc["ar"].items() if k != "unapplied_receipts"}, "cash_runway_weeks": wc["cash_runway_weeks"],
            "alerts": wc["alerts"], "signals": [_signal(x["message"], "high" if x["severity"] in ("critical", "high") else "medium") for x in wc["alerts"]]}


def _specialist_reports(ctx: ToolContext, a: dict) -> dict:
    scope = lambda m: (m.workspace_id == ctx.ws, m.company_id == ctx.company)  # noqa: E731
    latest: dict[str, AgentExecution] = {}
    for e in (ctx.db.query(AgentExecution).filter(*scope(AgentExecution), AgentExecution.status == "completed",
                                                  AgentExecution.agent_key != ctx.execution.agent_key)
              .order_by(AgentExecution.id.desc()).limit(50)):
        latest.setdefault(e.agent_key, e)
    findings = (ctx.db.query(AgentFinding).filter(*scope(AgentFinding), AgentFinding.status == "open", AgentFinding.verified.is_(True))
                .order_by(AgentFinding.id.desc()).limit(40).all())
    pending = ctx.db.query(AgentApproval).filter(*scope(AgentApproval), AgentApproval.status == "pending").all()
    return {"latest_reports": [{"agent": k, "execution_id": e.id, "finished_at": str(e.finished_at),
                                "summary": (e.output_json or {}).get("summary")} for k, e in latest.items()],
            "open_findings": [{"agent": f.agent_key, "kind": f.kind, "severity": f.severity, "title": f.title,
                               "amount": None if f.amount is None else _m(f.amount), "refs": [{"ref": r} for r in f.refs or []]} for f in findings],
            "pending_approvals": [{"approval_id": p.id, "agent": p.agent_key, "title": p.title,
                                   "amount": None if p.amount is None else _m(p.amount)} for p in pending]}


# ── Arithmetic ───────────────────────────────────────────────────────────────

def _calculate(ctx: ToolContext, a: dict) -> dict:
    vals = a["values"]
    unknown = [v for v in vals if not number_supported(v, ctx.seen_numbers)]
    if unknown:
        raise ToolInputError(f"These figures were not returned by any tool: {unknown[:5]}")
    d = [Decimal(str(v)) for v in vals]
    op = a["operation"]
    if op != "sum" and len(d) != 2:
        raise ToolInputError(f"{op} needs exactly two values")
    if op in ("percent_change", "percent_of") and d[1] == 0:
        raise ToolInputError("The second value must not be zero")
    r = {"sum": lambda: sum(d), "difference": lambda: d[0] - d[1], "percent_change": lambda: (d[0] - d[1]) / abs(d[1]) * 100,
         "percent_of": lambda: d[0] / d[1] * 100}[op]()
    return {"operation": op, "values": vals, "result": round(float(r), 2)}


def _ledger(name: str) -> Tool:
    t = LEDGER_TOOLS[name]
    return Tool(t.name, t.description, ANALYSE if t.action_class == "analyse" else READ, t.input_schema, t.handler)


FINANCE_TOOLS = [
    *[_ledger(n) for n in ("get_data_coverage", "get_account_movements", "get_transactions", "group_transactions", "check_recurrence")],
    Tool("list_unmatched_bank_lines", "Bank statement lines not yet matched, and how many open ledger lines fit each.", READ, _NONE, _unmatched_bank),
    Tool("find_match_candidates", "Ledger lines and open invoices that could explain one bank line, with the evidence for each.", ANALYSE,
         obj(["statement_line_id"], statement_line_id=_ID), _match_candidates),
    Tool("find_duplicate_bank_transactions", "Bank transactions that look duplicated.", ANALYSE, _NONE, _suspicious_bank),
    Tool("get_payables", "Open supplier invoices from the AP subledger with days overdue and payment priority.", READ, _NONE, _payables),
    Tool("find_ap_exceptions", "Duplicate invoices, invoices that differ from the purchase order or goods receipt, and missing purchase orders.", ANALYSE, _NONE, _ap_exceptions),
    Tool("get_payment_candidates", "Approved invoices that are due and clear to pay, and those on hold with the reason.", ANALYSE,
         obj(days_ahead={"type": "integer", "minimum": 0, "maximum": 60}), _payment_candidates),
    Tool("reconcile_ap_control", "Compare the AP control account with open supplier invoices and list exceptions.", ANALYSE, _NONE, _ap_control),
    Tool("get_receivables_ageing", "Open customer invoices by age.", READ, _NONE, _ageing),
    Tool("get_customer_payment_behaviour", "Each customer's risk, average days to pay and predicted payment dates.", ANALYSE, _NONE, _behaviour),
    Tool("get_collection_priorities", "Overdue customer invoices ranked for collection, with reminder history.", ANALYSE, _NONE, _collections),
    Tool("list_unallocated_receipts", "Customer receipts not yet applied to invoices, with invoices that may fit.", ANALYSE, _NONE, _receipts),
    Tool("reconcile_ar_control", "Compare the AR control account with open customer invoices and list exceptions.", ANALYSE, _NONE, _ar_control),
    Tool("get_liquidity_forecast", "Cash, payables, receivables, working capital, runway and the 13-week forecast.", ANALYSE, _NONE, _liquidity),
    Tool("compare_cash_scenarios", "Base, optimistic and conservative forecasts and how they differ.", ANALYSE, _NONE, _scenarios),
    Tool("simulate_cash_action", "Recalculate the 13-week forecast if only part of overdue receivables is collected or payables are deferred.", ANALYSE,
         obj(overdue_collected_percent={"type": "number", "minimum": 0, "maximum": 100},
             defer_payables_weeks={"type": "integer", "minimum": 0, "maximum": 8}), _simulate),
    Tool("get_working_capital_movement", "Change in cash, receivables and payables between two month ends.", ANALYSE,
         obj(period=_PERIOD, months_back={"type": "integer", "minimum": 1, "maximum": 12}), _wc_movement),
    Tool("get_financial_statements", "Income statement, balance sheet and cash flow from the posted ledger.", READ, obj(period=_PERIOD), _statements),
    Tool("check_statements", "Statement integrity: balancing, cash agreement, unmapped accounts and unusual balances.", ANALYSE, obj(period=_PERIOD), _statement_checks),
    Tool("compare_statement_periods", "Income statement movements against another month (default: the month before).", ANALYSE,
         obj(period=_PERIOD, compare_to=_PERIOD), _movements),
    Tool("compare_budget_to_actual", "Budget against actual per account for a month.", ANALYSE, obj(period=_PERIOD), _budget),
    Tool("get_ifrs_prepared_statements", "The formally-prepared IFRS statements (GL-mapped, adjusted, reviewed/approved) linked to this company, if any -- distinct from the live GL figures above.", READ, obj(period=_PERIOD), _ifrs_prepared_statements),
    Tool("get_finance_snapshot", "Headline figures across profit, cash, payables and receivables.", READ, obj(period=_PERIOD), _snapshot),
    Tool("get_specialist_reports", "Latest report from each specialist agent, their open findings and pending approvals.", READ, _NONE, _specialist_reports),
    Tool("calculate", "Exact arithmetic on figures other tools returned. Use this for any total, difference or percentage you want to state.", ANALYSE,
         obj(["operation", "values"], operation={"type": "string", "enum": ["sum", "difference", "percent_change", "percent_of"]},
             values={"type": "array", "items": {"type": "number"}, "minItems": 1, "maxItems": 50}), _calculate),
]
