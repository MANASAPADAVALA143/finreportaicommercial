"""PPKG NAV API under /api/ppkg. Every row is reached through a fund of the caller's workspace;
anything else is reported as not found."""

from __future__ import annotations

import io
import uuid
from dataclasses import asdict

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.users import User
from app.models.workspace import WorkspaceMember
from app.ppkg import schemas as s
from app.ppkg import nav_rollforward, pre_fee_nav, tb_accounts, tb_approvals
from app.ppkg import workflow
from app.ppkg.auth import Ctx, membership, nav_member
from app.ppkg.fund_analytics import compute_fund_overview
from app.ppkg.models import (
    AuditLog, Client, DocumentCategory, ExceptionSeverity, ExceptionStatus, Fund, MemberRole,
    NavApproval, NavDocument, NavDocumentAccessLog, NavMappedValue, NavOutputGeneration, NavPeriod,
    NavProcessingStageRecord, NavRejectionReason, NavReview, NavTask, NavTaskAssignment,
    NavTaskComment, NavTaskStatus, NavTaskStatusHistory, NavValidationException, PpkgRole,
    TbMappingDecision,
    ReviewOutcome,
)
from app.ppkg.output import generate_output
from app.ppkg.processing import run_processing
from app.ppkg.storage import nav_document_storage

router = APIRouter(prefix="/api/ppkg", tags=["ppkg"])

SENIOR = (PpkgRole.MANAGER, PpkgRole.PARTNER)
MAX_UPLOAD = 25 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ---- scoping -------------------------------------------------------------

def _scoped(ctx: Ctx, model, *joins):
    """SELECT model restricted to the caller's workspace."""
    stmt = select(model)
    for target, on in joins:
        stmt = stmt.join(target, on)
    return stmt.where(Fund.workspace_id == ctx.workspace_id)


def _funds(ctx):
    return select(Fund).where(Fund.workspace_id == ctx.workspace_id)


def _periods(ctx):
    return _scoped(ctx, NavPeriod, (Fund, NavPeriod.fund_id == Fund.id))


def _tasks(ctx):
    return _scoped(ctx, NavTask, (Fund, NavTask.fund_id == Fund.id))


def _of_task(ctx, model):
    return _scoped(ctx, model, (NavTask, model.nav_task_id == NavTask.id), (Fund, NavTask.fund_id == Fund.id))


def _one(ctx: Ctx, stmt, model, id_, what: str, lock: bool = False):
    stmt = stmt.where(model.id == str(id_))
    if lock:
        stmt = stmt.with_for_update(of=model)
    row = ctx.db.execute(stmt).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, f"{what} not found")
    return row


def _task(ctx, id_, lock=False) -> NavTask:
    return _one(ctx, _tasks(ctx), NavTask, id_, "NAV task", lock)


def _all(ctx, stmt, limit: int = 500):
    return list(ctx.db.execute(stmt.limit(limit)).scalars())


def _save(ctx: Ctx, row, action: str, entity: str, conflict: str = "Already exists"):
    ctx.db.add(row)
    try:
        ctx.db.flush()
        workflow.audit(ctx.db, ctx.workspace_id, ctx.user_id, action, entity, row.id)
        ctx.db.commit()
    except IntegrityError:
        ctx.db.rollback()
        raise HTTPException(409, conflict) from None
    ctx.db.refresh(row)
    return row


def _require_nav_user(ctx: Ctx, user_id) -> None:
    if user_id and not ctx.db.query(MemberRole).filter_by(
            workspace_id=ctx.workspace_id, user_id=str(user_id)).first():
        raise HTTPException(422, "That user has no PPKG role in this workspace")


def _data(body) -> dict:
    return {k: str(v) if isinstance(v, uuid.UUID) else v
            for k, v in body.model_dump(exclude_unset=True).items()}


# ---- members -------------------------------------------------------------

@router.get("/me", response_model=s.Me)
def me(ctx: Ctx = Depends(membership)):
    return s.Me(user_id=ctx.user_id, role=ctx.role, is_owner=ctx.workspace_role == "owner")


