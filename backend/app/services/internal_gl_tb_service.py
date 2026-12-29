"""
Connects FinReportAI's own internal posted General Ledger (AP, AR, bank
settlement and manual journal entries all post into uae_journal_entries /
uae_journal_lines) to the IFRS statement-preparation pipeline, the same way
app/api/routes/erp_integration.py connects Tally and Zoho.

This module adds no new ledger, no new trial-balance calculation, and no
new financial-statement engine. The reconciled, independently-cross-checked
trial balance itself is built by the existing app.services.ai_cfo.trial_balance
module (already used by the AI CFO command centre) -- this module only
reshapes that dict into the same DataFrame shape
(gl_code, gl_description, debit, credit, net_amount, mapping_source, ...)
that _persist_trial_balance_from_df already consumes for Tally/Zoho, so the
revision pipeline, mapping carry-forward, and readiness gate are reused
unmodified.

Mapping policy: unlike Tally's ledger groups or Zoho's account_type, the
internal GL only classifies accounts into the five IFRS-neutral buckets
(Asset/Liability/Equity/Income/Expense) -- not enough to guess a specific
IFRS line item without risking a wrong classification. Every row is left
as mapping_source="needs_ai" so the existing AI-mapping review step (which
looks at the account's own name/code) classifies it, rather than this
module inventing a mapping it has no real basis for.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from app.services.ai_cfo import trial_balance as internal_tb
from app.services.ai_cfo.ledger import LedgerScope


class InternalGLNotReconciledError(RuntimeError):
    """Raised when the internal GL's own reconciliation checks fail for this
    scope/period -- the caller must not persist a trial balance built from
    data that does not even arithmetically balance or pass source
    reconciliation. Mirrors the "do not generate misleading statements"
    requirement that already gates auto-generation elsewhere in Phase 3/4."""


def period_from_dates(period_start: date, period_end: date) -> str:
    """The internal GL's trial_balance() takes a single YYYY-MM period, not
    a date range -- it is a point-in-time ("closing as of") balance, not a
    range of movements. Use the period containing period_end (the
    as-of date callers actually care about); period_start is accepted only
    to keep this function's signature symmetric with the Tally/Zoho path
    and is not otherwise used."""
    return f"{period_end.year:04d}-{period_end.month:02d}"


def _decimal(v: Any) -> Decimal:
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def build_internal_gl_trial_balance(
    db: Session, tenant_id: str, company_id: str, period_end: date, currency: str
) -> dict[str, Any]:
    """Runs the existing, independently-reconciled internal-GL trial balance
    (app.services.ai_cfo.trial_balance.trial_balance) for this scope as of
    period_end. Raises InternalGLNotReconciledError if it does not pass its
    own reconciliation checks -- callers must not persist an unreconciled
    result into the IFRS pipeline."""
    scope = LedgerScope(workspace_id=tenant_id, company_id=company_id)
    period = period_from_dates(period_end, period_end)
    result = internal_tb.trial_balance(db, scope, period, mode="closing_as_of", currency=currency)
    if not result["reconciliation_passed"]:
        raise InternalGLNotReconciledError(
            f"Internal GL trial balance for {company_id}/{period} failed reconciliation: "
            f"{[e['code'] for e in result['exceptions'] if e['relevance'] == 'company']}"
        )
    return result


def format_internal_gl_for_ifrs(tb_result: dict[str, Any]) -> pd.DataFrame:
    """Normalises the internal GL trial balance's account list into the
    same column shape _persist_trial_balance_from_df expects. account_code
    is FinReportAI's own chart-of-accounts code -- stable across repeated
    pulls for the same account, same role gl_code plays for Tally/Zoho, so
    re-pulls link correctly as Phase 3 revisions rather than unrelated rows."""
    accounts = tb_result.get("accounts") or []
    if not accounts:
        raise RuntimeError("Internal GL trial balance returned no posted accounts for this scope/period.")
    rows = []
    for acct in accounts:
        rows.append(
            {
                "gl_code": acct["account_code"],
                "gl_description": acct["account_name"],
                "internal_gl_account_type": acct["account_type"],
                "debit": float(_decimal(acct["debit"])),
                "credit": float(_decimal(acct["credit"])),
                "net_amount": float(_decimal(acct["natural_balance"])),
                "mapping_source": "needs_ai",
                "ifrs_line_item": "",
                "mapping_confidence": 0.0,
            }
        )
    return pd.DataFrame(rows)
