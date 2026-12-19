"""AP Slice 1 — PostgreSQL FOR UPDATE concurrency evidence.

Requires PostgreSQL (AP_SLICE1_PG_URL / DATABASE_URL) or a working PGlite runtime.
Local default SQLite is skipped — it is not equivalent FOR UPDATE evidence.

The simulated threading unit test in test_ap_slice1_settlement.py remains useful for
service sequencing but is not database-level proof.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from sqlalchemy import insert
from sqlalchemy.orm import joinedload

# Import FK targets so ORM metadata can resolve company_id / journal_entry_id.
from app.models.client_data import ApCompany  # noqa: F401
from app.models.company_setup import AccountingPeriod
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine
from app.models.uae_ap import UAEPurchaseInvoice, UAEVendor
from app.services import ap_settlement_service as settle
from app.services.uae_journal_service import create_journal_entry as real_create_journal_entry


_PROTECTED_PORTS = ("55432", "55433", "55434", "55435")


def _postgres_url() -> str | None:
    # This fixture DROPs tables. Only the dedicated variable is honoured: DATABASE_URL is
    # shared process-wide (other test modules set it at import) and has hit real staging.
    for key in ("AP_SLICE1_PG_URL",):
        raw = (os.environ.get(key) or "").strip()
        if raw.startswith("postgres"):
            if any(f":{port}/" in raw for port in _PROTECTED_PORTS):
                raise RuntimeError(
                    f"{key} points at a protected staging/verify database; "
                    "this test drops tables and must use a disposable database."
                )
            if raw.startswith("postgres://"):
                return "postgresql+psycopg2://" + raw[len("postgres://") :]
            if raw.startswith("postgresql://") and "+psycopg" not in raw:
                return "postgresql+psycopg2://" + raw[len("postgresql://") :]
            return raw
    return None


def _try_pglite_url() -> str | None:
    try:
        from py_pglite import PGliteManager
    except Exception:
        return None
    try:
        mgr = PGliteManager()
        mgr.start()
        mgr.wait_for_ready_basic(timeout=45)
        _try_pglite_url._mgr = mgr  # type: ignore[attr-defined]
        uri = mgr.get_psycopg_uri() or mgr.get_connection_string()
        return uri
    except Exception as exc:
        pytest.skip(f"PGlite unavailable for FOR UPDATE concurrency test: {exc}")
        return None


@pytest.fixture(scope="module")
def pg_engine():
    url = _postgres_url()
    if not url:
        url = _try_pglite_url()
    if not url:
        pytest.skip(
            "No PostgreSQL available (set AP_SLICE1_PG_URL). "
            "Default local SQLite cannot verify SELECT FOR UPDATE; "
            "documented in AP-SLICE1-IMPLEMENTATION-EVIDENCE.md."
        )
    from sqlalchemy.schema import CreateTable

    engine = create_engine(url, future=True, isolation_level="READ COMMITTED")
    # Ephemeral schema: recreate tables without enforcing FK DDL (clean columns).
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS uae_journal_lines CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS uae_purchase_invoices CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS uae_journal_entries CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS uae_vendors CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS uae_accounts CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS ap_companies CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS accounting_periods CASCADE"))
        for table in (
            ApCompany.__table__,
            UAEAccount.__table__,
            UAEJournalEntry.__table__,
            UAEJournalLine.__table__,
            UAEVendor.__table__,
            UAEPurchaseInvoice.__table__,
            AccountingPeriod.__table__,
        ):
            conn.execute(
                CreateTable(
                    table,
                    if_not_exists=True,
                    include_foreign_key_constraints=[],
                )
            )
    yield engine
    engine.dispose()


@pytest.fixture
def pg_pi(pg_engine):
    Session = sessionmaker(bind=pg_engine, autoflush=False, autocommit=False)
    tenant_id = "ws-pg"
    company_id = str(uuid.uuid4())
    invoice_number = f"PG-{uuid.uuid4().hex[:8]}"
    vendor_id = str(uuid.uuid4())
    pi_id = str(uuid.uuid4())
    # Core inserts avoid ORM flush FK-sort against incomplete metadata.
    with pg_engine.begin() as conn:
        conn.execute(
            insert(ApCompany.__table__).values(
                id=company_id,
                tenant_id=tenant_id,
                name="PG Co",
                slug=f"pg-{company_id[:8]}",
            )
        )
        conn.execute(
            insert(UAEVendor.__table__).values(
                id=vendor_id,
                tenant_id=tenant_id,
                workspace_id=tenant_id,
                name="PG Vendor",
            )
        )
        conn.execute(
            insert(UAEPurchaseInvoice.__table__).values(
                id=pi_id,
                tenant_id=tenant_id,
                workspace_id=tenant_id,
                company_id=company_id,
                invoice_number=invoice_number,
                vendor_id=vendor_id,
                invoice_date=date.today(),
                due_date=date.today(),
                subtotal=Decimal("1000"),
                vat_amount=Decimal("0"),
                total_amount=Decimal("1000"),
                outstanding=Decimal("1000"),
                status="posted",
            )
        )
    return {
        "Session": Session,
        "tenant_id": tenant_id,
        "company_id": company_id,
        "invoice_number": invoice_number,
        "pi_id": pi_id,
    }


def test_postgres_for_update_blocks_until_first_commits(pg_pi):
    """Independent sessions: second FOR UPDATE waits; sees first session's outstanding update."""
    Session = pg_pi["Session"]
    tenant_id = pg_pi["tenant_id"]
    company_id = pg_pi["company_id"]
    invoice_number = pg_pi["invoice_number"]

    order: list[str] = []
    second_saw: dict[str, float] = {}
    errors: list[BaseException] = []
    gate = threading.Event()

    def first():
        db = Session()
        try:
            pi = settle._lock_purchase_invoice(
                db,
                tenant_id=tenant_id,
                company_id=company_id,
                invoice_number=invoice_number,
            )
            order.append("first_locked")
            gate.set()
            time.sleep(0.2)
            pi.outstanding = Decimal("400")
            db.add(pi)
            db.commit()
            order.append("first_committed")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
            db.rollback()
        finally:
            db.close()

    def second():
        try:
            assert gate.wait(timeout=5)
            db = Session()
            try:
                # Statement timeout so a hang fails the test instead of blocking forever.
                try:
                    db.execute(text("SET LOCAL lock_timeout = '5000ms'"))
                except Exception:
                    pass
                pi = settle._lock_purchase_invoice(
                    db,
                    tenant_id=tenant_id,
                    company_id=company_id,
                    invoice_number=invoice_number,
                )
                order.append("second_locked")
                second_saw["outstanding"] = float(pi.outstanding)
                db.rollback()
            finally:
                db.close()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=first)
    t2 = threading.Thread(target=second)
    t1.start()
    t2.start()
    t1.join(timeout=20)
    t2.join(timeout=20)

    assert not errors, f"session errors: {errors}"
    assert order.index("first_locked") < order.index("second_locked")
    assert order.index("first_committed") < order.index("second_locked")
    assert second_saw["outstanding"] == 400.0


