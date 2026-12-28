"""Simultaneous AP payments on real PostgreSQL (55434 only).

Uses the real payment and settlement services from parallel connections. It only adds rows for its own synthetic
company: no table is created, dropped or emptied, so it is safe beside other staging work. The older
test_ap_slice1_pg_concurrency.py drops tables and still needs a disposable database.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from tests._staging_pg import SessionFactory
from tests.test_staging_phase1_acceptance import ap_bill, approved_run, db, gl_net, make_run, sb, sc, settlement_count  # noqa: F401
from app.models.ap_payment_run import ApPaymentRun
from app.models.uae_ap import UAEPurchaseInvoice
from app.services import ap_payment_run_service as runs
from app.services.ap_settlement_service import settle_ap_invoice


def together(n, work):
    """Run work(session, i) n times at the same moment, each on its own connection. Returns results or exceptions."""
    gate = threading.Barrier(n)

    def one(i):
        s = SessionFactory()
        try:
            s.execute(text("SET lock_timeout = '20s'"))
            s.commit()
            gate.wait(10)
            return work(s, i)
        except Exception as exc:  # noqa: BLE001 - compared by the test
            s.rollback()
            return exc
        finally:
            s.close()
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(one, range(n)))


def owed(db, pi):
    db.expire_all()
    return float(db.get(UAEPurchaseInvoice, pi).outstanding)


def errors(out):
    return [e for e in out if isinstance(e, Exception)]


@pytest.mark.parametrize("round_", range(3))
def test_c01_executing_one_run_from_four_places_pays_each_invoice_once(db, sc, sb, round_):
    (a, pa), (b, pb) = ap_bill(db, sc, sb, 1050.0), ap_bill(db, sc, sb, 2100.0)
    ids, rid = (pa.id, pb.id), approved_run(db, sc, [a, b]).id
    out = together(4, lambda s, _i: runs.execute_run(s, s.get(ApPaymentRun, rid)).status)
    assert settlement_count(db, sc) == 2, out
    assert gl_net(db, sc, "3001") == 0.0 and gl_net(db, sc, "1002") == -3150.0
    assert [owed(db, i) for i in ids] == [0.0, 0.0]
    assert db.get(ApPaymentRun, rid).status == "executed"
    assert len(errors(out)) < 4 and all(isinstance(e, ValueError) for e in errors(out)), out


def test_c02_one_invoice_cannot_enter_two_runs_created_together(db, sc, sb):
    iid, _ = ap_bill(db, sc, sb, 1050.0)
    out = together(5, lambda s, i: make_run(s, sc, [iid], by=f"maker{i}@test.invalid").run_number)
    db.rollback()
    assert db.query(ApPaymentRun).filter_by(company_id=sc.company).count() == 1, out
    assert len(errors(out)) == 4 and all("already in open payment run" in str(e) for e in errors(out)), out


def test_c03_runs_created_together_get_different_numbers(db, sc, sb):
    ids = [ap_bill(db, sc, sb, 105.0 * n)[0] for n in range(1, 6)]
    out = together(5, lambda s, i: make_run(s, sc, [ids[i]]).run_number)
    assert not errors(out) and len(set(out)) == 5, out


@pytest.mark.parametrize("round_", range(3))
def test_c04_repeating_one_payment_request_posts_one_settlement(db, sc, sb, round_):
    iid, pi = ap_bill(db, sc, sb, 1050.0)
    pid = pi.id
    out = together(5, lambda s, _i: settle_ap_invoice(s, tenant_id=sc.tenant, company_id=sc.company, invoice_id=iid, idempotency_key="same")["ok"])
    assert settlement_count(db, sc) == 1 and gl_net(db, sc, "3001") == 0.0 and owed(db, pid) == 0.0, out
    assert not errors(out), out


@pytest.mark.parametrize("round_", range(3))
def test_c05_different_payments_together_can_never_exceed_what_is_owed(db, sc, sb, round_):
    iid, pi = ap_bill(db, sc, sb, 1050.0)
    pid = pi.id
    out = together(5, lambda s, i: settle_ap_invoice(s, tenant_id=sc.tenant, company_id=sc.company, invoice_id=iid, amount=400.0, idempotency_key=f"part-{i}")["ok"])
    left = owed(db, pid)
    paid = -gl_net(db, sc, "1002")
    assert left >= 0 and round(left + paid, 2) == 1050.0 and gl_net(db, sc, "3001") == -left, out
    assert settlement_count(db, sc) == len(out) - len(errors(out)), out


def test_c06_a_settlement_waits_for_the_lock_instead_of_reading_an_old_balance(db, sc, sb):
    iid, pi = ap_bill(db, sc, sb, 1050.0)
    pid = pi.id
    holder = SessionFactory()
    row = holder.query(UAEPurchaseInvoice).filter_by(id=pid).with_for_update().one()
    with ThreadPoolExecutor(1) as pool:
        def pay():
            s = SessionFactory()
            try:
                return settle_ap_invoice(s, tenant_id=sc.tenant, company_id=sc.company, invoice_id=iid, amount=1050.0, idempotency_key="late")
            finally:
                s.close()
        waiting = pool.submit(pay)
        time.sleep(1.0)
        assert not waiting.done()
        row.outstanding = 100  # another payment has just been taken
        holder.commit()
        holder.close()
        with pytest.raises(Exception, match="(?i)exceed|outstanding"):
            waiting.result(20)
    assert owed(db, pid) == 100.0 and settlement_count(db, sc) == 0


def test_c07_two_runs_for_different_invoices_execute_side_by_side(db, sc, sb):
    rids = [approved_run(db, sc, [ap_bill(db, sc, sb, t)[0]]).id for t in (1050.0, 2100.0, 525.0)]
    out = together(3, lambda s, i: runs.execute_run(s, s.get(ApPaymentRun, rids[i])).status)
    assert out == ["executed"] * 3
    assert settlement_count(db, sc) == 3 and gl_net(db, sc, "1002") == -3675.0
