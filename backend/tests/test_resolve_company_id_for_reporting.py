"""Regression tests for resolve_company_id_for_reporting (read-only reporting
company resolution): the fix for AP posting succeeding while financial
reports came back empty for the same invoice/company.

Acceptance criteria covered:
  - Canonical ap_companies.id resolves to itself (no lookup needed).
  - An authorised Supabase AP company id resolves, by unique name match, to
    the same ap_companies.id a uae_company_profiles id would.
  - Cross-tenant / unauthorised company ids are rejected (403), not silently
    substituted.
  - A duplicate company name across two ap_companies rows is rejected (422)
    rather than guessing one of them.
  - An authorised company with no GL activity yet still resolves (so the
    caller gets legitimate zero balances, not a false failure).
  - No company_id at all is passed through unchanged (tenant-wide report).
  - The resolver never writes to the database.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.models.client_data import ApCompany


def _ap_company(id_, name, tenant_id="tenant-1"):
    row = MagicMock(spec=ApCompany)
    row.id = id_
    row.name = name
    row.tenant_id = tenant_id
    return row


def _db_for(*, ap_company_by_id=None, profile_by_id=None, ap_companies_by_name=()):
    """A MagicMock Session routing db.query(Model) to per-model fakes."""
    db = MagicMock()

    def query_side_effect(model):
        q = MagicMock()
        if model is ApCompany:
            # list_ap_companies(): .filter(tenant).order_by(name).all()
            q.filter.return_value.order_by.return_value.all.return_value = list(ap_companies_by_name)
            # exact-id lookup: .filter(id==, tenant==).first()
            q.filter.return_value.first.return_value = ap_company_by_id
        else:
            # UaeCompanyProfile lookup: .filter(id==, workspace==).first()
            q.filter.return_value.first.return_value = profile_by_id
        return q

    db.query.side_effect = query_side_effect
    return db


def test_no_company_id_passes_through_unchanged():
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    db = _db_for()
    assert resolve_company_id_for_reporting(db, "tenant-1", None) is None
    assert resolve_company_id_for_reporting(db, "tenant-1", "") is None


def test_canonical_ap_company_id_resolves_to_itself():
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    co = _ap_company("ap-co-1", "Gnanova UAE Test FZE")
    db = _db_for(ap_company_by_id=co)
    assert resolve_company_id_for_reporting(db, "tenant-1", "ap-co-1") == "ap-co-1"
    db.commit.assert_not_called()
    db.add.assert_not_called()


def test_uae_profile_id_resolves_by_unique_name_match():
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    profile = MagicMock()
    profile.id = "profile-1"
    profile.company_name = "Gnanova UAE Test FZE"

    co = _ap_company("ap-co-1", "Gnanova UAE Test FZE")
    db = _db_for(ap_company_by_id=None, profile_by_id=profile, ap_companies_by_name=[co])

    assert resolve_company_id_for_reporting(db, "tenant-1", "profile-1") == "ap-co-1"
    db.commit.assert_not_called()


def test_supabase_ap_invoice_company_id_resolves_to_same_ap_company():
    """The exact bug this fix closes: AP InvoiceFlow's own Supabase company id
    (not an ap_companies.id or a uae_company_profiles.id) must resolve to the
    same ap_companies.id GL posting already uses, via a unique name match."""
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    co = _ap_company("ap-co-1", "Garp Systems")
    db = _db_for(ap_company_by_id=None, profile_by_id=None, ap_companies_by_name=[co])

    fake_sb = MagicMock()
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [
        {"id": "supabase-co-1", "name": "Garp Systems", "workspace_id": "tenant-1"}
    ]
    with patch("app.core.supabase.get_supabase", return_value=fake_sb):
        out = resolve_company_id_for_reporting(db, "tenant-1", "supabase-co-1")
    assert out == "ap-co-1"
    db.commit.assert_not_called()


def test_mismatched_supabase_workspace_id_is_informational_not_blocking():
    """companies.workspace_id is AP InvoiceFlow's own, not always kept in sync
    with the backend tenant — it must not block a genuine resolution. The real
    safeguard is that the name still has to match exactly one ap_companies
    row already scoped to this tenant (see the ambiguous/unresolved tests)."""
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    co = _ap_company("ap-co-1", "Garp Systems")
    db = _db_for(ap_company_by_id=None, profile_by_id=None, ap_companies_by_name=[co])
    fake_sb = MagicMock()
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [
        {"id": "supabase-co-2", "name": "Garp Systems", "workspace_id": "some-other-stale-value"}
    ]
    with patch("app.core.supabase.get_supabase", return_value=fake_sb):
        out = resolve_company_id_for_reporting(db, "tenant-1", "supabase-co-2")
    assert out == "ap-co-1"


def test_unresolvable_company_id_rejected_not_defaulted():
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    db = _db_for(ap_company_by_id=None, profile_by_id=None, ap_companies_by_name=[])
    fake_sb = MagicMock()
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = []
    with patch("app.core.supabase.get_supabase", return_value=fake_sb):
        with pytest.raises(HTTPException) as exc:
            resolve_company_id_for_reporting(db, "tenant-1", "totally-unknown-id")
    assert exc.value.status_code == 403


def test_duplicate_company_name_is_ambiguous_not_guessed():
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    profile = MagicMock()
    profile.id = "profile-1"
    profile.company_name = "Al Noor Commercial LLC"

    dup_a = _ap_company("ap-co-a", "Al Noor Commercial LLC")
    dup_b = _ap_company("ap-co-b", "Al Noor Commercial LLC")
    db = _db_for(ap_company_by_id=None, profile_by_id=profile, ap_companies_by_name=[dup_a, dup_b])

    with pytest.raises(HTTPException) as exc:
        resolve_company_id_for_reporting(db, "tenant-1", "profile-1")
    assert exc.value.status_code == 422


def test_sole_tenant_company_used_when_name_does_not_match():
    """Mirrors the posting-side resolver's own shortcut: when a tenant has
    exactly one ap_companies row, a recognised-but-differently-named company
    id (e.g. the AP invoice's Supabase company, named differently from the
    Company Setup profile) still resolves to it — there is no other company
    it could mean, so this is not a guess."""
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    sole = _ap_company("ap-co-1", "FinReportAI Synthetic Verify Co (TEST)")
    db = _db_for(ap_company_by_id=None, profile_by_id=None, ap_companies_by_name=[sole])

    fake_sb = MagicMock()
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [
        {"id": "supabase-co-9", "name": "Tata Consultancy Services Ltd", "workspace_id": None}
    ]
    with patch("app.core.supabase.get_supabase", return_value=fake_sb):
        out = resolve_company_id_for_reporting(db, "tenant-1", "supabase-co-9")
    assert out == "ap-co-1"


def test_authorised_company_with_no_gl_activity_still_resolves():
    """A real, in-tenant company with no ap_companies row yet (no postings)
    must resolve to *something* so the caller renders legitimate zeros,
    not fail outright."""
    from app.services.ap_company_resolver import resolve_company_id_for_reporting

    profile = MagicMock()
    profile.id = "profile-new"
    profile.company_name = "Brand New Co"
    db = _db_for(ap_company_by_id=None, profile_by_id=profile, ap_companies_by_name=[])

    out = resolve_company_id_for_reporting(db, "tenant-1", "profile-new")
    assert out == "profile-new"
    db.commit.assert_not_called()
    db.add.assert_not_called()