@router.get("/members/candidates", response_model=list[s.Person])
def candidates(ctx: Ctx = Depends(membership)):
    if ctx.workspace_role != "owner":
        raise HTTPException(403, "Only the workspace owner can assign PPKG roles")
    ids = [str(m.user_id) for m in ctx.db.query(WorkspaceMember).filter_by(workspace_id=ctx.workspace_id)]
    return [s.Person(user_id=str(u.id), name=u.name, email=u.email)
            for u in ctx.db.query(User).filter(User.id.in_(ids)).order_by(User.name)]

@router.get("/members", response_model=list[s.MemberOut])
def list_members(ctx: Ctx = Depends(membership)):
    if ctx.workspace_role != "owner" and ctx.role is None:
        raise HTTPException(403, "No access to PPKG")
    rows = _all(ctx, select(MemberRole).where(MemberRole.workspace_id == ctx.workspace_id))
    users = {str(u.id): u for u in ctx.db.query(User).filter(User.id.in_([str(r.user_id) for r in rows]))}
    return [s.MemberOut(user_id=str(r.user_id), role=r.role,
                        name=getattr(users.get(str(r.user_id)), "name", ""),
                        email=getattr(users.get(str(r.user_id)), "email", "")) for r in rows]


@router.put("/members", response_model=s.MemberOut)
def set_member(body: s.MemberIn, ctx: Ctx = Depends(membership)):
    if ctx.workspace_role != "owner":
        raise HTTPException(403, "Only the workspace owner can assign PPKG roles")
    target = str(body.user_id)
    user = ctx.db.get(User, target)
    if not user or not ctx.db.query(WorkspaceMember).filter_by(
            workspace_id=ctx.workspace_id, user_id=target).first():
        raise HTTPException(422, "That user is not a member of this workspace")
    row = ctx.db.query(MemberRole).filter_by(workspace_id=ctx.workspace_id, user_id=target).first()
    if row is None:
        row = MemberRole(workspace_id=ctx.workspace_id, user_id=target, role=body.role)
    row.role = body.role
    return _save(ctx, row, f"ROLE_SET_{body.role.value}", "member")


# ---- clients, funds, periods ---------------------------------------------

@router.get("/clients", response_model=list[s.ClientOut])
def list_clients(ctx: Ctx = Depends(nav_member)):
    return _all(ctx, select(Client).where(Client.workspace_id == ctx.workspace_id))


