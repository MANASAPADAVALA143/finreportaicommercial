"""
zoho_service.py
───────────────
Zoho Books ERP integration service.
Pulls invoices (bills) and journal entries from Zoho Books API.
Transforms data to match existing InvoiceFlow and JE Anomaly formats.

Phase 4 also adds Trial Balance / GL retrieval here (get_trial_balance /
format_trial_balance_for_ifrs / auto_map_from_zoho_accounts), reusing the
same OAuth plumbing, so it can feed the same revision-managed Trial
Balance pipeline that app/services/tally_service.py feeds for Tally.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import date, datetime, timedelta
from typing import Any

import httpx
import pandas as pd

log = logging.getLogger(__name__)

ZOHO_API_BASE      = "https://www.zohoapis.in/books/v3"
ZOHO_ACCOUNTS_URL  = "https://accounts.zoho.in/oauth/v2/token"
ZOHO_CLIENT_ID     = os.getenv("ZOHO_CLIENT_ID")
ZOHO_CLIENT_SECRET = os.getenv("ZOHO_CLIENT_SECRET")
ZOHO_REDIRECT_URI  = os.getenv("ZOHO_REDIRECT_URI", "")


class ZohoAuthError(RuntimeError):
    """Raised when the Zoho access token is invalid/expired and the caller
    must refresh it (and may retry once with the new token)."""


class ZohoRateLimitError(RuntimeError):
    """Raised when Zoho's API rate limit was hit and a single built-in
    backoff-and-retry already failed; the caller should try again later."""


# Zoho Books chart-of-accounts `account_type` -> exact IFRS line labels
# (same target vocabulary as TALLY_TO_IFRS_MAP in tally_service.py).
ZOHO_TO_IFRS_MAP: dict[str, str] = {
    "cash": "Cash and cash equivalents",
    "bank": "Cash and cash equivalents",
    "accounts_receivable": "Trade and other receivables (gross)",
    "other_current_asset": "Prepayments and other current assets",
    "stock": "Inventories",
    "fixed_asset": "Property plant and equipment (gross)",
    "other_asset": "Other financial assets",
    "intangible_asset": "Other intangible assets",
    "accounts_payable": "Trade and other payables",
    "other_current_liability": "Accruals and other payables",
    "credit_card": "Borrowings — current",
    "long_term_liability": "Borrowings — non-current",
    "other_liability": "Provisions",
    "equity": "Share capital",
    "income": "Revenue from contracts with customers",
    "other_income": "Other income",
    "expense": "General and administrative expense",
    "cost_of_goods_sold": "Cost of goods sold",
    "other_expense": "Other operating expenses",
}


class ZohoService:
    """Async Zoho Books API client."""

    # ── OAuth ──────────────────────────────────────────────────────────────────

    async def refresh_access_token(self, refresh_token: str) -> dict[str, Any]:
        """Exchange refresh token for new access token (valid ~1 hour)."""
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                ZOHO_ACCOUNTS_URL,
                params={
                    "refresh_token": refresh_token,
                    "client_id":     ZOHO_CLIENT_ID,
                    "client_secret": ZOHO_CLIENT_SECRET,
                    "grant_type":    "refresh_token",
                },
            )
            return resp.json()

    async def exchange_auth_code(self, auth_code: str) -> dict[str, Any]:
        """Exchange one-time auth code for access + refresh tokens."""
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                ZOHO_ACCOUNTS_URL,
                params={
                    "grant_type":    "authorization_code",
                    "client_id":     ZOHO_CLIENT_ID,
                    "client_secret": ZOHO_CLIENT_SECRET,
                    "redirect_uri":  ZOHO_REDIRECT_URI,
                    "code":          auth_code,
                },
            )
            return resp.json()

    # ── Data fetching ──────────────────────────────────────────────────────────

    async def get_unpaid_bills(
        self,
        org_id: str,
        access_token: str,
        days_back: int = 30,
    ) -> list[dict[str, Any]]:
        """Fetch all unpaid vendor bills (AP invoices awaiting processing)."""
        date_from = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%d")
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{ZOHO_API_BASE}/bills",
                headers={"Authorization": f"Zoho-oauthtoken {access_token}"},
                params={
                    "organization_id": org_id,
                    "status":          "unpaid",
                    "date_start":      date_from,
                    "sort_column":     "created_time",
                    "sort_order":      "D",
                    "per_page":        200,
                },
            )
            data = resp.json()
            bills = data.get("bills", [])
            log.info("[Zoho] fetched %d unpaid bills", len(bills))
            return bills

    async def get_journal_entries(
        self,
        org_id: str,
        access_token: str,
        days_back: int = 30,
    ) -> list[dict[str, Any]]:
        """Fetch manual journal entries — feeds JE Anomaly Detection engine."""
        date_from = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%d")
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{ZOHO_API_BASE}/journalentries",
                headers={"Authorization": f"Zoho-oauthtoken {access_token}"},
                params={
                    "organization_id": org_id,
                    "date_start":      date_from,
                    "per_page":        500,
                },
            )
            data = resp.json()
            entries = data.get("journalentries", [])
            log.info("[Zoho] fetched %d journal entries", len(entries))
            return entries

    async def get_chart_of_accounts(
        self,
        org_id: str,
        access_token: str,
    ) -> list[dict[str, Any]]:
        """Fetch chart of accounts for GL code mapping (cache after first call)."""
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{ZOHO_API_BASE}/chartofaccounts",
                headers={"Authorization": f"Zoho-oauthtoken {access_token}"},
                params={"organization_id": org_id},
            )
            return resp.json().get("chartofaccounts", [])

    async def update_bill_status(
        self,
        org_id: str,
        access_token: str,
        bill_id: str,
        status: str,
    ) -> dict[str, Any]:
        """Write approval status back to Zoho after InvoiceFlow decision."""
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.put(
                f"{ZOHO_API_BASE}/bills/{bill_id}",
                headers={"Authorization": f"Zoho-oauthtoken {access_token}"},
                params={"organization_id": org_id},
                json={"status": status},
            )
            return resp.json()

    async def _get_with_retry(
        self, url: str, headers: dict[str, str], params: dict[str, Any]
    ) -> dict[str, Any]:
        """GET with one retry on a 429 (honoring Retry-After, falling back to
        a short fixed backoff), and a typed error for an expired/invalid
        token so the caller can refresh and retry at the call-site level."""
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(url, headers=headers, params=params)
            if resp.status_code == 429:
                wait_s = float(resp.headers.get("Retry-After", "2") or "2")
                await asyncio.sleep(min(wait_s, 10.0))
                resp = await client.get(url, headers=headers, params=params)
                if resp.status_code == 429:
                    raise ZohoRateLimitError("Zoho API rate limit exceeded after retry")
            if resp.status_code == 401:
                raise ZohoAuthError(f"Zoho access token rejected: {resp.text[:500]}")
            if resp.status_code != 200:
                raise RuntimeError(f"Zoho API error {resp.status_code}: {resp.text[:500]}")
            return resp.json()

    async def get_trial_balance(
        self,
        org_id: str,
        access_token: str,
        from_date: date,
        to_date: date,
    ) -> list[dict[str, Any]]:
        """Fetch the Trial Balance report (reports/trialbalance). Zoho's
        reports API returns a (possibly nested, grouped-by-category)
        structure rather than a flat account list; this walks it and
        collects every leaf node that looks like an account balance, across
        pages if the response is paginated (page_context.has_more_page)."""
        rows: list[dict[str, Any]] = []
        page = 1
        while True:
            data = await self._get_with_retry(
                f"{ZOHO_API_BASE}/reports/trialbalance",
                headers={"Authorization": f"Zoho-oauthtoken {access_token}"},
                params={
                    "organization_id": org_id,
                    "from_date": from_date.isoformat(),
                    "to_date": to_date.isoformat(),
                    "page": page,
                    "per_page": 200,
                },
            )
            rows.extend(self._flatten_trial_balance(data.get("trial_balance", data)))
            page_context = data.get("page_context") or {}
            if not page_context.get("has_more_page"):
                break
            page += 1
            if page > 50:
                log.warning("[Zoho] Trial balance pagination exceeded 50 pages; stopping")
                break
        log.info("[Zoho] fetched %d trial balance account rows", len(rows))
        return rows

    def _flatten_trial_balance(self, node: Any) -> list[dict[str, Any]]:
        """Zoho's report JSON nests accounts under category/group headers
        with varying depth and key names across API versions. Rather than
        assume one exact shape, walk every dict/list and collect any dict
        that identifies an account (account_id or account_name) and carries
        a balance (debit/credit or closing_balance/debit_total/credit_total)."""
        leaves: list[dict[str, Any]] = []

        def walk(n: Any) -> None:
            if isinstance(n, dict):
                has_identity = "account_id" in n or "account_name" in n
                has_balance = any(
                    k in n for k in ("debit", "credit", "closing_balance", "debit_total", "credit_total")
                )
                if has_identity and has_balance:
                    leaves.append(n)
                    return
                for v in n.values():
                    walk(v)
            elif isinstance(n, list):
                for item in n:
                    walk(item)

        walk(node)
        return leaves

    # ── Format transformers ────────────────────────────────────────────────────

    def format_bills_for_invoiceflow(self, bills: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Transform Zoho bill → InvoiceFlow schema."""
        out = []
        for bill in bills:
            out.append({
                "invoice_number": bill.get("bill_number"),
                "vendor_name":    bill.get("vendor_name"),
                "vendor_id":      bill.get("vendor_id"),
                "invoice_date":   bill.get("date"),
                "due_date":       bill.get("due_date"),
                "total_amount":   float(bill.get("total", 0)),
                "currency":       bill.get("currency_code", "INR"),
                "line_items": [
                    {
                        "description":  item.get("description"),
                        "quantity":     item.get("quantity"),
                        "rate":         item.get("rate"),
                        "amount":       item.get("item_total"),
                        "account_name": item.get("account_name"),
                        "account_id":   item.get("account_id"),
                    }
                    for item in bill.get("line_items", [])
                ],
                "status":       bill.get("status"),
                "source":       "zoho_books",
                "zoho_bill_id": bill.get("bill_id"),
                "notes":        bill.get("notes", ""),
            })
        return out

    def format_journal_entries_for_anomaly(
        self, entries: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Transform Zoho journal entries → FinReportAI JE Anomaly format.
        Flattens line items: one row per JE line.
        """
        out = []
        for entry in entries:
            for line in entry.get("line_items", []):
                amount   = float(line.get("amount", 0))
                is_debit = line.get("debit_or_credit") == "debit"
                out.append({
                    "je_id":            entry.get("journal_id"),
                    "date":             entry.get("date"),
                    "reference_number": entry.get("reference_number", ""),
                    "narration":        entry.get("notes", ""),
                    "account":          line.get("account_name", ""),
                    "account_code":     line.get("account_id", ""),
                    "debit":            amount if is_debit else 0,
                    "credit":           0 if is_debit else amount,
                    "amount":           amount,
                    "preparer":         entry.get("created_by_name", "zoho_system"),
                    "source":           "zoho_books",
                })
        return out

    # ── Trial Balance normalisation (Phase 4) ──────────────────────────────────

    def format_trial_balance_for_ifrs(self, rows: list[dict[str, Any]]) -> pd.DataFrame:
        """Normalises raw Zoho trial-balance leaf rows (whatever shape
        get_trial_balance's flattener found) into the same gl_code /
        gl_description / debit / credit / net_amount / account_type shape
        tally_service.import_trial_balance's DataFrame uses, so the same
        _persist_trial_balance_from_df revision pipeline can consume either.
        account_id is used as gl_code (not a synthesised counter like
        Tally's): it is stable for the same ledger account across re-pulls,
        which is exactly what the revision diff needs to match accounts
        between an earlier and a later pull of the same period."""
        out_rows: list[dict[str, Any]] = []
        for r in rows:
            account_id = str(r.get("account_id") or r.get("account_name") or "").strip()
            if not account_id:
                continue
            name = str(r.get("account_name") or account_id).strip()
            if "debit" in r or "credit" in r:
                dr = float(r.get("debit") or 0)
                cr = float(r.get("credit") or 0)
            elif "debit_total" in r or "credit_total" in r:
                dr = float(r.get("debit_total") or 0)
                cr = float(r.get("credit_total") or 0)
            else:
                bal = float(r.get("closing_balance") or 0)
                dr = bal if bal >= 0 else 0.0
                cr = -bal if bal < 0 else 0.0
            out_rows.append(
                {
                    "gl_code": account_id,
                    "gl_description": name,
                    "zoho_account_type": str(r.get("account_type") or ""),
                    "debit": dr,
                    "credit": cr,
                    "net_amount": dr - cr,
                }
            )
        df = pd.DataFrame(out_rows)
        if df.empty:
            raise RuntimeError(
                "No account rows in Zoho trial balance response. Check organization_id and period."
            )
        return df

    def auto_map_from_zoho_accounts(self, df: pd.DataFrame) -> pd.DataFrame:
        """Same pre-mapping approach as TallyService.auto_map_from_tally_groups,
        keyed off Zoho's account_type instead of a Tally ledger group."""
        out = df.copy()
        out["ifrs_line_item"] = ""
        out["mapping_source"] = "zoho_account_type"
        out["mapping_confidence"] = 0.0

        for idx, row in out.iterrows():
            acct_type = str(row.get("zoho_account_type") or "").strip().lower()
            if acct_type in ZOHO_TO_IFRS_MAP:
                out.at[idx, "ifrs_line_item"] = ZOHO_TO_IFRS_MAP[acct_type]
                out.at[idx, "mapping_confidence"] = 0.9
            if not str(out.at[idx, "ifrs_line_item"]).strip():
                out.at[idx, "mapping_source"] = "needs_ai"
                out.at[idx, "mapping_confidence"] = 0.0

        mapped = (out["ifrs_line_item"].astype(str).str.strip() != "").sum()
        total = len(out)
        log.info(
            "Zoho account-type pre-mapping: %s/%s (%.0f%%); remaining for AI: %s",
            mapped, total, (mapped / total * 100) if total else 0, total - mapped,
        )
        return out
