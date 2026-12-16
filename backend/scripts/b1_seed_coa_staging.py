"""B1 — Seed and validate UAE Chart of Accounts on 55434 (ap_slice1_baseline_n).

Creates a stable STAGING-APS1 tenant/company/workspace if not already present,
then seeds the full 62-account UAE CoA and validates required accounts.

BOUNDARIES:
  - Writes only to 127.0.0.1:55434 / ap_slice1_baseline_n
  - 55435, 55433, production, Supabase: untouched
  - Idempotent: safe to run multiple times
"""
from __future__ import annotations

import os
import sys

# Force target DB — never rely on ambient env
os.environ["DATABASE_URL"] = (
    "postgresql+psycopg2://baselinen:baselinen@127.0.0.1:55434/ap_slice1_baseline_n"
)
os.environ["ENVIRONMENT"] = "staging"
os.environ["ALLOW_DEMO_SEED"] = "false"
os.environ["ALLOW_REFERENCE_SEED"] = "false"
os.environ["ALLOW_STARTUP_SCHEMA_MUTATION"] = "false"

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.models.client_data import ApCompany, Tenant
from app.models.workspace import Workspace
from app.models.uae_accounting_full import UAEAccount
from app.services.uae_coa_service import seed_uae_chart_of_accounts

DB_URL = os.environ["DATABASE_URL"]

STAGING_TENANT_ID = "STAGING-APS1-TENANT"
STAGING_COMPANY_ID = "STAGING-APS1-COMPANY"
STAGING_WORKSPACE_ID = "STAGING-APS1-WS"
STAGING_TENANT_NAME = "AP Slice 1 Staging Tenant"
STAGING_COMPANY_NAME = "AP Slice 1 Staging Co LLC"
STAGING_WORKSPACE_NAME = "AP Slice 1 Staging"

# Accounts required for F02 invoice recognition
REQUIRED_ACCOUNTS = {
    "1000": ("CURRENT ASSETS", "Header"),
    "1001": ("Cash in Hand - AED", "Current Asset"),
    "1002": ("Cash at Bank - ENBD", "Current Asset"),
    "1003": ("Cash at Bank - FAB", "Current Asset"),
    "1004": ("Cash at Bank - ADCB", "Current Asset"),
    "1110": ("VAT Recoverable (Input Tax)", "Current Asset"),
    "3001": ("Trade Payables", "Current Liability"),
    "7140": ("Professional Fees", "Admin"),
}


def _assert_db_identity(conn) -> None:
    row = conn.execute(text("SELECT current_database(), version()")).fetchone()
    db_name, ver = row
    assert db_name == "ap_slice1_baseline_n", f"Wrong DB: {db_name}"
    assert "16." in ver, f"Unexpected PG version: {ver}"
    print(f"  DB identity confirmed: {db_name} / {ver.split(',')[0]}")


def _ensure_tenant(session) -> None:
    t = session.get(Tenant, STAGING_TENANT_ID)
    if t is None:
        session.add(Tenant(id=STAGING_TENANT_ID, name=STAGING_TENANT_NAME, plan="staging"))
        session.flush()
        print("  Created staging tenant")
    else:
        print("  Tenant already exists")


def _ensure_workspace(session) -> None:
    ws = session.get(Workspace, STAGING_WORKSPACE_ID)
    if ws is None:
        session.add(Workspace(
            id=STAGING_WORKSPACE_ID,
            name=STAGING_WORKSPACE_NAME,
            legal_entity_name=STAGING_COMPANY_NAME,
            trn_number="000000000000000",
            country="UAE",
            currency="AED",
            fiscal_year_start_month=1,
            fiscal_year_end_month=12,
            industry="Services",
            is_active=True,
        ))
        session.flush()
        print("  Created staging workspace")
    else:
        print("  Workspace already exists")


def _ensure_company(session) -> None:
    co = session.get(ApCompany, STAGING_COMPANY_ID)
    if co is None:
        session.add(ApCompany(
            id=STAGING_COMPANY_ID,
            tenant_id=STAGING_TENANT_ID,
            name=STAGING_COMPANY_NAME,
            slug="staging-aps1",
            market="uae",
            accounting_standard="IFRS",
        ))
        session.flush()
        print("  Created staging AP company")
    else:
        print("  AP company already exists")


