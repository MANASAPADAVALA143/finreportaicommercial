"""Request and response shapes. No request carries a user id for "who did this": that always
comes from the sign-in."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.ppkg.models import (
    DocumentCategory,
    DocumentSource,
    ExceptionSeverity,
    ExceptionStatus,
    MappedValueStatus,
    NavTaskStatus,
    OutputStatus,
    PpkgRole,
    ProcessingStage,
    ReviewOutcome,
    StageStatus,
)


class Read(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    created_at: datetime


class MemberIn(BaseModel):
    user_id: uuid.UUID
    role: PpkgRole


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    role: PpkgRole
    name: str = ""
    email: str = ""


class Me(BaseModel):
    user_id: str
    role: PpkgRole | None
    is_owner: bool


class Person(BaseModel):
    user_id: str
    name: str
    email: str


class ClientIn(BaseModel):
    legal_name: str = Field(min_length=1, max_length=255)


class ClientOut(Read):
    legal_name: str


class FundIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    code: str = Field(min_length=1, max_length=50)
    base_currency: str = Field(default="USD", min_length=3, max_length=3)
    fund_type: str | None = None
    nav_frequency: str | None = None
    assigned_manager_user_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None


class FundPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    base_currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_active: bool | None = None
    fund_type: str | None = None
    nav_frequency: str | None = None
    assigned_manager_user_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None


class FundOut(Read):
    name: str
    code: str
    base_currency: str
    is_active: bool
    fund_type: str | None
    nav_frequency: str | None
    assigned_manager_user_id: str | None
    client_id: str | None


class PeriodIn(BaseModel):
    fund_id: uuid.UUID
    period_start_date: date
    period_end_date: date


class PeriodOut(Read):
    fund_id: str
    period_start_date: date
    period_end_date: date
    is_closed: bool


class TaskIn(BaseModel):
    fund_id: uuid.UUID
    nav_period_id: uuid.UUID
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    due_date: date | None = None


class TaskOut(Read):
    fund_id: str
    nav_period_id: str
    title: str
    description: str | None
    status: NavTaskStatus
    due_date: date | None


class StatusIn(BaseModel):
    to_status: NavTaskStatus
    note: str | None = None


class HistoryOut(Read):
    changed_by_user_id: str
    from_status: NavTaskStatus | None
    to_status: NavTaskStatus
    note: str | None


class CommentIn(BaseModel):
    comment: str = Field(min_length=1)


class CommentOut(Read):
    user_id: str
    comment: str


class AssignmentIn(BaseModel):
    user_id: uuid.UUID


class AssignmentOut(Read):
    user_id: str


class VersionOut(Read):
    version_number: int
    original_filename: str
    file_size_bytes: int | None
    uploaded_by_user_id: str


class DocumentOut(Read):
    nav_task_id: str
    category: DocumentCategory
    source: DocumentSource
    versions: list[VersionOut] = []


class StageOut(Read):
    stage: ProcessingStage
    status: StageStatus
    detail: dict | None
    error_message: str | None


class MappedOut(Read):
    field_key: str
    field_label: str
    sheet_name: str | None
    cell_reference: str | None
    raw_value: str | None
    status: MappedValueStatus
    note: str | None


class ExceptionOut(Read):
    nav_task_id: str
    workbook_filename: str | None
    sheet_name: str | None
    cell_reference: str | None
    description: str
    severity: ExceptionSeverity
    status: ExceptionStatus
    resolution_comment: str | None


class ExceptionPatch(BaseModel):
    status: ExceptionStatus
    resolution_comment: str | None = None


class ReviewIn(BaseModel):
    nav_task_id: uuid.UUID
    notes: str | None = None


class ReviewDecision(BaseModel):
    outcome: ReviewOutcome
    notes: str | None = None


class ReviewOut(Read):
    nav_task_id: str
    reviewer_user_id: str
    outcome: ReviewOutcome
    notes: str | None


class ApprovalIn(BaseModel):
    nav_review_id: uuid.UUID
    notes: str | None = None


class ApprovalOut(Read):
    nav_review_id: str
    approver_user_id: str
    notes: str | None


class ReasonIn(BaseModel):
    nav_review_id: uuid.UUID
    reason: str = Field(min_length=1)


class ReasonOut(Read):
    nav_review_id: str
    reason: str


class OutputOut(Read):
    nav_task_id: str
    filename: str
    status: OutputStatus
    pending_field_count: int
    generated_by_user_id: str
    is_current: bool = True


class AuditOut(Read):
    user_id: str | None
    action: str
    entity_type: str
    entity_id: str | None
    details: dict | None


class TbDecisionItem(BaseModel):
    account: str
    signature: str


class TbDecisionIn(BaseModel):
    items: list[TbDecisionItem] = Field(min_length=1)
    decision: Literal["APPROVED", "REJECTED"]
    note: str | None = None
