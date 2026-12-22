# Ported from the PPKG NAV application.
"""Orchestrates the November NAV processing workflow for one NAV task:
document completeness check -> Excel structure inspection -> data extraction
-> verified TB/DPR mapping -> validation/exceptions.

No NAV, tax or performance-fee calculation is performed here. Only the
eleven verified cell-level mappings from
`app/config/nav_mapping_9bark_november_2026.py` are applied.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ppkg.mapping_9bark_nov2026 import (
    HISTORICAL_PERFORMANCE_FEE_REFERENCE,
    NOVEMBER_2026_MAPPING,
)
from app.ppkg.models import DocumentCategory, NavDocument, NavDocumentVersion, NavTask
from app.ppkg.models import (
    ExceptionSeverity,
    ExceptionStatus,
    MappedValueStatus,
    NavExtractionResult,
    NavMappedValue,
    NavProcessingStageRecord,
    NavValidationException,
    ProcessingStage,
    StageStatus,
)
from app.ppkg import excel_inspection, pre_fee_nav, tb_accounts, tb_approvals
from app.ppkg.storage import nav_document_storage
from app.ppkg.workflow import fingerprint

REQUIRED_CATEGORIES = [
    DocumentCategory.CURRENT_TRIAL_BALANCE,
    DocumentCategory.DPR_HOLDINGS,
    DocumentCategory.PRE_FEE_NAV,
]

EXPECTED_HEADER_TOKENS = {
    DocumentCategory.CURRENT_TRIAL_BALANCE: ["Account No.", "Closing Balance"],
    DocumentCategory.DPR_HOLDINGS: ["Item Name", "Item Code"],
}

DUPLICATE_KEY_COLUMN = {
    DocumentCategory.CURRENT_TRIAL_BALANCE: "Account No.",
    DocumentCategory.DPR_HOLDINGS: "Item Code",
}


def _latest_version(document: NavDocument) -> NavDocumentVersion | None:
    if not document.versions:
        return None
    return max(document.versions, key=lambda v: v.version_number)


def _upsert_stage(
    db: Session, nav_task_id: uuid.UUID, stage: ProcessingStage, status: StageStatus,
    detail: dict | None = None, error_message: str | None = None,
) -> NavProcessingStageRecord:
    existing = db.execute(
        select(NavProcessingStageRecord).where(
            NavProcessingStageRecord.nav_task_id == nav_task_id,
            NavProcessingStageRecord.stage == stage,
        )
    ).scalar_one_or_none()
    if existing:
        existing.status = status
        existing.detail = detail
        existing.error_message = error_message
        db.add(existing)
        return existing
    record = NavProcessingStageRecord(
        nav_task_id=nav_task_id, stage=stage, status=status, detail=detail,
        error_message=error_message,
    )
    db.add(record)
    return record


def run_processing(db: Session, nav_task_id: str, workspace_id: str) -> dict:
    current_fingerprint = fingerprint(db, nav_task_id)
    documents = list(
        db.execute(select(NavDocument).where(NavDocument.nav_task_id == nav_task_id)).scalars()
    )
    documents_by_category: dict[DocumentCategory, NavDocument] = {}
    for doc in documents:
        # last-recorded document per category wins (most recently created)
        documents_by_category[doc.category] = doc

    # Clear prior exceptions/mapped values for this task so re-running
    # processing after a re-upload doesn't accumulate stale results.
    db.query(NavValidationException).filter(
        NavValidationException.nav_task_id == nav_task_id
    ).delete()
    db.query(NavMappedValue).filter(NavMappedValue.nav_task_id == nav_task_id).delete()

    # --- Stage 2: document completeness validation ---
    missing = [c for c in REQUIRED_CATEGORIES if c not in documents_by_category]
    for category in missing:
        db.add(
            NavValidationException(
                nav_task_id=nav_task_id,
                workbook_filename=None,
                description=f"Required source document missing: {category.value}.",
                severity=ExceptionSeverity.ERROR,
            )
        )
    completeness_status = StageStatus.ERROR if missing else StageStatus.COMPLETE
    _upsert_stage(
        db, nav_task_id, ProcessingStage.DOCUMENT_COMPLETENESS_VALIDATION,
        completeness_status,
        detail={"missing_categories": [c.value for c in missing]},
    )

    # --- Stage 3 & 4: Excel structure inspection + data extraction ---
    content_by_category: dict[DocumentCategory, bytes] = {}
    inspection_by_category: dict[DocumentCategory, excel_inspection.WorkbookInspection] = {}
    version_by_category: dict[DocumentCategory, NavDocumentVersion] = {}
    inspection_detail: dict = {"documents": []}
    inspection_warnings_total = 0

    for category, document in documents_by_category.items():
        version = _latest_version(document)
        if version is None:
            continue
        version_by_category[category] = version
        try:
            content = nav_document_storage.read(version.storage_key)
        except FileNotFoundError:
            db.add(
                NavValidationException(
                    nav_task_id=nav_task_id,
                    source_document_version_id=version.id,
                    workbook_filename=version.original_filename,
                    description="Uploaded file could not be read from storage.",
                    severity=ExceptionSeverity.ERROR,
                )
            )
            continue
        content_by_category[category] = content
        inspection = excel_inspection.inspect_workbook(content)
        inspection_by_category[category] = inspection
        inspection_warnings_total += len(inspection.warnings)

        sheet_structure = {
            s.sheet_name: {
                "declared_dimensions": f"{s.declared_last_row}x{s.declared_last_col}",
                "real_last_row": s.real_last_row,
                "real_last_col": s.real_last_col,
                "formatting_bloat": s.formatting_bloat,
                "header_row": s.header_row,
                "headers": s.headers,
            }
            for s in inspection.sheets
        }
        existing_extraction = db.execute(
            select(NavExtractionResult).where(
                NavExtractionResult.nav_document_version_id == version.id
            )
        ).scalar_one_or_none()
        if existing_extraction:
            existing_extraction.sheet_names = inspection.sheet_names
            existing_extraction.sheet_structure = sheet_structure
            existing_extraction.warnings = inspection.warnings
        else:
            db.add(
                NavExtractionResult(
                    nav_document_version_id=version.id,
                    sheet_names=inspection.sheet_names,
                    sheet_structure=sheet_structure,
                    warnings=inspection.warnings,
                )
            )
        inspection_detail["documents"].append(
            {
                "category": category.value,
                "filename": version.original_filename,
                "sheets": inspection.sheet_names,
                "warnings": inspection.warnings,
            }
        )

        for warning in inspection.warnings:
            db.add(
                NavValidationException(
                    nav_task_id=nav_task_id,
                    source_document_version_id=version.id,
                    workbook_filename=version.original_filename,
                    description=warning,
                    severity=ExceptionSeverity.WARNING,
                )
            )

        # Header check
        expected_tokens = EXPECTED_HEADER_TOKENS.get(category)
        if expected_tokens and inspection.sheets:
            primary_sheet = inspection.sheets[0]
            missing_tokens = [
                t for t in expected_tokens
                if not any(t.lower() in (h or "").lower() for h in primary_sheet.headers)
            ]
            if missing_tokens:
                db.add(
                    NavValidationException(
                        nav_task_id=nav_task_id,
                        source_document_version_id=version.id,
                        workbook_filename=version.original_filename,
                        sheet_name=primary_sheet.sheet_name,
                        description=(
                            f"Expected header(s) not found: {', '.join(missing_tokens)}."
                        ),
                        severity=ExceptionSeverity.WARNING,
                    )
                )

        # Duplicate-record check
        key_column = DUPLICATE_KEY_COLUMN.get(category)
        if key_column and inspection.sheets and inspection.sheets[0].header_row:
            primary_sheet = inspection.sheets[0]
            duplicates = excel_inspection.find_duplicate_key_values(
                content, primary_sheet.sheet_name, primary_sheet.header_row, key_column
            )
            for dup_value in duplicates:
                db.add(
                    NavValidationException(
                        nav_task_id=nav_task_id,
                        source_document_version_id=version.id,
                        workbook_filename=version.original_filename,
                        sheet_name=primary_sheet.sheet_name,
                        description=f"Duplicate '{key_column}' value found: {dup_value}.",
                        severity=ExceptionSeverity.WARNING,
                    )
                )

    _upsert_stage(
        db, nav_task_id, ProcessingStage.EXCEL_STRUCTURE_INSPECTION,
        StageStatus.COMPLETE_WITH_WARNINGS if inspection_warnings_total else StageStatus.COMPLETE,
        detail=inspection_detail,
    )
    _upsert_stage(
        db, nav_task_id, ProcessingStage.DATA_EXTRACTION,
        StageStatus.COMPLETE if content_by_category else StageStatus.ERROR,
        detail={"categories_extracted": [c.value for c in content_by_category]},
    )

    # --- Stage 5 & 6: TB / DPR mapping ---
    tb_mapped: list[dict] = []
    dpr_mapped: list[dict] = []

    if DocumentCategory.PRE_FEE_NAV in content_by_category:
        pre_version = version_by_category[DocumentCategory.PRE_FEE_NAV]
        period = db.get(NavTask, str(nav_task_id)).nav_period
        try:
            chosen = pre_fee_nav.select_latest(content_by_category[DocumentCategory.PRE_FEE_NAV],
                                               period.period_start_date, period.period_end_date)
            found, sheet = pre_fee_nav.issues(chosen), chosen.sheet
        except ValueError as exc:
            found, sheet = [("ERROR", str(exc), None)], None
        for severity, message, cell in found:
            db.add(NavValidationException(
                nav_task_id=nav_task_id, source_document_version_id=pre_version.id,
                workbook_filename=pre_version.original_filename, sheet_name=sheet, cell_reference=cell,
                description=message, severity=ExceptionSeverity(severity)))

    master = tb_approvals.master_for(db, workspace_id)
    trial_balance = None
    tb_category = DocumentCategory.CURRENT_TRIAL_BALANCE
    if tb_category in content_by_category:
        tb_version = version_by_category[tb_category]
        try:
            trial_balance = tb_accounts.parse(content_by_category[tb_category])
            issues = tb_accounts.validate(trial_balance, master)
        except ValueError as exc:
            issues = [("ERROR", str(exc), None)]
        for severity, message, cell in issues:
            db.add(NavValidationException(
                nav_task_id=nav_task_id, source_document_version_id=tb_version.id,
                workbook_filename=tb_version.original_filename,
                sheet_name=trial_balance.sheet if trial_balance else None, cell_reference=cell,
                description=message, severity=ExceptionSeverity(severity)))

    for mapping in NOVEMBER_2026_MAPPING:
        category = mapping["sheet_role"]
        content = content_by_category.get(category)
        version = version_by_category.get(category)
        inspection = inspection_by_category.get(category)
        mapped_entry = {
            "field_key": mapping["field_key"],
            "field_label": mapping["field_label"],
            "november26_row": mapping["november26_row"],
        }

        if content is None or version is None or inspection is None or not inspection.sheets:
            db.add(
                NavMappedValue(
                    nav_task_id=nav_task_id,
                    field_key=mapping["field_key"],
                    field_label=mapping["field_label"],
                    status=MappedValueStatus.NOT_CALCULATED,
                    sign=mapping["sign"],
                    note=f"Source document ({category.value}) not available.",
                )
            )
            mapped_entry["status"] = MappedValueStatus.NOT_CALCULATED.value
            (tb_mapped if category == DocumentCategory.CURRENT_TRIAL_BALANCE else dpr_mapped).append(
                mapped_entry
            )
            continue

        if category == tb_category:
            rejected = [a["account"] for a in master["accounts"]
                        if a["field_key"] == mapping["field_key"] and a["approval_status"] == "REJECTED"]
            value, cells, accounts, problem = (
                tb_accounts.field_value(trial_balance, master, mapping["field_key"], mapping["sign"])
                if trial_balance else (None, [], [], "the Trial Balance could not be read"))
            sheet_name = trial_balance.sheet if trial_balance else None
            if rejected:
                value, problem = None, f"a partner rejected the mapping of account {', '.join(rejected)}"
            status = MappedValueStatus.PENDING_VALIDATION if problem else MappedValueStatus.EXTRACTED
            if problem:
                db.add(NavValidationException(
                    nav_task_id=nav_task_id, source_document_version_id=version.id,
                    workbook_filename=version.original_filename, sheet_name=sheet_name,
                    description=f"Field '{mapping['field_label']}' cannot be used: {problem}.",
                    severity=ExceptionSeverity.ERROR))
            db.add(NavMappedValue(
                nav_task_id=nav_task_id, field_key=mapping["field_key"], field_label=mapping["field_label"],
                source_document_version_id=version.id, sheet_name=sheet_name,
                cell_reference="+".join(cells)[:50] or None, raw_value=None if problem else str(value),
                sign=mapping["sign"], status=status,
                note=f"Accounts {', '.join(accounts)}; master version {master['version']}"))
            tb_mapped.append({**mapped_entry, "status": status.value, "value": value})
            continue

        sheet_name = inspection.sheets[0].sheet_name
        total = 0.0
        all_numeric = True
        cell_values = []
        for cell_ref in mapping["cells"]:
            try:
                value = excel_inspection.read_cell_value(content, sheet_name, cell_ref)
            except Exception:  # noqa: BLE001 - surfaced as a validation exception, not a crash
                value = None
            cell_values.append((cell_ref, value))
            if isinstance(value, (int, float)):
                total += value
            else:
                all_numeric = False

        if not cell_values or any(v is None for _, v in cell_values):
            status = MappedValueStatus.PENDING_VALIDATION
            db.add(
                NavValidationException(
                    nav_task_id=nav_task_id,
                    source_document_version_id=version.id,
                    workbook_filename=version.original_filename,
                    sheet_name=sheet_name,
                    cell_reference=",".join(c for c, _ in cell_values),
                    description=(
                        f"Field '{mapping['field_label']}' maps to a blank or unreadable "
                        "cell."
                    ),
                    severity=ExceptionSeverity.ERROR,
                )
            )
        elif not all_numeric:
            status = MappedValueStatus.PENDING_VALIDATION
            db.add(
                NavValidationException(
                    nav_task_id=nav_task_id,
                    source_document_version_id=version.id,
                    workbook_filename=version.original_filename,
                    sheet_name=sheet_name,
                    cell_reference=",".join(c for c, _ in cell_values),
                    description=(
                        f"Field '{mapping['field_label']}' maps to a non-numeric cell value."
                    ),
                    severity=ExceptionSeverity.ERROR,
                )
            )
        else:
            status = MappedValueStatus.EXTRACTED
            total = total * mapping["sign"]

        db.add(
            NavMappedValue(
                nav_task_id=nav_task_id,
                field_key=mapping["field_key"],
                field_label=mapping["field_label"],
                source_document_version_id=version.id,
                sheet_name=sheet_name,
                cell_reference="+".join(c for c, _ in cell_values),
                raw_value=str(total) if status == MappedValueStatus.EXTRACTED else None,
                sign=mapping["sign"],
                status=status,
                note=mapping["source_note"],
            )
        )
        mapped_entry["status"] = status.value
        mapped_entry["value"] = total if status == MappedValueStatus.EXTRACTED else None
        dpr_mapped.append(mapped_entry)

    tb_ok = all(e["status"] == MappedValueStatus.EXTRACTED.value for e in tb_mapped) if tb_mapped else False
    dpr_ok = all(e["status"] == MappedValueStatus.EXTRACTED.value for e in dpr_mapped) if dpr_mapped else False
    _upsert_stage(
        db, nav_task_id, ProcessingStage.TB_MAPPING,
        StageStatus.COMPLETE if tb_ok else StageStatus.COMPLETE_WITH_WARNINGS if tb_mapped else StageStatus.ERROR,
        detail={"fields": tb_mapped},
    )
    _upsert_stage(
        db, nav_task_id, ProcessingStage.DPR_MAPPING,
        StageStatus.COMPLETE if dpr_ok else StageStatus.COMPLETE_WITH_WARNINGS if dpr_mapped else StageStatus.ERROR,
        detail={"fields": dpr_mapped},
    )

    # Historical performance-fee reference note (always surfaced, never auto-reconciled)
    performance_fee_entry = next(
        (e for e in tb_mapped if e["field_key"] == "performance_fees"), None
    )
    if performance_fee_entry and performance_fee_entry.get("value") is not None:
        db.add(
            NavValidationException(
                nav_task_id=nav_task_id,
                description=(
                    f"Performance fee extracted from uploaded TB: "
                    f"{performance_fee_entry['value']}. Historical reference values exist "
                    f"for this fund/period — v2 embedded TB: "
                    f"{HISTORICAL_PERFORMANCE_FEE_REFERENCE['v2_embedded_tb']}, standalone "
                    f"TB / earlier AIF workbook: "
                    f"{HISTORICAL_PERFORMANCE_FEE_REFERENCE['standalone_tb_and_earlier_aif_workbook']}. "
                    "This is historical context only and is not auto-reconciled."
                ),
                severity=ExceptionSeverity.INFO,
            )
        )

    # --- Stage 7: NAV processing (confirmed fields only; tax/NAV rows flagged pending) ---
    nav_processing_status = (
        StageStatus.COMPLETE_WITH_WARNINGS if (tb_mapped or dpr_mapped) else StageStatus.PENDING
    )
    _upsert_stage(
        db, nav_task_id, ProcessingStage.NAV_PROCESSING, nav_processing_status,
        detail={
            "document_fingerprint": current_fingerprint,
            "confirmed_fields": len(tb_mapped) + len(dpr_mapped),
            "unconfirmed_rows": ["NAV (row 51, pre-tax)", "NAV (row 54, post-tax)"],
            "note": (
                "Only the eleven verified TB/DPR mappings are computed. Tax and "
                "NAV roll-up rows require PPKG-confirmed business rules not yet "
                "available (see Phase 1B report 05, outstanding question 2)."
            ),
        },
    )

    # --- Stage 8: reconciliation (exception summary) ---
    db.flush()  # session has autoflush=False; make pending exceptions visible to the count below
    exception_count = db.query(NavValidationException).filter(
        NavValidationException.nav_task_id == nav_task_id
    ).count()
    error_count = db.query(NavValidationException).filter(
        NavValidationException.nav_task_id == nav_task_id,
        NavValidationException.severity == ExceptionSeverity.ERROR,
    ).count()
    _upsert_stage(
        db, nav_task_id, ProcessingStage.RECONCILIATION,
        StageStatus.ERROR if error_count else (
            StageStatus.COMPLETE_WITH_WARNINGS if exception_count else StageStatus.COMPLETE
        ),
        detail={"exception_count": exception_count, "error_count": error_count},
    )

    db.commit()

    return {
        "missing_categories": [c.value for c in missing],
        "tb_mapped_fields": tb_mapped,
        "dpr_mapped_fields": dpr_mapped,
        "exception_count": exception_count,
        "error_count": error_count,
    }