def _validate_coa(session) -> None:
    accounts = {
        a.code: a
        for a in session.query(UAEAccount).filter(
            UAEAccount.tenant_id == STAGING_TENANT_ID
        ).all()
    }

    errors = []

    # 1000 must be a non-posting Header
    if "1000" not in accounts:
        errors.append("1000 missing")
    else:
        a = accounts["1000"]
        if a.sub_type != "Header":
            errors.append(f"1000 sub_type={a.sub_type!r} expected 'Header'")

    # 1001–1004 are approved cash leaves
    for code in ("1001", "1002", "1003", "1004"):
        if code not in accounts:
            errors.append(f"{code} missing")
        else:
            a = accounts[code]
            if a.sub_type != "Current Asset":
                errors.append(f"{code} sub_type={a.sub_type!r} expected 'Current Asset'")
            if a.account_type != "Asset":
                errors.append(f"{code} account_type={a.account_type!r} expected 'Asset'")

    # 3001 Trade Payables
    if "3001" not in accounts:
        errors.append("3001 missing")
    else:
        a = accounts["3001"]
        if a.name != "Trade Payables":
            errors.append(f"3001 name={a.name!r}")
        if a.account_type != "Liability":
            errors.append(f"3001 type={a.account_type!r}")

    # F02 required: 7140 and 1110
    for code in ("7140", "1110"):
        if code not in accounts:
            errors.append(f"{code} missing (required for F02)")

    # Check all required
    for code, (name, _) in REQUIRED_ACCOUNTS.items():
        if code not in accounts:
            errors.append(f"{code} ({name}) missing")

    if errors:
        print("\n  VALIDATION ERRORS:")
        for e in errors:
            print(f"    ✗ {e}")
        raise SystemExit(1)

    print(f"  All {len(accounts)} accounts present and validated")
    print(f"  Required accounts confirmed: {', '.join(sorted(REQUIRED_ACCOUNTS))}")


def _validate_idempotency(session) -> None:
    before = session.query(UAEAccount).filter(
        UAEAccount.tenant_id == STAGING_TENANT_ID
    ).count()
    added = seed_uae_chart_of_accounts(STAGING_TENANT_ID, session, company_id=STAGING_COMPANY_ID)
    after = session.query(UAEAccount).filter(
        UAEAccount.tenant_id == STAGING_TENANT_ID
    ).count()
    assert added == 0, f"Reseed added {added} accounts — not idempotent"
    assert before == after, f"Row count changed: {before} → {after}"
    print(f"  Idempotency confirmed: 0 new rows on reseed (total={after})")


def main() -> None:
    print("=" * 60)
    print("B1 — UAE CoA seed on ap_slice1_baseline_n (55434)")
    print("=" * 60)

    engine = create_engine(DB_URL, echo=False)
    Session = sessionmaker(bind=engine)

    with engine.connect() as conn:
        print("\n[1] DB identity check")
        _assert_db_identity(conn)

    with Session() as session:
        print("\n[2] Ensure staging tenant / company / workspace")
        _ensure_tenant(session)
        _ensure_workspace(session)
        _ensure_company(session)
        session.commit()

        print("\n[3] Seed UAE CoA")
        added = seed_uae_chart_of_accounts(
            STAGING_TENANT_ID, session, company_id=STAGING_COMPANY_ID
        )
        print(f"  Seeded {added} accounts")

        print("\n[4] Validate required accounts")
        _validate_coa(session)

        print("\n[5] Idempotency check (reseed)")
        _validate_idempotency(session)

    print("\n" + "=" * 60)
    print("B1 PASS")
    print(f"  Tenant:    {STAGING_TENANT_ID}")
    print(f"  Company:   {STAGING_COMPANY_ID}")
    print(f"  Workspace: {STAGING_WORKSPACE_ID}")
    print("=" * 60)


if __name__ == "__main__":
    main()
