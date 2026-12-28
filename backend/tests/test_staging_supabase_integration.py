"""AP invoice store through the real supabase client and a real Supabase data API, with the ledger on 55434.

Needs SUPABASE_TEST_URL and SUPABASE_TEST_SERVICE_KEY; skipped without them. Two targets:
  * the throwaway local stack (scripts/local_supabase_test_stack.py up): proves the client calls, column types,
    constraints and row counts against this repository's schema files;
  * an isolated hosted test project: also proves that project's own schema and settings. Its host name must be
    repeated in SUPABASE_TEST_CONFIRM_HOST. The live project is always refused.
Everything created is synthetic and removed afterwards.
"""
from __future__ import annotations

import os
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import httpx
import pytest
from postgrest.exceptions import APIError

URL, KEY = os.getenv("SUPABASE_TEST_URL", "").rstrip("/"), os.getenv("SUPABASE_TEST_SERVICE_KEY", "")
pytestmark = pytest.mark.skipif(not (URL and KEY), reason="Set SUPABASE_TEST_URL and SUPABASE_TEST_SERVICE_KEY to test the real invoice store")
LIVE_PROJECT = "ftlycgfgbboxapxhlpad"

from tests._staging_pg import TODAY, new_scope  # noqa: E402
from tests.test_staging_agent_framework import calls, enable, go, pending, play, tool  # noqa: E402
from tests.test_staging_phase1_acceptance import FakeSupabase, ap_bill, approved_run, db, gl_net, make_run, settlement_count  # noqa: E402,F401
from app.services import ap_payment_run_service as runs  # noqa: E402
from app.services.agent_framework.providers import MockProvider  # noqa: E402


class _Proxy(BaseHTTPRequestHandler):
    """A bare PostgREST has no /rest/v1 prefix; the hosted gateway adds it. Nothing else is changed."""

    def _go(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        r = httpx.request(self.command, URL + self.path.removeprefix("/rest/v1"), content=body, timeout=30,
                          headers={k: v for k, v in self.headers.items() if k.lower() not in ("host", "content-length", "accept-encoding")})
        self.send_response(r.status_code)
        for k, v in r.headers.items():
            if k.lower() not in ("content-length", "transfer-encoding", "content-encoding", "connection"):
                self.send_header(k, v)
        self.send_header("content-length", str(len(r.content)))
        self.end_headers()
        self.wfile.write(r.content)

    do_GET = do_POST = do_PATCH = do_DELETE = _go

    def log_message(self, *_a): pass


@pytest.fixture(scope="module")
def client():
    from supabase import create_client

    host = urlparse(URL).hostname or ""
    if LIVE_PROJECT in URL or LIVE_PROJECT in KEY:
        pytest.fail("This is the live Supabase project. Use an isolated test project")
    server = None
    base = URL
    if host in ("127.0.0.1", "localhost"):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Proxy)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
    elif os.getenv("SUPABASE_TEST_CONFIRM_HOST", "") != host:
        pytest.fail(f"Set SUPABASE_TEST_CONFIRM_HOST={host} to confirm that this is an isolated test project")
    yield create_client(base, KEY)
    if server:
        server.shutdown()


class Store(FakeSupabase):
    """Lets the shared helpers write through the real client instead of memory."""

    def __init__(self, client):
        super().__init__()
        self.client, outer = client, self

        class Rows(list):
            def append(self, row):
                """Leaves out columns this project's invoices table does not have."""
                row = dict(row)
                while True:
                    try:
                        outer.client.table("invoices").insert(row).execute()
                        return
                    except APIError as exc:
                        if exc.code != "PGRST204":
                            raise
                        del row[re.search(r"'(\w+)' column", exc.message).group(1)]

        self.tables = {"invoices": Rows()}

    def table(self, name): return self.client.table(name)

    def invoice(self, iid): return self.client.table("invoices").select("*").eq("id", iid).single().execute().data


@pytest.fixture
def store(client, monkeypatch):
    s = Store(client)
    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: client)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    s.companies = []
    yield s
    for cid in s.companies:
        client.table("invoices").delete().eq("company_id", cid).execute()
        client.table("companies").delete().eq("id", cid).execute()


def company(db, store, monkeypatch):
    """The live store uses UUID company ids, so this scope does too."""
    from tests import _staging_pg

    cid = str(uuid.uuid4())
    plain = _staging_pg.Scope

    class UuidScope(plain):
        def __init__(self):
            super().__init__()
            self.company = cid

    with monkeypatch.context() as m:
        m.setattr(_staging_pg, "Scope", UuidScope)
        sc = new_scope(db, with_ap=True)
    store.client.table("companies").insert({"id": cid, "name": f"STAGING {cid[:8]}", "slug": f"staging-{cid}", "workspace_id": sc.tenant}).execute()
    store.companies.append(cid)
    return sc