def test_postgres_settle_same_key_one_outstanding_reduction(pg_pi, monkeypatch):
    """Real FOR UPDATE + settle path: one create, outstanding reduced once."""
    Session = pg_pi["Session"]
    tenant_id = pg_pi["tenant_id"]
    company_id = pg_pi["company_id"]
    invoice_number = pg_pi["invoice_number"]
    pi_id = pg_pi["pi_id"]
    invoice_id = f"inv-{uuid.uuid4()}"

    inv = {
        "id": invoice_id,
        "invoice_number": invoice_number,
        "company_id": company_id,
        "total_amount": 1000.0,
        "workspace_id": tenant_id,
        "status": "Approved",
        "je_posted": True,
    }
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "fetch_company_workspace_id", lambda _cid: tenant_id)
    # Recognition JE gate — isolate FOR UPDATE / outstanding concurrency under test.
    monkeypatch.setattr(settle, "assert_invoice_ready_to_settle", lambda *_a, **_k: "rec-je-pg")

    state: dict = {"je": None, "creates": 0}
    create_lock = threading.Lock()

    def find_je(db, **_k):
        return state["je"]

    def fake_create(**kwargs):
        with create_lock:
            state["creates"] += 1
            time.sleep(0.05)
            je = SimpleNamespace(
                id=f"je-{state['creates']}",
                entry_number=f"JE-{state['creates']}",
                reference=kwargs.get("reference"),
                source=settle.SETTLEMENT_JE_SOURCE,
                status="posted",
                lines=[SimpleNamespace(account_code="3001", debit=1000.0, credit=0)],
            )
            state["je"] = je
            return je

    monkeypatch.setattr(settle, "_find_settlement_je", find_je)
    monkeypatch.setattr(settle, "create_journal_entry", fake_create)

    results: list[dict] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker():
        db = Session()
        try:
            barrier.wait(timeout=10)
            out = settle.settle_ap_invoice(
                db,
                tenant_id=tenant_id,
                company_id=company_id,
                invoice_id=invoice_id,
                amount=None,
                idempotency_key="pg-same-key",
            )
            results.append(out)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
            db.rollback()
        finally:
            db.close()

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    assert not errors, f"workers failed: {errors}"
    assert len(results) == 2
    assert state["creates"] == 1
    assert sum(1 for r in results if r.get("duplicate")) == 1
    assert sum(1 for r in results if not r.get("duplicate")) == 1

    verify = Session()
    try:
        pi = verify.query(UAEPurchaseInvoice).filter(UAEPurchaseInvoice.id == pi_id).one()
        assert float(pi.outstanding) == 0.0
    finally:
        verify.close()


