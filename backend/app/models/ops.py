import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, Numeric, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import created_ts, updated_ts, uuid_col, uuid_fk, uuid_pk
from app.models.enums import JOB_STATUS, JOB_TYPES, REVIEW_STATUS, REVIEW_TYPES, STAGING_STATUS, ck_in

WS_FK = "workspaces.workspace_id"


def case_fk(name: str):
    return ForeignKeyConstraint(["case_id", "workspace_id"], ["cases.case_id", "cases.workspace_id"], ondelete="CASCADE", name=name)


def file_case_fk(name: str):
    return ForeignKeyConstraint(["file_id", "case_id"], ["uploaded_files.file_id", "uploaded_files.case_id"], ondelete="CASCADE", name=name)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    job_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    file_id: Mapped[uuid.UUID | None] = uuid_fk("uploaded_files.file_id", ondelete="CASCADE", nullable=True)
    statement_id: Mapped[uuid.UUID | None] = uuid_fk("bank_statements.statement_id", ondelete="SET NULL", nullable=True)
    job_type: Mapped[str] = mapped_column(String(30), nullable=False)
    celery_task_id: Mapped[str | None] = mapped_column(String(155))
    total_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    job_status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    progress_message: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = created_ts()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint(ck_in("job_type", JOB_TYPES), name="job_type"),
        CheckConstraint(ck_in("job_status", JOB_STATUS), name="job_status"),
        CheckConstraint("processed_records >= 0 AND failed_records >= 0 AND total_records >= 0", name="counts_nonneg"),
        Index("ix_job_ws_status", "workspace_id", "job_status"),
        Index("ix_job_case_status", "case_id", "job_status"),
        case_fk("fk_job_case_ws"),
        file_case_fk("fk_job_file_case"),
    )


class ExtractionStaging(Base):
    """One row per logical statement segment found in a file, before finalisation.

    ``entities_encrypted`` holds personal + account information (PAN, account number)
    as Fernet ciphertext of a JSON document.
    """
    __tablename__ = "extraction_staging"
    staging_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    file_id: Mapped[uuid.UUID] = uuid_fk("uploaded_files.file_id", ondelete="CASCADE")
    segment_index: Mapped[int] = mapped_column(Integer, nullable=False)
    segment_label: Mapped[str | None] = mapped_column(String(255))
    extraction_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="extracted")
    structure: Mapped[dict | None] = mapped_column(JSONB)
    entities_encrypted: Mapped[str | None] = mapped_column(Text)
    # {prompt_id: version, ..., "model": name, "model_version": digest, "engine": json|legacy_text}
    ai_provenance: Mapped[dict | None] = mapped_column(JSONB)
    # Validated relationship_identification suggestions (refs already resolved to ids by the backend)
    relationship_suggestions: Mapped[dict | None] = mapped_column(JSONB)
    statement_info: Mapped[dict | None] = mapped_column(JSONB)
    transactions: Mapped[list | None] = mapped_column(JSONB)
    transaction_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_rows: Mapped[list | None] = mapped_column(JSONB)
    validation_errors: Mapped[list | None] = mapped_column(JSONB)
    warnings: Mapped[list | None] = mapped_column(JSONB)
    statement_id: Mapped[uuid.UUID | None] = uuid_fk("bank_statements.statement_id", ondelete="SET NULL", nullable=True)
    created_at: Mapped[datetime] = created_ts()
    updated_at: Mapped[datetime] = updated_ts()
    __table_args__ = (
        UniqueConstraint("file_id", "segment_index", name="uq_staging_file_segment"),
        CheckConstraint(ck_in("status", STAGING_STATUS), name="status"),
        CheckConstraint(ck_in("extraction_mode", ("table", "text")), name="mode"),
        case_fk("fk_staging_case_ws"),
        file_case_fk("fk_staging_file_case"),
    )


class ManualReviewItem(Base):
    __tablename__ = "manual_review_queue"
    review_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    review_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    file_id: Mapped[uuid.UUID | None] = uuid_fk("uploaded_files.file_id", ondelete="CASCADE", nullable=True)
    staging_id: Mapped[uuid.UUID | None] = uuid_fk("extraction_staging.staging_id", ondelete="CASCADE", nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_data: Mapped[dict | None] = mapped_column(JSONB)
    ai_result: Mapped[dict | None] = mapped_column(JSONB)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    resolution: Mapped[dict | None] = mapped_column(JSONB)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        CheckConstraint(ck_in("review_type", REVIEW_TYPES), name="review_type"),
        CheckConstraint(ck_in("status", REVIEW_STATUS), name="status"),
        Index("ix_review_ws_status_type", "workspace_id", "status", "review_type"),
        Index("ix_review_case_status_type", "case_id", "status", "review_type"),
        case_fk("fk_review_case_ws"),
        file_case_fk("fk_review_file_case"),
        # At most one open review item per (type, entity) — makes reprocessing idempotent.
        Index("uq_review_open_entity", "workspace_id", "review_type", "entity_id", unique=True,
              postgresql_where=text("status = 'pending' AND entity_id IS NOT NULL")),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"
    audit_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID | None] = uuid_fk(WS_FK, ondelete="CASCADE", nullable=True)
    # Kept (SET NULL) when the case is deleted, so the deletion itself stays auditable.
    case_id: Mapped[uuid.UUID | None] = uuid_fk("cases.case_id", ondelete="SET NULL", nullable=True)
    user_id: Mapped[uuid.UUID | None] = uuid_fk("users.user_id", ondelete="SET NULL", nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(50))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    before_data: Mapped[dict | None] = mapped_column(JSONB)
    after_data: Mapped[dict | None] = mapped_column(JSONB)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (Index("ix_audit_ws_created", "workspace_id", "created_at"),)


class AIModelSetting(Base):
    __tablename__ = "ai_model_settings"
    setting_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(WS_FK, ondelete="CASCADE"), nullable=False, unique=True)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    temperature: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=Decimal("0.0"))
    num_ctx: Mapped[int] = mapped_column(Integer, nullable=False, default=8192)
    review_threshold: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=Decimal("0.70"))
    transfer_threshold: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=Decimal("0.75"))
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    max_concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    request_timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    chunk_size_lines: Mapped[int] = mapped_column(Integer, nullable=False, default=40)
    enable_cache: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # json = structured JSON prompts (backend/prompts); legacy_text = frozen plain-text baseline, for A/B evaluation only
    prompt_engine: Mapped[str] = mapped_column(String(20), nullable=False, default="json", server_default="json")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = updated_ts()
    __table_args__ = (
        CheckConstraint("temperature >= 0 AND temperature <= 2", name="temperature"),
        CheckConstraint("review_threshold >= 0 AND review_threshold <= 1", name="review_threshold"),
        CheckConstraint("transfer_threshold >= 0 AND transfer_threshold <= 1", name="transfer_threshold"),
        CheckConstraint("batch_size BETWEEN 1 AND 50", name="batch_size"),
        CheckConstraint("max_concurrency BETWEEN 1 AND 8", name="max_concurrency"),
        CheckConstraint("chunk_size_lines BETWEEN 10 AND 200", name="chunk_size"),
        CheckConstraint("prompt_engine IN ('json', 'legacy_text')", name="prompt_engine"),
    )


class ModelBenchmark(Base):
    __tablename__ = "model_benchmarks"
    benchmark_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False)
    category_accuracy: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    avg_latency_ms: Mapped[int | None] = mapped_column(Integer)
    total_seconds: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    model_memory_mb: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_ts()