@pytest.fixture
def sc(db, store, monkeypatch):
    return company(db, store, monkeypatch)


def test_s01_payment_run_reads_and_updates_the_real_store(db, sc, store):
    a, pa = ap_bill(db, sc, store, 1050.0)
    b, _ = ap_bill(db, sc, store, 2100.55)
    assert {r["id"] for r in runs.list_eligible_invoices(db, workspace_id=sc.tenant, company_id=sc.company)} == {a, b}
    run = approved_run(db, sc, [a, b])
    assert float(run.total_gross_aed) == 3150.55
    runs.execute_run(db, run)
    assert run.status == "executed" and gl_net(db, sc, "3001") == 0.0
    assert {store.invoice(i)["payment_status"] for i in (a, b)} == {"paid"}


def test_s02_other_workspace_changes_nothing(db, sc, store):
    a, _ = ap_bill(db, sc, store)
    for scope in ({"workspace_id": "OTHER"}, {"company_id": str(uuid.uuid4())}):
        with pytest.raises(runs.SupabaseSyncUpdateError):
            runs._mark_invoice_payment_status(invoice_id=a, payload={"payment_status": "paid"},
                                              **{"company_id": sc.company, "workspace_id": sc.tenant, **scope})
    assert store.invoice(a)["payment_status"] == "unpaid"
    with pytest.raises(ValueError, match="WORKSPACE_MISMATCH"):
        runs.create_payment_run(db, workspace_id="OTHER", company_id=sc.company, invoice_ids=[a], created_by="x")


def test_s03_outage_leaves_the_run_pending_and_retry_does_not_pay_twice(db, sc, store, monkeypatch):
    a, _ = ap_bill(db, sc, store)
    run = approved_run(db, sc, [a])
    with monkeypatch.context() as m:
        m.setattr(runs, "_mark_invoice_payment_status", lambda **_k: (_ for _ in ()).throw(RuntimeError("connection reset")))
        runs.execute_run(db, run)
    assert run.status == "executed_sync_pending" and store.invoice(a)["payment_status"] != "paid"
    runs.retry_supabase_sync(db, run)
    assert run.status == "executed" and settlement_count(db, sc) == 1 and store.invoice(a)["payment_status"] == "paid"


def test_s04_missing_invoice_is_not_an_error(store):
    from app.services.gulftax_sync_service import _fetch_invoice
    assert _fetch_invoice(str(uuid.uuid4())) is None


def test_s05_ap_agent_reads_the_real_store_and_stays_in_its_company(db, sc, store, monkeypatch):
    a, pi = ap_bill(db, sc, store, 1050.0)
    ap_bill(db, sc, store, 525.0)
    store.tables["invoices"].append({k: v for k, v in store.invoice(a).items() if k not in ("id", "created_at", "updated_at")}
                                    | {"id": str(uuid.uuid4()), "invoice_number": f"{pi.invoice_number} "})
    other = company(db, store, monkeypatch)
    _, theirs = ap_bill(db, other, store, 7777.0)
    found = tool(db, sc, "find_ap_exceptions")
    assert found["invoices_checked"] == 3 and [e["type"] for e in found["exceptions"]] == ["duplicate_invoice"]
    enable(db, sc, "ap_intelligence")
    play(monkeypatch, MockProvider())
    ex = go(db, sc, "ap_intelligence")
    assert ex.status == "completed" and not [c.output_summary for c in calls(db, ex) if c.outcome != "ok"]
    assert [a.action_type for a in pending(db, sc)] == ["create_draft_payment_run"]
    assert theirs.invoice_number not in str([c.output_summary for c in calls(db, ex)])


def test_s06_more_than_one_page_of_invoices_is_read_completely(db, sc, store):
    from app.services.ai_close.ap_agent import fetch_ap

    rows = [{"id": str(uuid.uuid4()), "invoice_number": f"BULK-{sc.company[:8]}-{n}", "vendor_name": "STAGING Bulk", "total_amount": 1,
             "invoice_date": str(TODAY), "due_date": str(TODAY), "payment_status": "paid", "status": "Paid", "company_id": sc.company} for n in range(1010)]
    store.client.table("invoices").insert(rows).execute()
    last, _ = ap_bill(db, sc, store, 1050.0)
    assert len(fetch_ap(sc.company)["invoices"]) == 1011
    assert [r["id"] for r in runs.list_eligible_invoices(db, workspace_id=sc.tenant, company_id=sc.company)] == [last]
    assert make_run(db, sc, [last]).total_invoices == 1
