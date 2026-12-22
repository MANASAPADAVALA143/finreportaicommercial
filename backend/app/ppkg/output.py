"""NAV output workbook (ported from PPKG's nav_output_generator).

A copy of PPKG's approved reference workbook keeps its structure and formulas; the three
input sheets take the uploaded data; Excel recalculates on open. Nothing is computed here.

Changes from PPKG: all three inputs are required; old values in the input sheets are cleared
so the reference month's figures cannot leak into the output; approval status is tied to the
exact document versions.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from datetime import datetime, timezone

import openpyxl
from fastapi import HTTPException
from openpyxl.cell.cell import MergedCell
from openpyxl.styles import Font
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ppkg import workflow
from app.ppkg.models import (
    DocumentCategory,
    ExceptionStatus,
    NavOutputGeneration,
    NavTask,
    NavValidationException,
    OutputStatus,
)
from app.ppkg.storage import make_storage_key, nav_document_storage, uses_supabase

TEMPLATE_SHEET_BY_CATEGORY = {
    DocumentCategory.CURRENT_TRIAL_BALANCE: "Nov26 TB",
    DocumentCategory.DPR_HOLDINGS: "Nov26 DPR",
    DocumentCategory.PRE_FEE_NAV: "Nov26 Pre fee NAV",
}


def _reference_workbook(workspace_id: str) -> bytes:
    """The reference workbook holds one client's investor registers: one workspace only."""
    path = os.getenv("PPKG_REFERENCE_WORKBOOK_PATH", "")
    if not path:
        raise HTTPException(503, "The NAV reference workbook is not configured.")
    if workspace_id != os.getenv("PPKG_REFERENCE_WORKSPACE_ID", ""):
        raise HTTPException(409, "No approved NAV reference workbook exists for this workspace.")
    # With Supabase storage the setting is the object's path in the bucket.
    try:
        return nav_document_storage.read(path) if uses_supabase() else Path(path).read_bytes()
    except FileNotFoundError:
        raise HTTPException(503, "The NAV reference workbook is not configured.") from None


def _replace_sheet_data(template_ws, content: bytes) -> int:
    for row in template_ws.iter_rows():
        for cell in row:
            is_formula = isinstance(cell.value, str) and cell.value.startswith("=")
            if not isinstance(cell, MergedCell) and cell.value is not None and not is_formula:
                cell.value = None

    uploaded = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    written = 0
    for row in uploaded[uploaded.sheetnames[0]].iter_rows():
        for cell in row:
            if cell.value is None:
                continue
            target = template_ws.cell(row=cell.row, column=cell.column)
            if isinstance(target, MergedCell):
                raise HTTPException(
                    422, f"Uploaded cell {cell.coordinate} falls inside a merged area of '{template_ws.title}'.")
            target.value = cell.value
            if isinstance(cell.value, str) and cell.value.startswith("="):
                target.data_type = "s"  # uploaded text must never become a live formula
            written += 1
    return written


def _audit_sheet(wb, task: NavTask, exceptions, written: dict[str, int], approval_status: str) -> None:
    ws = wb.create_sheet("Processing Audit")
    rows = [
        ("Fund", task.fund.name),
        ("NAV period", f"{task.nav_period.period_start_date} to {task.nav_period.period_end_date}"),
        ("NAV task", task.title),
        ("Generated at (UTC)", datetime.now(timezone.utc).isoformat()),
        ("Approval status", approval_status),
        ("Method", "Reference workbook copied; only the sheets below were replaced with uploaded data. "
                   "Formulas are the reference workbook's own."),
        ("", ""),
        ("Sheet updated from upload", "Cells written"),
        *written.items(),
        ("", ""),
        ("Severity", "Sheet", "Cell", "Open validation exception"),
        *[(e.severity.value, e.sheet_name or "", e.cell_reference or "", e.description) for e in exceptions],
    ]
    for row in rows:
        ws.append(list(row))
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
            if row[0] in ("Sheet updated from upload", "Severity"):
                cell.font = Font(bold=True)
    for column, width in (("A", 28), ("B", 20), ("C", 16), ("D", 90)):
        ws.column_dimensions[column].width = width


def generate_output(db: Session, task: NavTask, user_id: str) -> NavOutputGeneration:
    workflow.require_supported(task)
    reference = _reference_workbook(task.fund.workspace_id)
    documents = workflow.documents_by_category(db, task.id)
    missing = [c.value for c in TEMPLATE_SHEET_BY_CATEGORY if c not in documents]
    if missing:
        raise HTTPException(409, f"Upload all inputs before generating output. Missing: {', '.join(missing)}")
    current = workflow.require_processed(db, task.id)
    documents = workflow.documents_by_category(db, task.id)

    exceptions = list(db.execute(select(NavValidationException).where(
        NavValidationException.nav_task_id == task.id,
        NavValidationException.status == ExceptionStatus.OPEN)).scalars())

    review, approval = workflow.approval_state(db, task.id, current)
    if approval:
        status, label = OutputStatus.APPROVED, "Manager-approved and partner-approved"
    elif review:
        status, label = OutputStatus.AWAITING_APPROVAL, "Manager-approved; awaiting partner approval"
    else:
        status, label = OutputStatus.DRAFT, "Draft — not yet reviewed or approved"

    wb = openpyxl.load_workbook(io.BytesIO(reference), data_only=False)
    written: dict[str, int] = {}
    for category, sheet in TEMPLATE_SHEET_BY_CATEGORY.items():
        if sheet not in wb.sheetnames:
            raise HTTPException(503, f"The reference workbook has no sheet '{sheet}'.")
        content = nav_document_storage.read(workflow.latest_version(documents[category]).storage_key)
        written[sheet] = _replace_sheet_data(wb[sheet], content)
    wb.calculation.fullCalcOnLoad = True
    _audit_sheet(wb, task, exceptions, written, label)

    filename = "Final Analysis Nov 2026.xlsx" if status == OutputStatus.APPROVED \
        else "Final Analysis Nov 2026 DRAFT.xlsx"
    buffer = io.BytesIO()
    wb.save(buffer)
    key = make_storage_key(task.fund.workspace_id, "generated_output", filename)
    nav_document_storage.save(key, buffer.getvalue())

    record = NavOutputGeneration(nav_task_id=task.id, generated_by_user_id=user_id, storage_key=key,
                                 filename=filename, status=status, pending_field_count=len(exceptions),
                                 document_fingerprint=current)
    db.add(record)
    workflow.audit(db, task.fund.workspace_id, user_id, "OUTPUT_GENERATED", "nav_task", task.id,
                   {"status": status.value})
    db.commit()
    db.refresh(record)
    return record
