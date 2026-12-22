"""PPKG NAV tables. All live in the `ppkg` PostgreSQL schema, separate from finance tables.

Ported from PPKG. Users are FinReportAI `rbac_users` (referenced by id; the foreign keys are
created by the ppkg migration). Every fund and client belongs to one workspace.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (Boolean, Date, DateTime, Enum, ForeignKey, Integer, MetaData, Numeric,
    BigInteger, Identity,
                        String, Text, UniqueConstraint, func)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    metadata = MetaData(schema="ppkg")


class UUIDPKMixin:
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class PpkgRole(str, enum.Enum):
    EMPLOYEE = "EMPLOYEE"
    MANAGER = "MANAGER"
    PARTNER = "PARTNER"


class MemberRole(Base, UUIDPKMixin, TimestampMixin):
    """PPKG role of a workspace member. No row means no PPKG access."""

    __tablename__ = "member_roles"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", name="uq_ppkg_member"),)

    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    role: Mapped[PpkgRole] = mapped_column(Enum(PpkgRole, name="ppkg_role", schema="ppkg"), nullable=False)


class Client(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "clients"

    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    legal_name: Mapped[str] = mapped_column(String(255), nullable=False)

# ---- fund ----

class Fund(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "funds"
    __table_args__ = (UniqueConstraint("workspace_id", "code", name="uq_funds_workspace_code"),)

    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    fund_type: Mapped[str | None] = mapped_column(String(100))
    nav_frequency: Mapped[str | None] = mapped_column(String(50))
    assigned_manager_user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False)
    )
    # Nullable: existing funds predate this column and are backfilled only
    # from a PPKG-confirmed fund-to-client mapping, never guessed at from the
    # fund name. See docs/platform_architecture_roadmap.md §2a / §7.
    client_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.clients.id", ondelete="SET NULL")
    )

    series: Mapped[list["FundSeries"]] = relationship(
        back_populates="fund", cascade="all, delete-orphan"
    )
    investors: Mapped[list["FundInvestor"]] = relationship(
        back_populates="fund", cascade="all, delete-orphan"
    )
    client: Mapped["Client"] = relationship()


class FundSeries(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "fund_series"
    __table_args__ = (UniqueConstraint("fund_id", "name", name="uq_fund_series_fund_name"),)

    fund_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.funds.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    inception_date: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    fund: Mapped["Fund"] = relationship(back_populates="series")


class FundInvestor(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "fund_investors"
    __table_args__ = (
        UniqueConstraint("fund_id", "investor_name", name="uq_fund_investors_fund_name"),
    )

    fund_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.funds.id", ondelete="RESTRICT"), nullable=False
    )
    investor_name: Mapped[str] = mapped_column(String(255), nullable=False)
    commitment_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    fund: Mapped["Fund"] = relationship(back_populates="investors")

# ---- nav_task ----

class NavTaskStatus(str, enum.Enum):
    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    COMPLETED = "COMPLETED"


class NavPeriod(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_periods"
    __table_args__ = (
        UniqueConstraint("fund_id", "period_end_date", name="uq_nav_periods_fund_period_end"),
    )

    fund_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.funds.id", ondelete="RESTRICT"), nullable=False
    )
    period_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    period_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_closed: Mapped[bool] = mapped_column(default=False, nullable=False)

    fund: Mapped["Fund"] = relationship()
    tasks: Mapped[list["NavTask"]] = relationship(
        back_populates="nav_period", cascade="all, delete-orphan"
    )


class NavTask(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_tasks"

    fund_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.funds.id", ondelete="RESTRICT"), nullable=False
    )
    nav_period_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_periods.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[NavTaskStatus] = mapped_column(
        Enum(NavTaskStatus, name="nav_task_status", schema="ppkg"),
        nullable=False,
        default=NavTaskStatus.NOT_STARTED,
    )
    due_date: Mapped[date | None] = mapped_column(Date)

    fund: Mapped["Fund"] = relationship()
    nav_period: Mapped["NavPeriod"] = relationship(back_populates="tasks")
    assignments: Mapped[list["NavTaskAssignment"]] = relationship(
        back_populates="nav_task", cascade="all, delete-orphan"
    )
    comments: Mapped[list["NavTaskComment"]] = relationship(
        back_populates="nav_task", cascade="all, delete-orphan"
    )
    status_history: Mapped[list["NavTaskStatusHistory"]] = relationship(
        back_populates="nav_task", cascade="all, delete-orphan"
    )


class NavTaskAssignment(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_task_assignments"
    __table_args__ = (
        UniqueConstraint("nav_task_id", "user_id", name="uq_nav_task_assignments_task_user"),
    )

    nav_task_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_tasks.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False
    )

    nav_task: Mapped["NavTask"] = relationship(back_populates="assignments")


class NavTaskComment(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_task_comments"

    nav_task_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_tasks.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False
    )
    comment: Mapped[str] = mapped_column(Text, nullable=False)

    nav_task: Mapped["NavTask"] = relationship(back_populates="comments")


class NavTaskStatusHistory(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_task_status_history"

    nav_task_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_tasks.id", ondelete="CASCADE"), nullable=False
    )
    changed_by_user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False
    )
    from_status: Mapped[NavTaskStatus | None] = mapped_column(
        Enum(NavTaskStatus, name="nav_task_status", schema="ppkg")
    )
    to_status: Mapped[NavTaskStatus] = mapped_column(
        Enum(NavTaskStatus, name="nav_task_status", schema="ppkg"), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text)

    nav_task: Mapped["NavTask"] = relationship(back_populates="status_history")

# ---- nav_document ----

class DocumentCategory(str, enum.Enum):
    CURRENT_TRIAL_BALANCE = "CURRENT_TRIAL_BALANCE"
    PREVIOUS_TRIAL_BALANCE = "PREVIOUS_TRIAL_BALANCE"
    DPR_HOLDINGS = "DPR_HOLDINGS"
    PRE_FEE_NAV = "PRE_FEE_NAV"
    PREVIOUS_POST_FEE_NAV = "PREVIOUS_POST_FEE_NAV"
    CURRENT_POST_FEE_NAV = "CURRENT_POST_FEE_NAV"
    PPM_FEE_AGREEMENT = "PPM_FEE_AGREEMENT"
    SUPPORTING_DOCUMENT = "SUPPORTING_DOCUMENT"


class DocumentSource(str, enum.Enum):
    """Where a NAV document came from in the PPKG workflow, independent of its category.

    This distinguishes raw client deliverables from PPKG's own internal
    processing workbooks and the final approved output, which must never be
    conflated with another client upload.
    """

    CLIENT_PROVIDED = "CLIENT_PROVIDED"
    INTERNAL_PROCESSING = "INTERNAL_PROCESSING"
    FINAL_APPROVED = "FINAL_APPROVED"
    REFERENCE = "REFERENCE"


# The PPKG NAV process: three inputs come from the client, the pre-fee and
# previous post-fee NAV workbooks are produced/held internally during
# processing, the current post-fee NAV is the final approved output, and the
# PPM/fee agreement is a standing reference document rather than a per-period
# upload. This mapping is the single source of truth for a category's source;
# the service layer sets NavDocument.source from it rather than trusting
# client input.
DOCUMENT_CATEGORY_SOURCE: dict[DocumentCategory, DocumentSource] = {
    DocumentCategory.CURRENT_TRIAL_BALANCE: DocumentSource.CLIENT_PROVIDED,
    DocumentCategory.PREVIOUS_TRIAL_BALANCE: DocumentSource.CLIENT_PROVIDED,
    DocumentCategory.DPR_HOLDINGS: DocumentSource.CLIENT_PROVIDED,
    DocumentCategory.PRE_FEE_NAV: DocumentSource.INTERNAL_PROCESSING,
    DocumentCategory.PREVIOUS_POST_FEE_NAV: DocumentSource.INTERNAL_PROCESSING,
    DocumentCategory.CURRENT_POST_FEE_NAV: DocumentSource.FINAL_APPROVED,
    DocumentCategory.PPM_FEE_AGREEMENT: DocumentSource.REFERENCE,
    DocumentCategory.SUPPORTING_DOCUMENT: DocumentSource.CLIENT_PROVIDED,
}


class NavDocument(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_documents"

    nav_task_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_tasks.id", ondelete="RESTRICT"), nullable=False
    )
    # Denormalized from nav_task.fund.client_id at creation time, purely to
    # make client-scoped document queries (client portal, Executive Overview)
    # a direct filter instead of a join through nav_tasks/funds. Set by the
    # service layer, never accepted from a client-facing request.
    client_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.clients.id", ondelete="SET NULL")
    )
    category: Mapped[DocumentCategory] = mapped_column(
        Enum(DocumentCategory, name="document_category", schema="ppkg"), nullable=False
    )
    # Derived from category via DOCUMENT_CATEGORY_SOURCE, set by the service
    # layer — never accepted directly from a client-facing upload request.
    source: Mapped[DocumentSource] = mapped_column(
        Enum(DocumentSource, name="document_source", schema="ppkg"), nullable=False
    )
    # CURRENT_POST_FEE_NAV may legitimately be absent until the workflow completes.
    is_optional: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    uploaded_by_user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False
    )

    nav_task: Mapped["NavTask"] = relationship()
    client: Mapped["Client"] = relationship()
    versions: Mapped[list["NavDocumentVersion"]] = relationship(
        back_populates="nav_document", cascade="all, delete-orphan"
    )
    access_logs: Mapped[list["NavDocumentAccessLog"]] = relationship(
        back_populates="nav_document", cascade="all, delete-orphan"
    )


class NavDocumentVersion(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_document_versions"
    __table_args__ = (
        UniqueConstraint(
            "nav_document_id", "version_number", name="uq_nav_doc_versions_doc_version"
        ),
    )

    nav_document_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_documents.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # Pointer to object storage (e.g. S3 key); the binary itself is never stored in Postgres.
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(255))
    file_size_bytes: Mapped[int | None] = mapped_column(Integer)
    uploaded_by_user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False
    )

    nav_document: Mapped["NavDocument"] = relationship(back_populates="versions")


class NavDocumentAccessLog(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_document_access_logs"

    nav_document_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_documents.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False
    )
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    ip_address: Mapped[str | None] = mapped_column(INET)

    nav_document: Mapped["NavDocument"] = relationship(back_populates="access_logs")

# ---- nav_processing ----

class ProcessingStage(str, enum.Enum):
    """The 11 stages of the November NAV processing workflow, as specified by PPKG.

    Stages 1, 9, 10 and 11 are derived from existing records (documents,
    NavReview, NavApproval, NavOutputGeneration) rather than stored here.
    Stages 2-7 are persisted by the processing engine so each can be opened
    and inspected independently.
    """

    SOURCE_DOCUMENT_UPLOAD = "SOURCE_DOCUMENT_UPLOAD"
    DOCUMENT_COMPLETENESS_VALIDATION = "DOCUMENT_COMPLETENESS_VALIDATION"
    EXCEL_STRUCTURE_INSPECTION = "EXCEL_STRUCTURE_INSPECTION"
    DATA_EXTRACTION = "DATA_EXTRACTION"
    TB_MAPPING = "TB_MAPPING"
    DPR_MAPPING = "DPR_MAPPING"
    NAV_PROCESSING = "NAV_PROCESSING"
    RECONCILIATION = "RECONCILIATION"
    MANAGER_REVIEW = "MANAGER_REVIEW"
    PARTNER_APPROVAL = "PARTNER_APPROVAL"
    FINAL_OUTPUT_GENERATION = "FINAL_OUTPUT_GENERATION"


class StageStatus(str, enum.Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETE = "COMPLETE"
    COMPLETE_WITH_WARNINGS = "COMPLETE_WITH_WARNINGS"
    ERROR = "ERROR"


class NavProcessingStageRecord(Base, UUIDPKMixin, TimestampMixin):
    """Persisted result of one processing-stage run for one NAV task."""

    __tablename__ = "nav_processing_stage_records"
    __table_args__ = (
        UniqueConstraint("nav_task_id", "stage", name="uq_nav_processing_stage_task_stage"),
    )

    nav_task_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_tasks.id", ondelete="CASCADE"), nullable=False
    )
    stage: Mapped[ProcessingStage] = mapped_column(
        Enum(ProcessingStage, name="nav_processing_stage", schema="ppkg"), nullable=False
    )
    status: Mapped[StageStatus] = mapped_column(
        Enum(StageStatus, name="nav_processing_stage_status", schema="ppkg"),
        nullable=False,
        default=StageStatus.PENDING,
    )
    # Stage-specific structured detail (sheets found, headers, extracted cell
    # list, etc.) — shape depends on `stage`; see the relevant service module.
    detail: Mapped[dict | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(Text)

    nav_task: Mapped["NavTask"] = relationship()


class NavExtractionResult(Base, UUIDPKMixin, TimestampMixin):
    """Structural inspection + extraction output for one uploaded document version."""

    __tablename__ = "nav_extraction_results"

    nav_document_version_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("ppkg.nav_document_versions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    sheet_names: Mapped[list] = mapped_column(JSONB, nullable=False)
    # Per-sheet: {"declared_dimensions": "...", "real_last_row": n, "real_last_col": n,
    #  "formatting_bloat": bool, "header_row": n | null, "headers": [...]}
    sheet_structure: Mapped[dict] = mapped_column(JSONB, nullable=False)
    warnings: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)

    nav_document_version: Mapped["NavDocumentVersion"] = relationship()


class MappedValueStatus(str, enum.Enum):
    EXTRACTED = "EXTRACTED"
    REFERENCE_VALUE = "REFERENCE_VALUE"
    PENDING_VALIDATION = "PENDING_VALIDATION"
    NOT_CALCULATED = "NOT_CALCULATED"


class NavMappedValue(Base, UUIDPKMixin, TimestampMixin):
    """One verified TB/DPR -> November NAV sheet field mapping, applied to an upload.

    Field definitions come from the mapping config, itself transcribed from
    Phase 1B report 03_data_lineage_and_mapping.md. Nothing here is invented.
    """

    __tablename__ = "nav_mapped_values"
    __table_args__ = (
        UniqueConstraint("nav_task_id", "field_key", name="uq_nav_mapped_values_task_field"),
    )

    nav_task_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_tasks.id", ondelete="CASCADE"), nullable=False
    )
    field_key: Mapped[str] = mapped_column(String(100), nullable=False)
    field_label: Mapped[str] = mapped_column(String(255), nullable=False)
    source_document_version_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_document_versions.id", ondelete="SET NULL")
    )
    sheet_name: Mapped[str | None] = mapped_column(String(255))
    cell_reference: Mapped[str | None] = mapped_column(String(50))
    raw_value: Mapped[str | None] = mapped_column(String(255))
    sign: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[MappedValueStatus] = mapped_column(
        Enum(MappedValueStatus, name="nav_mapped_value_status", schema="ppkg"), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text)

    nav_task: Mapped["NavTask"] = relationship()
    source_document_version: Mapped["NavDocumentVersion | None"] = relationship()


class ExceptionSeverity(str, enum.Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


class ExceptionStatus(str, enum.Enum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"


class NavValidationException(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_validation_exceptions"

    nav_task_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_tasks.id", ondelete="CASCADE"), nullable=False
    )
    source_document_version_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_document_versions.id", ondelete="SET NULL")
    )
    workbook_filename: Mapped[str | None] = mapped_column(String(512))
    sheet_name: Mapped[str | None] = mapped_column(String(255))
    cell_reference: Mapped[str | None] = mapped_column(String(50))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[ExceptionSeverity] = mapped_column(
        Enum(ExceptionSeverity, name="nav_exception_severity", schema="ppkg"), nullable=False
    )
    status: Mapped[ExceptionStatus] = mapped_column(
        Enum(ExceptionStatus, name="nav_exception_status", schema="ppkg"),
        nullable=False,
        default=ExceptionStatus.OPEN,
    )
    resolution_comment: Mapped[str | None] = mapped_column(Text)

    nav_task: Mapped["NavTask"] = relationship()
    source_document_version: Mapped["NavDocumentVersion | None"] = relationship()


class OutputStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"


class NavOutputGeneration(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_output_generations"

    nav_task_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_tasks.id", ondelete="CASCADE"), nullable=False
    )
    generated_by_user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False
    )
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[OutputStatus] = mapped_column(
        Enum(OutputStatus, name="nav_output_status", schema="ppkg"), nullable=False, default=OutputStatus.DRAFT
    )
    document_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    pending_field_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    nav_task: Mapped["NavTask"] = relationship()

# ---- nav_review ----

class ReviewOutcome(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class NavReview(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_reviews"

    nav_task_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_tasks.id", ondelete="RESTRICT"), nullable=False
    )
    reviewer_user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False
    )
    outcome: Mapped[ReviewOutcome] = mapped_column(
        Enum(ReviewOutcome, name="review_outcome", schema="ppkg"),
        nullable=False,
        default=ReviewOutcome.PENDING,
    )
    notes: Mapped[str | None] = mapped_column(Text)
    document_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    nav_task: Mapped["NavTask"] = relationship()
    approvals: Mapped[list["NavApproval"]] = relationship(
        back_populates="nav_review", cascade="all, delete-orphan"
    )
    rejection_reasons: Mapped[list["NavRejectionReason"]] = relationship(
        back_populates="nav_review", cascade="all, delete-orphan"
    )


class NavApproval(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_approvals"

    nav_review_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_reviews.id", ondelete="RESTRICT"), nullable=False
    )
    approver_user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text)

    nav_review: Mapped["NavReview"] = relationship(back_populates="approvals")


class NavRejectionReason(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "nav_rejection_reasons"

    nav_review_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("ppkg.nav_reviews.id", ondelete="RESTRICT"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)

    nav_review: Mapped["NavReview"] = relationship(back_populates="rejection_reasons")

# ---- audit ----

class AuditLog(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "audit_logs"

    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)

    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False)
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False))
    details: Mapped[dict | None] = mapped_column(JSONB)
    ip_address: Mapped[str | None] = mapped_column(INET)



class TbMappingDecision(Base, UUIDPKMixin, TimestampMixin):
    """One partner decision on one TB account mapping. Append-only history."""

    __tablename__ = "tb_mapping_decisions"

    sequence: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    account: Mapped[str] = mapped_column(String(20), nullable=False)
    signature: Mapped[str] = mapped_column(String(64), nullable=False)
    master_version: Mapped[int] = mapped_column(Integer, nullable=False)
    decision: Mapped[str] = mapped_column(String(10), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