def test_postgres_persisted_settlement_je_exactly_one(pg_pi, monkeypatch):
    """Concurrent settle with REAL journal persistence + lookup — one JE row in Postgres.

    Does not mock ``_find_settlement_je`` or ``create_journal_entry``. Only external
    Supabase/company lookups are stubbed; recognition JE is a real posted AP_INVOICE row.
    """
    Session = pg_pi["Session"]
    tenant_id = pg_pi["tenant_id"]
    company_id = pg_pi["company_id"]
    invoice_number = pg_pi["invoice_number"]
    pi_id = pg_pi["pi_id"]
    invoice_id = f"inv-{uuid.uuid4()}"
    idem_key = "pg-persisted-same-key"
    expected_ref = f"{invoice_id}|{idem_key}"

    # Prove production symbols are wired (not replaced by this test).
    assert settle.create_journal_entry is real_create_journal_entry
    assert settle._find_settlement_je.__module__ == "app.services.ap_settlement_service"

    inv = {
        "id": invoice_id,
        "invoice_number": invoice_number,
        "company_id": company_id,
        "total_amount": 1000.0,
        "workspace_id": tenant_id,
        "status": "Approved",
        "approval_status": "approved",
        "je_posted": True,
    }
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "fetch_company_workspace_id", lambda _cid: tenant_id)

    # Real recognition JE required by assert_invoice_ready_to_settle (not mocked).
    setup = Session()
    recognition_id = None
    try:
        recognition = real_create_journal_entry(
            tenant_id=tenant_id,
            entry_date=date.today(),
            description=f"AP recognition {invoice_number}",
            lines=[
                {
                    "account_code": "5000",
                    "account_name": "Expense",
                    "debit": 1000.0,
                    "credit": 0.0,
                },
                {
                    "account_code": "3001",
                    "account_name": "Trade Payables",
                    "debit": 0.0,
                    "credit": 1000.0,
                },
            ],
            reference=invoice_id,
            source="AP_INVOICE",
            company_id=company_id,
            db=setup,
            auto_post=True,
            initial_status="posted",
            commit=True,
        )
        recognition_id = recognition.id
    finally:
        setup.close()

    results: list[dict] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker():
        db = Session()
        try:
            barrier.wait(timeout=10)
            out = settle.settle_ap_invoice(
                db,
                tenant_id=tenant_id,
                company_id=company_id,
                invoice_id=invoice_id,
                amount=None,
                idempotency_key=idem_key,
            )
            results.append(out)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
            db.rollback()
        finally:
            db.close()

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    t2.start()
    t1.join(timeout=45)
    t2.join(timeout=45)

    assert not errors, f"workers failed: {errors}"
    assert len(results) == 2
    assert sum(1 for r in results if r.get("duplicate")) == 1
    assert sum(1 for r in results if not r.get("duplicate")) == 1
    je_ids = {r.get("journal_entry_id") for r in results}
    assert len(je_ids) == 1

    verify = Session()
    try:
        settle_jes = (
            verify.query(UAEJournalEntry)
            .options(joinedload(UAEJournalEntry.lines))
            .filter(
                UAEJournalEntry.tenant_id == tenant_id,
                UAEJournalEntry.company_id == company_id,
                UAEJournalEntry.source == settle.SETTLEMENT_JE_SOURCE,
                UAEJournalEntry.reference == expected_ref,
                UAEJournalEntry.status == "posted",
            )
            .all()
        )
        assert len(settle_jes) == 1, f"expected 1 persisted settlement JE, got {len(settle_jes)}"
        je = settle_jes[0]
        assert je.id == next(iter(je_ids))
        assert (je.source or "") == settle.SETTLEMENT_JE_SOURCE
        assert (je.reference or "") == expected_ref
        assert invoice_id in (je.reference or "")

        # Exactly one Dr 3001 settlement line amount.
        payable_debits = [
            float(ln.debit or 0)
            for ln in (je.lines or [])
            if (ln.account_code or "") == "3001"
        ]
        assert len(payable_debits) == 1
        assert payable_debits[0] == 1000.0

        pi = verify.query(UAEPurchaseInvoice).filter(UAEPurchaseInvoice.id == pi_id).one()
        assert float(pi.outstanding) == 0.0

        # No extra settlement rows for this invoice under any key.
        all_settle = (
            verify.query(UAEJournalEntry)
            .filter(
                UAEJournalEntry.tenant_id == tenant_id,
                UAEJournalEntry.source == settle.SETTLEMENT_JE_SOURCE,
                UAEJournalEntry.reference.like(f"{invoice_id}|%"),
                UAEJournalEntry.status == "posted",
            )
            .count()
        )
        assert all_settle == 1
    finally:
        # Cleanup temporary test records.
        try:
            verify.execute(
                text(
                    "DELETE FROM uae_journal_lines WHERE journal_entry_id IN "
                    "(SELECT id FROM uae_journal_entries WHERE reference LIKE :pref OR id = :rid)"
                ),
                {"pref": f"{invoice_id}|%", "rid": recognition_id},
            )
            verify.execute(
                text(
                    "DELETE FROM uae_journal_entries WHERE reference LIKE :pref OR id = :rid"
                ),
                {"pref": f"{invoice_id}|%", "rid": recognition_id},
            )
            verify.execute(
                text("DELETE FROM uae_purchase_invoices WHERE id = :pid"),
                {"pid": pi_id},
            )
            verify.commit()
        except Exception:
            verify.rollback()
        verify.close()