@router.post("/clients", response_model=s.ClientOut, status_code=201)
def create_client(body: s.ClientIn, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    return _save(ctx, Client(workspace_id=ctx.workspace_id, **_data(body)), "CLIENT_CREATED", "client")


def _check_fund_refs(ctx: Ctx, data: dict) -> None:
    if data.get("client_id"):
        _one(ctx, select(Client).where(Client.workspace_id == ctx.workspace_id), Client,
             data["client_id"], "Client")
    _require_nav_user(ctx, data.get("assigned_manager_user_id"))


@router.get("/funds", response_model=list[s.FundOut])
def list_funds(ctx: Ctx = Depends(nav_member)):
    return _all(ctx, _funds(ctx).order_by(Fund.name))


@router.post("/funds", response_model=s.FundOut, status_code=201)
def create_fund(body: s.FundIn, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    data = _data(body)
    _check_fund_refs(ctx, data)
    return _save(ctx, Fund(workspace_id=ctx.workspace_id, **data), "FUND_CREATED", "fund",
                 "A fund with this code already exists")


@router.get("/funds/{fund_id}", response_model=s.FundOut)
def get_fund(fund_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    return _one(ctx, _funds(ctx), Fund, fund_id, "Fund")


@router.patch("/funds/{fund_id}", response_model=s.FundOut)
def update_fund(fund_id: uuid.UUID, body: s.FundPatch, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    fund = _one(ctx, _funds(ctx), Fund, fund_id, "Fund")
    data = _data(body)
    if any(data.get(k, "x") is None for k in ("name", "base_currency", "is_active")):
        raise HTTPException(422, "name, base_currency and is_active cannot be empty")
    _check_fund_refs(ctx, data)
    for key, value in data.items():
        setattr(fund, key, value)
    return _save(ctx, fund, "FUND_UPDATED", "fund")


@router.get("/nav-periods", response_model=list[s.PeriodOut])
def list_periods(ctx: Ctx = Depends(nav_member)):
    return _all(ctx, _periods(ctx).order_by(NavPeriod.period_end_date.desc()))


@router.post("/nav-periods", response_model=s.PeriodOut, status_code=201)
def create_period(body: s.PeriodIn, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    _one(ctx, _funds(ctx), Fund, body.fund_id, "Fund")
    if body.period_end_date < body.period_start_date:
        raise HTTPException(422, "Period ends before it starts")
    return _save(ctx, NavPeriod(**_data(body)), "PERIOD_CREATED", "nav_period",
                 "This fund already has a period ending on that date")


@router.get("/nav-periods/{period_id}", response_model=s.PeriodOut)
def get_period(period_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    return _one(ctx, _periods(ctx), NavPeriod, period_id, "NAV period")


# ---- tasks ---------------------------------------------------------------

@router.get("/nav-tasks", response_model=list[s.TaskOut])
def list_tasks(ctx: Ctx = Depends(nav_member)):
    return _all(ctx, _tasks(ctx).order_by(NavTask.created_at.desc()))


@router.post("/nav-tasks", response_model=s.TaskOut, status_code=201)
def create_task(body: s.TaskIn, ctx: Ctx = Depends(nav_member)):
    fund = _one(ctx, _funds(ctx), Fund, body.fund_id, "Fund")
    period = _one(ctx, _periods(ctx), NavPeriod, body.nav_period_id, "NAV period")
    if period.fund_id != fund.id:
        raise HTTPException(422, "That period belongs to a different fund")
    return _save(ctx, NavTask(**_data(body)), "TASK_CREATED", "nav_task")


@router.get("/nav-tasks/{task_id}", response_model=s.TaskOut)
def get_task(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    return _task(ctx, task_id)


# Review outcomes drive UNDER_REVIEW / APPROVED / REJECTED; they cannot be set by hand.
MANUAL_TRANSITIONS = {
    (NavTaskStatus.NOT_STARTED, NavTaskStatus.IN_PROGRESS),
    (NavTaskStatus.IN_PROGRESS, NavTaskStatus.SUBMITTED),
    (NavTaskStatus.REJECTED, NavTaskStatus.IN_PROGRESS),
    (NavTaskStatus.APPROVED, NavTaskStatus.COMPLETED),
}


@router.patch("/nav-tasks/{task_id}/status", response_model=s.TaskOut)
def set_task_status(task_id: uuid.UUID, body: s.StatusIn, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id, lock=True)
    if (task.status, body.to_status) not in MANUAL_TRANSITIONS:
        raise HTTPException(409, f"Cannot move a task from {task.status.value} to {body.to_status.value}")
    if body.to_status == NavTaskStatus.SUBMITTED:
        current = workflow.require_processed(ctx.db, task.id)
        errors = ctx.db.execute(_of_task(ctx, NavValidationException).where(
            NavValidationException.nav_task_id == task.id,
            NavValidationException.severity == ExceptionSeverity.ERROR,
            NavValidationException.status == ExceptionStatus.OPEN)).scalars().first()
        if errors:
            raise HTTPException(409, "Resolve the open errors before submitting for review")
        task = _task(ctx, task_id, lock=True)
        workflow.audit(ctx.db, ctx.workspace_id, ctx.user_id, "SUBMITTED", "nav_task", task.id,
                       {"document_fingerprint": current})
    if body.to_status == NavTaskStatus.COMPLETED:
        ctx.require(*SENIOR)
        if not workflow.approval_state(ctx.db, task.id, workflow.fingerprint(ctx.db, task.id))[1]:
            raise HTTPException(409, "The current documents have no partner approval")
        task = _task(ctx, task_id, lock=True)
    workflow.set_status(ctx.db, task, body.to_status, ctx.user_id, body.note)
    return _save(ctx, task, f"STATUS_{body.to_status.value}", "nav_task")


@router.get("/nav-tasks/{task_id}/status-history", response_model=list[s.HistoryOut])
def status_history(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id)
    return _all(ctx, select(NavTaskStatusHistory).where(NavTaskStatusHistory.nav_task_id == task.id)
                .order_by(NavTaskStatusHistory.created_at))


@router.get("/nav-tasks/{task_id}/comments", response_model=list[s.CommentOut])
def list_comments(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id)
    return _all(ctx, select(NavTaskComment).where(NavTaskComment.nav_task_id == task.id)
                .order_by(NavTaskComment.created_at))


@router.post("/nav-tasks/{task_id}/comments", response_model=s.CommentOut, status_code=201)
def add_comment(task_id: uuid.UUID, body: s.CommentIn, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id)
    return _save(ctx, NavTaskComment(nav_task_id=task.id, user_id=ctx.user_id, comment=body.comment),
                 "COMMENT_ADDED", "nav_task_comment")


@router.get("/nav-tasks/{task_id}/assignments", response_model=list[s.AssignmentOut])
def list_assignments(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id)
    return _all(ctx, select(NavTaskAssignment).where(NavTaskAssignment.nav_task_id == task.id))


@router.post("/nav-tasks/{task_id}/assignments", response_model=s.AssignmentOut, status_code=201)
def add_assignment(task_id: uuid.UUID, body: s.AssignmentIn, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    task = _task(ctx, task_id)
    _require_nav_user(ctx, body.user_id)
    return _save(ctx, NavTaskAssignment(nav_task_id=task.id, user_id=str(body.user_id)),
                 "ASSIGNED", "nav_task_assignment", "Already assigned")


# ---- documents -----------------------------------------------------------

@router.get("/documents", response_model=list[s.DocumentOut])
def list_documents(ctx: Ctx = Depends(nav_member)):
    return _all(ctx, _of_task(ctx, NavDocument))


@router.post("/documents/upload", response_model=s.DocumentOut, status_code=201)
def upload(nav_task_id: uuid.UUID = Form(...), category: DocumentCategory = Form(...),
           file: UploadFile = File(...), ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, nav_task_id, lock=True)
    name = (file.filename or "")[:512]
    if not name.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(400, "Only .xlsx/.xlsm files are supported.")
    content = file.file.read(MAX_UPLOAD + 1)
    if not content:
        raise HTTPException(400, "Uploaded file is empty.")
    if len(content) > MAX_UPLOAD:
        raise HTTPException(400, "File exceeds the 25 MB limit.")
    if not content.startswith(b"PK"):
        raise HTTPException(400, "That file is not an Excel workbook.")
    return workflow.upload_document(ctx.db, task=task, category=category, user_id=ctx.user_id,
                                    filename=name, content_type=XLSX, content=content)


@router.get("/documents/{document_id}", response_model=s.DocumentOut)
def get_document(document_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    return _one(ctx, _of_task(ctx, NavDocument), NavDocument, document_id, "Document")


def _file(key: str, filename: str) -> StreamingResponse:
    try:
        content = nav_document_storage.read(key)
    except FileNotFoundError:
        raise HTTPException(404, "Stored file not found") from None
    safe = "".join(c if c.isascii() and (c.isalnum() or c in " ._-") else "_" for c in filename)
    return StreamingResponse(io.BytesIO(content), media_type=XLSX,
                             headers={"Content-Disposition": f'attachment; filename="{safe}"'})


@router.get("/documents/{document_id}/download")
def download_document(document_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    document = _one(ctx, _of_task(ctx, NavDocument), NavDocument, document_id, "Document")
    if not document.versions:
        raise HTTPException(404, "Document has no file")
    latest = workflow.latest_version(document)
    key, filename = latest.storage_key, latest.original_filename
    ctx.db.add(NavDocumentAccessLog(nav_document_id=document.id, user_id=ctx.user_id, action="DOWNLOAD"))
    ctx.db.commit()
    return _file(key, filename)


# ---- processing ----------------------------------------------------------

@router.post("/nav-tasks/{task_id}/process")
def process(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id, lock=True)
    if task.status not in (NavTaskStatus.NOT_STARTED, NavTaskStatus.IN_PROGRESS, NavTaskStatus.REJECTED):
        raise HTTPException(409, f"A {task.status.value} task cannot be reprocessed")
    workflow.require_supported(task)
    workflow.audit(ctx.db, ctx.workspace_id, ctx.user_id, "PROCESSED", "nav_task", task.id)
    return run_processing(ctx.db, task.id, ctx.workspace_id)


@router.get("/nav-tasks/{task_id}/processing-stages", response_model=list[s.StageOut])
def stages(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id)
    return _all(ctx, select(NavProcessingStageRecord).where(NavProcessingStageRecord.nav_task_id == task.id))


@router.get("/nav-tasks/{task_id}/tb-comparison")
def tb_comparison(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    """Latest Trial Balance against the version before it (or the previous-period TB), by account."""
    task = _task(ctx, task_id)
    documents = workflow.documents_by_category(ctx.db, task.id)
    current = documents.get(DocumentCategory.CURRENT_TRIAL_BALANCE)
    versions = sorted(current.versions, key=lambda v: v.version_number) if current else []
    previous_document = documents.get(DocumentCategory.PREVIOUS_TRIAL_BALANCE)
    previous = versions[-2] if len(versions) > 1 else (
        workflow.latest_version(previous_document) if previous_document else None)
    if not versions or previous is None:
        return {"previous": None, "current": None, "rows": []}
    try:
        rows = tb_accounts.compare(tb_accounts.parse(nav_document_storage.read(previous.storage_key)),
                                   tb_accounts.parse(nav_document_storage.read(versions[-1].storage_key)))
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(422, f"Could not compare the Trial Balance files: {exc}") from exc
    return {"previous": previous.original_filename, "current": versions[-1].original_filename, "rows": rows}


@router.get("/nav-tasks/{task_id}/pre-fee-selection")
def pre_fee_selection(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    """Which Pre-fee NAV row is used for each investor and series, with its source row."""
    task = _task(ctx, task_id)
    document = workflow.documents_by_category(ctx.db, task.id).get(DocumentCategory.PRE_FEE_NAV)
    if document is None:
        return {"filename": None, "lines": []}
    version = workflow.latest_version(document)
    try:
        chosen = pre_fee_nav.select_latest(nav_document_storage.read(version.storage_key),
                                           task.nav_period.period_start_date, task.nav_period.period_end_date)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(422, f"Could not read the Pre-fee NAV: {exc}") from exc
    return {"filename": version.original_filename, "sheet": chosen.sheet, "lines": [
        {"investor_code": x.investor_code, "series_code": x.series_code, "isin": x.isin, "date": x.date,
         "row": x.row, "status": x.status, "aum": x.values.get("AUM / GAV"),
         "gav_per_unit": x.values.get("GAV Per Unit"), "nav": x.values.get("Net Asset Value")}
        for x in chosen.lines]}


@router.get("/nav-tasks/{task_id}/roll-forward")
def nav_roll_forward(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    """Pre-fee NAV from the opening file and this period's movements, against the registrar's figure."""
    task = _task(ctx, task_id)
    documents = workflow.documents_by_category(ctx.db, task.id)
    needed = {DocumentCategory.PREVIOUS_POST_FEE_NAV: "Opening NAV (previous period)",
              DocumentCategory.CURRENT_TRIAL_BALANCE: "Trial Balance",
              DocumentCategory.PRE_FEE_NAV: "Pre-fee NAV"}
    missing = [label for category, label in needed.items() if category not in documents]
    if missing:
        return {"status": "NOT_READY", "problems": [f"{label} not uploaded." for label in missing]}
    values = _all(ctx, select(NavMappedValue).where(NavMappedValue.nav_task_id == task.id))
    unrealised = {v.field_key: v for v in values if v.field_key in ("unrealised_gain_equity", "unrealised_gain_mf")}
    closing = None
    if len(unrealised) == 2 and all(v.raw_value is not None and v.status.value == "EXTRACTED"
                                    for v in unrealised.values()):
        closing = sum(float(v.raw_value) * v.sign for v in unrealised.values())
    try:
        files = [nav_document_storage.read(workflow.latest_version(documents[c]).storage_key) for c in needed]
        return nav_rollforward.roll_forward(
            *files, closing, tb_approvals.master_for(ctx.db, ctx.workspace_id),
            task.nav_period.period_start_date, task.nav_period.period_end_date)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(422, f"Could not roll the NAV forward: {exc}") from exc


@router.get("/nav-tasks/{task_id}/mapped-values", response_model=list[s.MappedOut])
def mapped_values(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id)
    return _all(ctx, select(NavMappedValue).where(NavMappedValue.nav_task_id == task.id))


@router.get("/nav-tasks/{task_id}/fund-overview")
def fund_overview(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    return asdict(compute_fund_overview(ctx.db, _task(ctx, task_id).id))


@router.get("/nav-tasks/{task_id}/validation-exceptions", response_model=list[s.ExceptionOut])
def task_exceptions(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id)
    return _all(ctx, _of_task(ctx, NavValidationException)
                .where(NavValidationException.nav_task_id == task.id)
                .order_by(NavValidationException.severity, NavValidationException.created_at))


@router.get("/validation-exceptions", response_model=list[s.ExceptionOut])
def all_exceptions(limit: int = 20, open_only: bool = True, ctx: Ctx = Depends(nav_member)):
    stmt = _of_task(ctx, NavValidationException).order_by(NavValidationException.created_at.desc())
    if open_only:
        stmt = stmt.where(NavValidationException.status == ExceptionStatus.OPEN)
    return _all(ctx, stmt, max(1, min(limit, 500)))


@router.patch("/validation-exceptions/{exception_id}", response_model=s.ExceptionOut)
def resolve_exception(exception_id: uuid.UUID, body: s.ExceptionPatch, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    row = _one(ctx, _of_task(ctx, NavValidationException), NavValidationException, exception_id, "Exception")
    if body.status == ExceptionStatus.RESOLVED and not (body.resolution_comment or "").strip():
        raise HTTPException(422, "Explain how the exception was resolved")
    row.status = body.status
    row.resolution_comment = body.resolution_comment
    return _save(ctx, row, f"EXCEPTION_{body.status.value}", "nav_exception")


# ---- review and approval -------------------------------------------------

def _reviews(ctx):
    return _of_task(ctx, NavReview)


@router.get("/nav-reviews", response_model=list[s.ReviewOut])
def list_reviews(ctx: Ctx = Depends(nav_member)):
    return _all(ctx, _reviews(ctx).order_by(NavReview.created_at.desc()))


@router.get("/nav-reviews/{review_id}", response_model=s.ReviewOut)
def get_review(review_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    return _one(ctx, _reviews(ctx), NavReview, review_id, "NAV review")


@router.post("/nav-reviews", response_model=s.ReviewOut, status_code=201)
def start_review(body: s.ReviewIn, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    task_id = _task(ctx, body.nav_task_id).id
    current = workflow.require_processed(ctx.db, task_id)
    task = _task(ctx, task_id, lock=True)
    if task.status != NavTaskStatus.SUBMITTED:
        raise HTTPException(409, "The task has not been submitted for review")
    if ctx.user_id in workflow.uploader_ids(ctx.db, task_id):
        raise HTTPException(403, "You uploaded these documents; someone else must review them")
    task = _task(ctx, task_id, lock=True)
    workflow.set_status(ctx.db, task, NavTaskStatus.UNDER_REVIEW, ctx.user_id)
    return _save(ctx, NavReview(nav_task_id=task.id, reviewer_user_id=ctx.user_id, notes=body.notes,
                                document_fingerprint=current), "REVIEW_STARTED", "nav_review")


@router.patch("/nav-reviews/{review_id}", response_model=s.ReviewOut)
def decide_review(review_id: uuid.UUID, body: s.ReviewDecision, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    review = _one(ctx, _reviews(ctx), NavReview, review_id, "NAV review")
    task_id, rid = review.nav_task_id, review.id
    current = workflow.fingerprint(ctx.db, task_id)
    task = _task(ctx, task_id, lock=True)
    review = _one(ctx, _reviews(ctx), NavReview, rid, "NAV review")
    if str(review.reviewer_user_id) != ctx.user_id:
        raise HTTPException(403, "Only the assigned reviewer can decide this review")
    if review.outcome != ReviewOutcome.PENDING or task.status != NavTaskStatus.UNDER_REVIEW \
            or review.document_fingerprint != current:
        raise HTTPException(409, "This review is closed, or the documents changed after it started")
    if body.outcome == ReviewOutcome.PENDING:
        raise HTTPException(422, "Choose APPROVED or REJECTED")
    review.outcome = body.outcome
    review.notes = body.notes if body.notes is not None else review.notes
    # An approved review stays UNDER_REVIEW until the partner approves.
    if body.outcome == ReviewOutcome.REJECTED:
        workflow.set_status(ctx.db, task, NavTaskStatus.REJECTED, ctx.user_id, body.notes)
    return _save(ctx, review, f"REVIEW_{body.outcome.value}", "nav_review")


@router.get("/nav-approvals", response_model=list[s.ApprovalOut])
def list_approvals(ctx: Ctx = Depends(nav_member)):
    return _all(ctx, _scoped(ctx, NavApproval, (NavReview, NavApproval.nav_review_id == NavReview.id),
                             (NavTask, NavReview.nav_task_id == NavTask.id), (Fund, NavTask.fund_id == Fund.id)))


@router.post("/nav-approvals", response_model=s.ApprovalOut, status_code=201)
def approve(body: s.ApprovalIn, ctx: Ctx = Depends(nav_member)):
    ctx.require(PpkgRole.PARTNER)
    review = _one(ctx, _reviews(ctx), NavReview, body.nav_review_id, "NAV review")
    task_id, rid = review.nav_task_id, review.id
    current = workflow.fingerprint(ctx.db, task_id)
    task = _task(ctx, task_id, lock=True)
    latest, existing = workflow.approval_state(ctx.db, task_id, current)
    if latest is None or latest.id != rid or task.status != NavTaskStatus.UNDER_REVIEW:
        raise HTTPException(409, "Only an approved review of the current documents can be approved")
    if existing:
        raise HTTPException(409, "Already approved")
    if str(latest.reviewer_user_id) == ctx.user_id:
        raise HTTPException(403, "You reviewed this; a different partner must approve it")
    if ctx.user_id in workflow.uploader_ids(ctx.db, task_id):
        raise HTTPException(403, "You uploaded these documents; someone else must approve them")
    pending = tb_approvals.unapproved(tb_approvals.master_for(ctx.db, ctx.workspace_id))
    if pending:
        raise HTTPException(409, f"{len(pending)} TB account mappings are not approved yet. "
                                 "Approve them under TB mappings first.")
    task = _task(ctx, task_id, lock=True)
    workflow.set_status(ctx.db, task, NavTaskStatus.APPROVED, ctx.user_id)
    return _save(ctx, NavApproval(nav_review_id=rid, approver_user_id=ctx.user_id, notes=body.notes),
                 "PARTNER_APPROVED", "nav_approval")


@router.get("/tb-mappings")
def tb_mappings(ctx: Ctx = Depends(nav_member)):
    return tb_approvals.master_for(ctx.db, ctx.workspace_id)


@router.post("/tb-mappings/decisions")
def decide_tb_mappings(body: s.TbDecisionIn, ctx: Ctx = Depends(nav_member)):
    """Only accounts that have a NAV line can be decided; a rejection needs a reason."""
    ctx.require(PpkgRole.PARTNER)
    note = (body.note or "").strip() or None
    if body.decision == "REJECTED" and not note:
        raise HTTPException(422, "Give a reason for rejecting a mapping.")
    master = tb_approvals.master_for(ctx.db, ctx.workspace_id)
    mapped = {a["account"]: a for a in master["accounts"] if a["field_key"]}
    for item in body.items:
        entry = mapped.get(item.account)
        if entry is None or entry["signature"] != item.signature:
            raise HTTPException(409, f"The mapping for account {item.account} has changed or does not exist. "
                                     "Reload and review it again.")
    for item in body.items:
        ctx.db.add(TbMappingDecision(
            workspace_id=ctx.workspace_id, account=item.account, signature=item.signature,
            master_version=master["version"], decision=body.decision, note=note, decided_by_user_id=ctx.user_id))
        workflow.audit(ctx.db, ctx.workspace_id, ctx.user_id, f"TB_MAPPING_{body.decision}", "tb_mapping", None,
                       {"account": item.account, "master_version": master["version"], "note": note})
    ctx.db.commit()
    return tb_approvals.master_for(ctx.db, ctx.workspace_id)


@router.get("/nav-rejection-reasons", response_model=list[s.ReasonOut])
def list_reasons(ctx: Ctx = Depends(nav_member)):
    return _all(ctx, _scoped(ctx, NavRejectionReason,
                             (NavReview, NavRejectionReason.nav_review_id == NavReview.id),
                             (NavTask, NavReview.nav_task_id == NavTask.id), (Fund, NavTask.fund_id == Fund.id)))


@router.post("/nav-rejection-reasons", response_model=s.ReasonOut, status_code=201)
def add_reason(body: s.ReasonIn, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    review = _one(ctx, _reviews(ctx), NavReview, body.nav_review_id, "NAV review")
    if str(review.reviewer_user_id) != ctx.user_id or review.outcome != ReviewOutcome.REJECTED:
        raise HTTPException(409, "Reasons can only be added by the reviewer to a rejected review")
    return _save(ctx, NavRejectionReason(nav_review_id=review.id, reason=body.reason),
                 "REJECTION_REASON", "nav_rejection_reason")


# ---- output and history --------------------------------------------------

def _outputs(ctx, rows) -> list[s.OutputOut]:
    current: dict[str, str] = {}
    data = [(s.OutputOut.model_validate(r), r.nav_task_id, r.document_fingerprint) for r in rows]
    for out, task_id, mark in data:
        if task_id not in current:
            current[task_id] = workflow.fingerprint(ctx.db, task_id)
        out.is_current = current[task_id] == mark
    return [out for out, _, _ in data]


@router.post("/nav-tasks/{task_id}/generate-output", response_model=s.OutputOut, status_code=201)
def generate(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    return generate_output(ctx.db, _task(ctx, task_id), ctx.user_id)


@router.get("/nav-tasks/{task_id}/output-generations", response_model=list[s.OutputOut])
def task_outputs(task_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    task = _task(ctx, task_id)
    return _outputs(ctx, _all(ctx, _of_task(ctx, NavOutputGeneration)
                              .where(NavOutputGeneration.nav_task_id == task.id)
                              .order_by(NavOutputGeneration.created_at.desc())))


@router.get("/output-generations", response_model=list[s.OutputOut])
def all_outputs(limit: int = 20, ctx: Ctx = Depends(nav_member)):
    return _outputs(ctx, _all(ctx, _of_task(ctx, NavOutputGeneration)
                              .order_by(NavOutputGeneration.created_at.desc()), max(1, min(limit, 500))))


@router.get("/output-generations/{output_id}/download")
def download_output(output_id: uuid.UUID, ctx: Ctx = Depends(nav_member)):
    record = _one(ctx, _of_task(ctx, NavOutputGeneration), NavOutputGeneration, output_id, "Output")
    key, filename = record.storage_key, record.filename
    workflow.audit(ctx.db, ctx.workspace_id, ctx.user_id, "OUTPUT_DOWNLOADED", "nav_output", record.id)
    ctx.db.commit()
    return _file(key, filename)


@router.get("/audit-logs", response_model=list[s.AuditOut])
def audit_logs(limit: int = 100, ctx: Ctx = Depends(nav_member)):
    ctx.require(*SENIOR)
    return _all(ctx, select(AuditLog).where(AuditLog.workspace_id == ctx.workspace_id)
                .order_by(AuditLog.created_at.desc()), max(1, min(limit, 500)))
