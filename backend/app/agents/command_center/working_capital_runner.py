"""Working Capital agent — live AP + AR + Bank cash position with AI narrative.

POST /api/agents/run/working_capital
Context keys (all optional):
  company_id  — company filter
  period      — YYYY-MM for P&L scope (defaults to current month)
"""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.services.working_capital_service import build_working_capital


def run(db: Session, tenant_id: str, context: dict[str, Any]) -> dict[str, Any]:
    company_id: str | None = context.get("company_id")
    try:
        wc = build_working_capital(db, tenant_id=tenant_id, company_id=company_id)
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Working capital calculation failed: {exc}",
            "output": None,
            "validation": {"passed": False, "errors": [str(exc)]},
        }

    # Validation checks
    errors: list[str] = []
    if not wc["data_quality"]["has_live_data"]:
        errors.append("no_live_data: no posted GL transactions found for this tenant/company")

    nwc = wc["net_working_capital"]
    ratio = wc["nwc_ratio"]
    alerts = wc["alerts"]
    critical = [a for a in alerts if a["severity"] == "critical"]
    high = [a for a in alerts if a["severity"] == "high"]

    # Build a plain-text narrative for AI context
    def _fmt(n: float | None) -> str:
        if n is None:
            return "—"
        return f"AED {abs(n):,.0f}" + (" (negative)" if n < 0 else "")

    narrative_lines = [
        f"WORKING CAPITAL AGENT REPORT — {wc['as_of']}",
        f"Net Working Capital: {_fmt(nwc)}  |  NWC Ratio: {f'{ratio:.2f}x' if ratio else '—'}",
        f"Current Assets: {_fmt(wc['current_assets'])}  |  Current Liabilities: {_fmt(wc['current_liabilities'])}",
        f"GL Cash Balance: {_fmt(wc['cash_position']['gl_balance'])}",
        f"AR Outstanding: {_fmt(wc['ar']['total'])} ({wc['ar']['invoice_count']} invoices, {_fmt(wc['ar']['overdue'])} overdue)",
        f"AP Outstanding: {_fmt(wc['ap']['total'])} ({wc['ap']['invoice_count']} invoices, {_fmt(wc['ap']['overdue'])} overdue)",
        f"Cash Runway: {wc['cash_runway_weeks']} weeks",
    ]
    if alerts:
        narrative_lines.append("Alerts: " + " | ".join(a["message"] for a in alerts))

    # 13-week forecast summary (first 4 weeks)
    forecast = wc.get("forecast_13w", [])
    if forecast:
        narrative_lines.append("13-Week Forecast (first 4 weeks):")
        for row in forecast[:4]:
            narrative_lines.append(
                f"  Week {row['week']} ({row['week_start']}): "
                f"In {_fmt(row['inflow'])} / Out {_fmt(row['outflow'])} / Cash {_fmt(row['closing_cash'])}"
            )

    output = {
        **wc,
        "agent_narrative": "\n".join(narrative_lines),
        "summary": {
            "nwc": nwc,
            "nwc_ratio": ratio,
            "cash": wc["cash_position"]["gl_balance"],
            "ar_total": wc["ar"]["total"],
            "ap_total": wc["ap"]["total"],
            "runway_weeks": wc["cash_runway_weeks"],
            "alert_count": len(alerts),
            "critical_alerts": len(critical),
        },
    }

    passed = len(errors) == 0 and len(critical) == 0

    return {
        "ok": passed,
        "error": errors[0] if errors else None,
        "output": output,
        "validation": {
            "passed": passed,
            "errors": errors,
            "warnings": [a["message"] for a in high],
        },
    }
