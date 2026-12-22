"""PPKG NAV: access, isolation, approval rules and output, on a throwaway PostgreSQL.

    docker run -d --name finreport-ppkg-test -p 127.0.0.1:55437:5432 \
        -e POSTGRES_PASSWORD=ppkg -e POSTGRES_DB=ppkg_test postgres:16
    DATABASE_URL=postgresql+psycopg2://postgres:ppkg@127.0.0.1:55437/ppkg_test \
        python -m pytest tests/test_ppkg_nav.py

The `ppkg` schema is rebuilt through the real migration. The workbooks are synthetic: this
does NOT verify PPKG's mapping or formulas against their actual files.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

import pytest

URL = os.getenv("DATABASE_URL", "")
if not URL.endswith("@127.0.0.1:55437/ppkg_test"):
    pytest.skip("needs the throwaway PPKG test database", allow_module_level=True)

import openpyxl
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import Base, SessionLocal, engine
from app.models.users import Company, RbacUser, UserRole
from app.models.workspace import Workspace, WorkspaceMember, WorkspaceRole
from app.ppkg import tb_accounts
from app.ppkg.routes import router
from app.services.auth_service import create_access_token

BACKEND = Path(__file__).resolve().parents[1]
TB, DPR, PRE = "CURRENT_TRIAL_BALANCE", "DPR_HOLDINGS", "PRE_FEE_NAV"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _alembic(*args):
    subprocess.run([sys.executable, "-m", "alembic", "-c", "ppkg_migrations/alembic.ini", *args],
                   cwd=BACKEND, check=True, capture_output=True,
                   env={**os.environ, "PPKG_MIGRATION_DATABASE_URL": URL})


@pytest.fixture(scope="module", autouse=True)
def schema():
    Base.metadata.create_all(engine, tables=[Company.__table__, RbacUser.__table__,
                                             Workspace.__table__, WorkspaceMember.__table__])
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ppkg CASCADE"))
    _alembic("upgrade", "head")
    yield


app = FastAPI()
app.include_router(router)
client = TestClient(app)


def _xlsx(cells: dict, sheet: str = "Sheet1") -> bytes:
    wb = openpyxl.Workbook()
    wb.active.title = sheet
    for ref, value in cells.items():
        wb.active[ref] = value
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def tb_file(dividend=100, extra=None):
    """Every account of the mapping master, one per row from row 2; `extra` overrides cells."""
    cells = {"A1": "Account No.", "B1": "Fund Accounting Type", "E1": "Account Name", "K1": "Closing Balance"}
    for r, a in enumerate(tb_accounts.load_master()["accounts"], start=2):
        cells.update({f"A{r}": a["account"], f"B{r}": a["type"], f"E{r}": a["name"],
                      f"K{r}": dividend if a["account"] == "310600" else 10, f"L{r}": a["side"] or "Dr"})
    return _xlsx({**cells, **(extra or {})})


def dpr_file():
    return _xlsx({"A1": "Item Name", "B1": "Item Code", "C1": "Qty", "W43": 5, "W46": 7})


def pre_file():
    return _xlsx({"A1": "Date", "B1": "Investor Code", "C1": "Series Code", "D1": "Series ISIN",
                  "E1": "Net Asset Value", "F1": "Performance Fee",
                  "A2": datetime(2026, 11, 30), "B2": "X", "C2": "S1", "D2": "ISIN1", "E2": 1, "F2": 2})


class World:
    """One workspace with an owner and PPKG employee / manager / two partners."""

    def __init__(self):
        db = SessionLocal()
        company = Company(id=str(uuid.uuid4()), name="STAGING-PPKG")
        ws = Workspace(id=str(uuid.uuid4()), name="STAGING-PPKG", legal_entity_name="STAGING-PPKG")
        db.add_all([company, ws])
        db.flush()
        self.ws = ws.id
        self.ids, self.tokens = {}, {}
        for name, ws_role in [("owner", WorkspaceRole.owner), ("employee", WorkspaceRole.accountant),
                              ("manager", WorkspaceRole.accountant), ("partner", WorkspaceRole.accountant),
                              ("partner2", WorkspaceRole.accountant), ("finance", WorkspaceRole.finance_manager)]:
            user = RbacUser(id=str(uuid.uuid4()), company_id=company.id, name=name, password_hash="x",
                            email=f"{name}-{uuid.uuid4().hex[:8]}@example.com", role=UserRole.accountant)
            db.add(user)
            db.flush()
            db.add(WorkspaceMember(id=str(uuid.uuid4()), workspace_id=ws.id, user_id=user.id, role=ws_role))
            self.ids[name] = str(user.id)
            self.tokens[name] = create_access_token(str(user.id), "accountant", company.id)
        db.commit()
        db.close()
        for who, role in [("employee", "EMPLOYEE"), ("manager", "MANAGER"),
                          ("partner", "PARTNER"), ("partner2", "PARTNER")]:
            self.call("owner", "put", "/members", json={"user_id": self.ids[who], "role": role}, expect=200)
        self.decide()   # approval tests start from approved mappings

    def call(self, who, method, path, expect=None, ws=None, **kw):
        headers = {"Authorization": f"Bearer {self.tokens[who]}", "X-Workspace-ID": ws or self.ws}
        response = client.request(method.upper(), f"/api/ppkg{path}", headers=headers, **kw)
        if expect is not None:
            assert response.status_code == expect, f"{method} {path}: {response.status_code} {response.text}"
        return response

    def task(self, code="9BARK"):
        fund = self.call("manager", "post", "/funds", json={"name": "Fund", "code": code}, expect=201).json()
        period = self.call("manager", "post", "/nav-periods", expect=201, json={
            "fund_id": fund["id"], "period_start_date": "2026-11-01", "period_end_date": "2026-11-30"}).json()
        return self.call("employee", "post", "/nav-tasks", expect=201, json={
            "fund_id": fund["id"], "nav_period_id": period["id"], "title": "November NAV"}).json()["id"]

    def decide(self, decision="APPROVED", who="partner", accounts=None, note=None, expect=200):
        entries = self.call("partner", "get", "/tb-mappings", expect=200).json()["accounts"]
        items = [{"account": a["account"], "signature": a["signature"]} for a in entries
                 if a["field_key"] and (accounts is None or a["account"] in accounts)]
        return self.call(who, "post", "/tb-mappings/decisions", expect=expect,
                         json={"items": items, "decision": decision, "note": note})

    def upload(self, task, category, content, who="employee", expect=201):
        return self.call(who, "post", "/documents/upload", expect=expect,
                         data={"nav_task_id": task, "category": category},
                         files={"file": ("in.xlsx", content, XLSX)})

    def upload_all(self, task):
        for category, content in [(TB, tb_file()), (DPR, dpr_file()), (PRE, pre_file())]:
            self.upload(task, category, content)

    def status(self, task):
        return self.call("employee", "get", f"/nav-tasks/{task}", expect=200).json()["status"]

    def submit(self, task):
        self.call("employee", "post", f"/nav-tasks/{task}/process", expect=200)
        self.call("employee", "patch", f"/nav-tasks/{task}/status", json={"to_status": "SUBMITTED"}, expect=200)

    def review(self, task, outcome="APPROVED"):
        rid = self.call("manager", "post", "/nav-reviews", json={"nav_task_id": task}, expect=201).json()["id"]
        self.call("manager", "patch", f"/nav-reviews/{rid}", json={"outcome": outcome}, expect=200)
        return rid


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("PPKG_STORAGE_DIR", str(tmp_path / "files"))
    w = World()
    reference = openpyxl.Workbook()
    tb = reference.active
    tb.title = "Nov26 TB"
    for r, a in enumerate(reversed(tb_accounts.load_master()["accounts"]), start=7):
        tb[f"A{r}"], tb[f"K{r}"] = a["account"], 555555   # reference holds accounts in another order
    tb["Z99"], tb["M1"] = "STALE-REFERENCE-VALUE", "=K26*2"
    reference.create_sheet("Nov26 DPR")
    reference.create_sheet("Nov26 Pre fee NAV")
    path = tmp_path / "reference.xlsx"
    reference.save(path)
    monkeypatch.setenv("PPKG_REFERENCE_WORKBOOK_PATH", str(path))
    monkeypatch.setenv("PPKG_REFERENCE_WORKSPACE_ID", w.ws)
    return w


def test_access_needs_sign_in_membership_and_ppkg_role(world):
    assert client.get("/api/ppkg/funds", headers={"X-Workspace-ID": world.ws}).status_code == 401
    world.call("finance", "get", "/funds", expect=403)          # member without PPKG role
    world.call("owner", "get", "/funds", expect=403)            # owner assigns roles, gets no data by that
    world.call("manager", "put", "/members", json={"user_id": world.ids["finance"], "role": "PARTNER"}, expect=403)
    world.call("employee", "post", "/funds", json={"name": "F", "code": "X"}, expect=403)


def test_workspaces_are_isolated(world):
    task = world.task()
    world.upload(task, TB, tb_file())
    doc = world.call("employee", "get", "/documents", expect=200).json()[0]["id"]
    fund = world.call("employee", "get", "/funds", expect=200).json()[0]["id"]
    other = World()
    other.call("partner", "get", "/funds", ws=world.ws, expect=403)
    assert other.call("partner", "get", "/funds", expect=200).json() == []
    assert other.call("partner", "get", "/documents", expect=200).json() == []
    for path in (f"/nav-tasks/{task}", f"/funds/{fund}", f"/documents/{doc}", f"/documents/{doc}/download",
                 f"/nav-tasks/{task}/mapped-values"):
        other.call("partner", "get", path, expect=404)
    other.call("partner", "post", f"/nav-tasks/{task}/process", expect=404)
    other.upload(task, TB, tb_file(), who="partner", expect=404)
    other.call("manager", "post", "/nav-periods", expect=404, json={
        "fund_id": fund, "period_start_date": "2026-12-01", "period_end_date": "2026-12-31"})
    world.call("manager", "post", f"/nav-tasks/{task}/assignments", json={"user_id": other.ids["employee"]},
               expect=422)


def test_review_and_approval_rules(world):
    task = world.task()
    world.upload_all(task)
    world.call("employee", "patch", f"/nav-tasks/{task}/status", json={"to_status": "SUBMITTED"}, expect=409)
    world.submit(task)
    for to in ("APPROVED", "COMPLETED"):
        world.call("manager", "patch", f"/nav-tasks/{task}/status", json={"to_status": to}, expect=409)
    world.call("employee", "post", "/nav-reviews", json={"nav_task_id": task}, expect=403)
    rid = world.call("manager", "post", "/nav-reviews", json={"nav_task_id": task}, expect=201).json()["id"]
    world.call("partner", "post", "/nav-approvals", json={"nav_review_id": rid}, expect=409)   # not yet approved
    world.call("employee", "patch", f"/nav-reviews/{rid}", json={"outcome": "APPROVED"}, expect=403)
    world.call("partner", "patch", f"/nav-reviews/{rid}", json={"outcome": "APPROVED"}, expect=403)
    world.call("manager", "patch", f"/nav-reviews/{rid}", json={"outcome": "APPROVED"}, expect=200)
    world.call("manager", "post", "/nav-approvals", json={"nav_review_id": rid}, expect=403)
    approval = world.call("partner", "post", "/nav-approvals", expect=201,
                          json={"nav_review_id": rid, "approver_user_id": world.ids["employee"]}).json()
    assert approval["approver_user_id"] == world.ids["partner"]   # identity comes from the sign-in
    assert world.status(task) == "APPROVED"
    world.call("partner2", "post", "/nav-approvals", json={"nav_review_id": rid}, expect=409)
    world.call("manager", "patch", f"/nav-tasks/{task}/status", json={"to_status": "COMPLETED"}, expect=200)
    world.upload(task, TB, tb_file(), expect=409)


def test_nobody_reviews_their_own_upload(world):
    task = world.task()
    for category, content in [(TB, tb_file()), (DPR, dpr_file()), (PRE, pre_file())]:
        world.upload(task, category, content, who="manager")
    world.submit(task)
    world.call("manager", "post", "/nav-reviews", json={"nav_task_id": task}, expect=403)


def test_rejection_reopens_the_task(world):
    task = world.task()
    world.upload_all(task)
    world.submit(task)
    rid = world.review(task, "REJECTED")
    assert world.status(task) == "REJECTED"
    world.call("manager", "post", "/nav-rejection-reasons", json={"nav_review_id": rid, "reason": "TB wrong"},
               expect=201)
    world.call("partner", "post", "/nav-approvals", json={"nav_review_id": rid}, expect=409)
    world.call(
        "employee", "patch", f"/nav-tasks/{task}/status", json={"to_status": "IN_PROGRESS"}, expect=200)


def test_processing_maps_cells_and_blocks_submission_on_errors(world):
    task = world.task()
    world.upload(task, TB, tb_file())
    world.call("employee", "post", f"/nav-tasks/{task}/process", expect=200)
    world.call("employee", "patch", f"/nav-tasks/{task}/status", json={"to_status": "SUBMITTED"}, expect=409)
    values = {v["field_key"]: v for v in
              world.call("employee", "get", f"/nav-tasks/{task}/mapped-values", expect=200).json()}
    assert values["dividend"]["raw_value"] == "100.0"
    assert values["unrealised_gain_mf"]["status"] == "NOT_CALCULATED"
    world.call("employee", "get", f"/nav-tasks/{task}/fund-overview", expect=200)
    other_fund = world.task(code="OTHER")
    world.call("employee", "post", f"/nav-tasks/{other_fund}/process", expect=409)


def _workbook(world, output_id):
    content = world.call("employee", "get", f"/output-generations/{output_id}/download", expect=200).content
    return openpyxl.load_workbook(io.BytesIO(content))


def test_output_needs_all_inputs_and_drops_reference_figures(world):
    task = world.task()
    world.upload(task, TB, tb_file(extra={"C3": "=1+1"}))
    world.call("employee", "post", f"/nav-tasks/{task}/process", expect=200)
    world.call("employee", "post", f"/nav-tasks/{task}/generate-output", expect=409)   # inputs missing
    world.upload(task, DPR, dpr_file())
    world.upload(task, PRE, pre_file())
    world.call("employee", "post", f"/nav-tasks/{task}/generate-output", expect=409)   # not reprocessed
    world.call("employee", "post", f"/nav-tasks/{task}/process", expect=200)
    out = world.call("employee", "post", f"/nav-tasks/{task}/generate-output", expect=201).json()
    assert out["status"] == "DRAFT" and "DRAFT" in out["filename"]
    tb = _workbook(world, out["id"])["Nov26 TB"]
    by_account = {str(tb[f"A{r}"].value): tb[f"K{r}"].value for r in range(7, 43)}
    assert by_account["310600"] == 100          # written to that account's reference row
    assert by_account["400700"] == 10 and 555555 not in by_account.values()
    assert tb["Z99"].value is None              # old reference figure is gone
    assert tb["M1"].value == "=K26*2"           # reference formula kept


def test_approval_does_not_survive_a_reupload(world):
    task = world.task()
    world.upload_all(task)
    world.submit(task)
    rid = world.review(task)
    world.call("partner", "post", "/nav-approvals", json={"nav_review_id": rid}, expect=201)
    approved = world.call("employee", "post", f"/nav-tasks/{task}/generate-output", expect=201).json()
    assert approved["status"] == "APPROVED" and approved["is_current"]

    world.upload(task, TB, tb_file(dividend=999))
    assert world.status(task) == "IN_PROGRESS"
    world.call("partner2", "post", "/nav-approvals", json={"nav_review_id": rid}, expect=409)
    world.call("employee", "post", f"/nav-tasks/{task}/process", expect=200)
    fresh = world.call("employee", "post", f"/nav-tasks/{task}/generate-output", expect=201).json()
    assert fresh["status"] == "DRAFT"
    old = [o for o in world.call("employee", "get", f"/nav-tasks/{task}/output-generations", expect=200).json()
           if o["id"] == approved["id"]][0]
    assert not old["is_current"]


def test_reference_workbook_is_bound_to_one_workspace(world, monkeypatch):
    task = world.task()
    world.upload_all(task)
    world.call("employee", "post", f"/nav-tasks/{task}/process", expect=200)
    monkeypatch.setenv("PPKG_REFERENCE_WORKSPACE_ID", str(uuid.uuid4()))
    world.call("employee", "post", f"/nav-tasks/{task}/generate-output", expect=409)


def test_audit_trail_records_the_signed_in_user(world):
    task = world.task()
    world.upload(task, TB, tb_file())
    rows = world.call("manager", "get", "/audit-logs", expect=200).json()
    upload = [r for r in rows if r["action"] == "DOCUMENT_UPLOADED"][0]
    assert upload["user_id"] == world.ids["employee"]
    world.call("employee", "get", "/audit-logs", expect=403)


def test_migration_downgrades_cleanly():
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")


def test_me_and_member_names(world):
    assert world.call("owner", "get", "/me", expect=200).json() == {
        "user_id": world.ids["owner"], "role": None, "is_owner": True}
    people = world.call("owner", "get", "/members/candidates", expect=200).json()
    assert {p["name"] for p in people} >= {"employee", "partner", "finance"}
    world.call("manager", "get", "/members/candidates", expect=403)
    names = {m["name"] for m in world.call("employee", "get", "/members", expect=200).json()}
    assert names == {"employee", "manager", "partner", "partner2"}


def test_tb_mappings_need_partner_approval(world):
    task = world.task()
    world.upload_all(task)
    world.submit(task)
    world.decide("REJECTED", note="start again")
    rid = world.call("manager", "post", "/nav-reviews", json={"nav_task_id": task}, expect=201).json()["id"]
    world.call("manager", "patch", f"/nav-reviews/{rid}", json={"outcome": "APPROVED"}, expect=200)
    world.call("partner", "post", "/nav-approvals", json={"nav_review_id": rid}, expect=409)
    world.decide(who="manager", expect=403)
    world.decide("REJECTED", accounts=["310600"], expect=422)   # no reason given
    world.decide()
    world.call("partner", "post", "/nav-approvals", json={"nav_review_id": rid}, expect=201)
    statuses = {a["approval_status"] for a in
                world.call("employee", "get", "/tb-mappings", expect=200).json()["accounts"] if a["field_key"]}
    assert statuses == {"APPROVED"}
    logs = world.call("manager", "get", "/audit-logs?limit=300", expect=200).json()
    assert {"TB_MAPPING_APPROVED", "TB_MAPPING_REJECTED"} <= {x["action"] for x in logs}


def test_rejected_mapping_is_not_used(world):
    world.decide("REJECTED", accounts=["310600"], note="wrong line")
    task = world.task()
    world.upload_all(task)
    world.call("employee", "post", f"/nav-tasks/{task}/process", expect=200)
    values = {v["field_key"]: v for v in
              world.call("employee", "get", f"/nav-tasks/{task}/mapped-values", expect=200).json()}
    assert values["dividend"]["status"] == "PENDING_VALIDATION" and values["dividend"]["raw_value"] is None


def test_pre_fee_selection_shows_the_source_row(world):
    task = world.task()
    world.upload_all(task)
    body = world.call("employee", "get", f"/nav-tasks/{task}/pre-fee-selection", expect=200).json()
    assert [(x["row"], x["nav"], x["status"]) for x in body["lines"]] == [(2, 1, "SELECTED")]


def test_roll_forward_waits_for_its_inputs(world):
    task = world.task()
    body = world.call("employee", "get", f"/nav-tasks/{task}/roll-forward", expect=200).json()
    assert body["status"] == "NOT_READY" and len(body["problems"]) == 3
