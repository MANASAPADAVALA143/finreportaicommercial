"""NAV workflow rules: document versions, task status, review/approval state, audit trail."""

from __future__ import annotations

import hashlib
import os
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ppkg.models import (
    DOCUMENT_CATEGORY_SOURCE,
    AuditLog,
    DocumentCategory,
    NavApproval,
    NavDocument,
    NavDocumentVersion,
    NavProcessingStageRecord,
    NavReview,
    NavTask,
    NavTaskStatus,
    NavTaskStatusHistory,
    ProcessingStage,
    ReviewOutcome,
)
from app.ppkg.storage import make_storage_key, nav_document_storage

# The only fund/period whose cell mapping and output template have been verified by PPKG.
SUPPORTED_PERIOD_END = date(2026, 11, 30)

REQUIRED_CATEGORIES = (
    DocumentCategory.CURRENT_TRIAL_BALANCE,
    DocumentCategory.DPR_HOLDINGS,
    DocumentCategory.PRE_FEE_NAV,
)


def audit(db: Session, workspace_id: str, user_id: str, action: str, entity_type: str,
          entity_id: str | None, details: dict | None = None) -> None:
    db.add(AuditLog(workspace_id=workspace_id, user_id=user_id, action=action,
                    entity_type=entity_type, entity_id=entity_id, details=details))


def require_supported(task: NavTask) -> None:
    """The mapping is cell-by-cell for one fund and period; applied elsewhere it would be wrong."""
    code = os.getenv("PPKG_REFERENCE_FUND_CODE", "9BARK")
    if task.fund.code != code or task.nav_period.period_end_date != SUPPORTED_PERIOD_END:
        raise HTTPException(
            409, f"NAV processing is only verified for fund {code}, period ending {SUPPORTED_PERIOD_END}.")


def documents_by_category(db: Session, task_id: str) -> dict[DocumentCategory, NavDocument]:
    docs = db.execute(select(NavDocument).where(NavDocument.nav_task_id == task_id)).scalars()
    return {d.category: d for d in docs}


def latest_version(document: NavDocument) -> NavDocumentVersion:
    return max(document.versions, key=lambda v: v.version_number)


def fingerprint(db: Session, task_id: str) -> str:
    """Identifies the exact set of current document versions for a task."""
    db.expire_all()
    ids = sorted(latest_version(d).id for d in documents_by_category(db, task_id).values() if d.versions)
    return hashlib.sha256("|".join(ids).encode()).hexdigest()


def require_processed(db: Session, task_id: str) -> str:
    """Return the current fingerprint, only if processing ran on exactly these documents."""
    current = fingerprint(db, task_id)
    stage = db.execute(select(NavProcessingStageRecord).where(
        NavProcessingStageRecord.nav_task_id == task_id,
        NavProcessingStageRecord.stage == ProcessingStage.NAV_PROCESSING)).scalar_one_or_none()
    if stage is None or (stage.detail or {}).get("document_fingerprint") != current:
        raise HTTPException(409, "Run processing on the current documents first.")
    return current


def uploader_ids(db: Session, task_id: str) -> set[str]:
    return {str(latest_version(d).uploaded_by_user_id)
            for d in documents_by_category(db, task_id).values() if d.versions}


def set_status(db: Session, task: NavTask, to: NavTaskStatus, user_id: str, note: str | None = None) -> None:
    db.add(NavTaskStatusHistory(nav_task_id=task.id, changed_by_user_id=user_id,
                                from_status=task.status, to_status=to, note=note))
    task.status = to


def approval_state(db: Session, task_id: str, current: str) -> tuple[NavReview | None, NavApproval | None]:
    """Latest decided review of the current documents, and its partner approval if any."""
    review = db.execute(
        select(NavReview).where(NavReview.nav_task_id == task_id,
                                NavReview.document_fingerprint == current,
                                NavReview.outcome != ReviewOutcome.PENDING)
        .order_by(NavReview.updated_at.desc())).scalars().first()
    if review is None or review.outcome != ReviewOutcome.APPROVED:
        return None, None
    approval = db.execute(select(NavApproval).where(NavApproval.nav_review_id == review.id)).scalars().first()
    return review, approval


def upload_document(db: Session, *, task: NavTask, category: DocumentCategory, user_id: str,
                    filename: str, content_type: str, content: bytes) -> NavDocument:
    """Add a new version; earlier versions stay. Changing documents reopens the task."""
    if task.status == NavTaskStatus.COMPLETED:
        raise HTTPException(409, "This NAV task is completed; its documents cannot change.")
    document = documents_by_category(db, task.id).get(category)
    if document is None:
        document = NavDocument(nav_task_id=task.id, client_id=task.fund.client_id, category=category,
                               source=DOCUMENT_CATEGORY_SOURCE[category], uploaded_by_user_id=user_id)
        db.add(document)
        db.flush()
        number = 1
    else:
        number = max((v.version_number for v in document.versions), default=0) + 1

    key = make_storage_key(task.fund.workspace_id, category.value, filename)
    nav_document_storage.save(key, content)
    db.add(NavDocumentVersion(nav_document_id=document.id, version_number=number, storage_key=key,
                              original_filename=filename, content_type=content_type,
                              file_size_bytes=len(content), uploaded_by_user_id=user_id))
    if task.status != NavTaskStatus.IN_PROGRESS:
        set_status(db, task, NavTaskStatus.IN_PROGRESS, user_id, "Documents changed")
    audit(db, task.fund.workspace_id, user_id, "DOCUMENT_UPLOADED", "nav_task", task.id,
          {"category": category.value, "version": number})
    db.commit()
    db.refresh(document)
    return document
