import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class Message(BaseModel):
    detail: str


# ------------------------------------------------------------------ auth / users

class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=10, max_length=128)
    workspace_name: str = Field("My Workspace", min_length=1, max_length=150)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(ORM):
    user_id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class WorkspaceOut(BaseModel):
    workspace_id: uuid.UUID
    name: str
    role: str
    retention_days: int | None = None
    # what this role may do here (the backend enforces it; the UI uses it to show only usable menus and buttons)
    permissions: list[str] = []

    @model_validator(mode="after")
    def _fill_permissions(self):
        if not self.permissions:
            from app.core.deps import permissions_for
            self.permissions = permissions_for(self.role)
        return self


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    workspaces: list[WorkspaceOut]


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=150)
    retention_days: int | None = Field(None, gt=0)


Role = Literal["owner", "admin", "analyst", "reviewer", "viewer"]


class MemberOut(BaseModel):
    case_count: int = 0  # cases the member created or belongs to (owners and admins see all cases anyway)
    member_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class DirectoryEntry(BaseModel):
    """A colleague in the workspace as every member sees them (for the member filter on the Cases page)."""
    user_id: uuid.UUID
    full_name: str
    role: str
    is_active: bool


class MemberCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str | None = Field(None, min_length=10, max_length=128, description="Required when the user does not exist yet")
    role: Role = "viewer"


class MemberUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


# ------------------------------------------------------------------ files / jobs

class FileOut(ORM):
    file_id: uuid.UUID
    case_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    file_name: str
    relative_path: str | None = None
    file_type: str
    file_size: int
    file_hash: str
    processing_status: str
    status_message: str | None
    duplicate_of_file_id: uuid.UUID | None
    ocr_used: bool
    page_count: int | None
    uploaded_at: datetime


class UploadResult(BaseModel):
    file_name: str
    accepted: bool
    file: FileOut | None = None
    job_id: uuid.UUID | None = None
    error: str | None = None
    relative_path: str | None = None
    # new | modified (same path, different content) | skipped (identical file already in this case) | duplicate | rejected
    # | needs_password (protected PDF sent without, or with a wrong, password; not stored)
    outcome: str | None = None


class BatchOut(ORM):
    batch_id: uuid.UUID
    case_id: uuid.UUID
    source_type: str
    folder_name: str | None
    total_files: int
    new_files: int
    modified_files: int
    skipped_files: int
    rejected_files: int
    created_at: datetime


class FolderUploadOut(BaseModel):
    batch: BatchOut
    results: list[UploadResult]


# ------------------------------------------------------------------ cases

class CaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=4000)


class CaseUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=4000)
    status: Literal["open", "closed"] | None = None


class CaseCounts(BaseModel):
    persons: int = 0
    accounts: int = 0
    files: int = 0
    statements: int = 0
    transactions: int = 0
    open_reviews: int = 0
    active_jobs: int = 0
    last_upload_at: datetime | None = None
    period_start: date | None = None
    period_end: date | None = None


class CaseUserOut(BaseModel):
    user_id: uuid.UUID
    full_name: str
    email: str
    role: str | None = None  # role in the workspace (None if no longer a member)


class CaseOut(ORM):
    case_id: uuid.UUID
    case_number: str
    name: str
    description: str | None
    status: str
    created_by: uuid.UUID | None
    created_by_name: str | None = None
    created_at: datetime
    updated_at: datetime
    counts: CaseCounts = CaseCounts()
    members: list[CaseUserOut] = []  # its creator (and anyone given it before every member saw every case)


class JobOut(ORM):
    job_id: uuid.UUID
    file_id: uuid.UUID | None
    statement_id: uuid.UUID | None
    job_type: str
    job_status: str
    total_records: int
    processed_records: int
    failed_records: int
    progress_message: str | None
    error_message: str | None
    cancel_requested: bool
    attempts: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class SegmentStatus(BaseModel):
    segment_index: int
    label: str | None
    status: str
    extraction_mode: str
    transaction_count: int
    holders: list[str | None]
    bank_name: str | None
    account_number_masked: str | None
    warnings: list[str]
    error_count: int
    statement_id: uuid.UUID | None


class FileStatusOut(BaseModel):
    file: FileOut
    jobs: list[JobOut]
    segments: list[SegmentStatus]
    transactions_extracted: int
    transactions_new: int
    transactions_classified: int
    open_reviews: int


# ------------------------------------------------------------------ entities

class PersonOut(BaseModel):
    person_id: uuid.UUID
    full_name: str | None
    pan_masked: str | None
    date_of_birth: date | None
    address: str | None
    email: str | None
    mobile_number: str | None
    verification_status: str
    account_count: int = 0
    created_at: datetime
    updated_at: datetime


class PersonUpdate(BaseModel):
    full_name: str | None = Field(None, max_length=255)
    pan_number: str | None = None
    date_of_birth: date | None = None
    address: str | None = None
    email: str | None = Field(None, max_length=255)
    mobile_number: str | None = Field(None, max_length=30)
    verification_status: Literal["verified", "pending_review", "rejected"] | None = None


class HolderOut(BaseModel):
    holder_id: uuid.UUID
    person_id: uuid.UUID
    full_name: str | None
    ownership_type: str
    verification_status: str


class AccountOut(BaseModel):
    account_id: uuid.UUID
    bank_id: uuid.UUID
    bank_name: str
    account_number_masked: str | None
    is_masked: bool
    account_type: str | None
    customer_id: str | None
    branch_name: str | None
    ifsc_code: str | None
    currency: str | None
    verification_status: str
    holders: list[HolderOut] = []
    statement_count: int = 0
    transaction_count: int = 0
    created_at: datetime


class AccountUpdate(BaseModel):
    account_type: str | None = Field(None, max_length=50)
    branch_name: str | None = Field(None, max_length=255)
    customer_id: str | None = Field(None, max_length=100)
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")
    verification_status: Literal["verified", "pending_review", "rejected"] | None = None


class HolderCreate(BaseModel):
    person_id: uuid.UUID
    ownership_type: Literal["primary", "joint"] = "joint"


class StatementOut(BaseModel):
    statement_id: uuid.UUID
    account_id: uuid.UUID
    file_id: uuid.UUID
    file_name: str
    bank_name: str
    account_last4: str | None
    segment_label: str | None
    start_date: date | None
    end_date: date | None
    statement_date: date | None
    currency: str | None
    opening_balance: Decimal | None
    closing_balance: Decimal | None
    total_transactions: int
    new_transactions: int
    duplicate_transactions: int
    reconciliation_status: str
    processing_status: str
    created_at: datetime


class TransactionOut(BaseModel):
    transaction_id: uuid.UUID
    account_id: uuid.UUID
    statement_id: uuid.UUID
    bank_name: str | None = None
    account_last4: str | None = None
    transaction_date: date
    description: str
    debit_amount: Decimal | None
    credit_amount: Decimal | None
    balance: Decimal | None
    currency: str | None
    reference_number: str | None
    payment_channel: str | None
    counterparty_name: str | None
    transaction_type: str
    category_id: uuid.UUID | None
    category_name: str | None
    subcategory_id: uuid.UUID | None
    subcategory_name: str | None
    merchant_name: str | None
    confidence_score: Decimal | None
    needs_review: bool | None
    manually_verified: bool | None
    is_internal: bool


class SourceOut(BaseModel):
    source_id: uuid.UUID
    statement_id: uuid.UUID
    file_name: str
    source_row_number: int | None
    source_page_number: int | None
    match_type: str
    original_record: dict


class ClassificationOut(ORM):
    classification_id: uuid.UUID
    category_id: uuid.UUID
    subcategory_id: uuid.UUID | None
    merchant_name: str | None
    confidence_score: Decimal
    classification_reason: str
    model_name: str
    model_version: str | None
    prompt_version: str
    classification_status: str
    needs_review: bool
    manually_verified: bool
    is_current: bool
    classified_at: datetime


class TransactionDetail(BaseModel):
    transaction: TransactionOut
    sources: list[SourceOut]
    classifications: list[ClassificationOut]
    transfer: dict | None


class ManualClassifyIn(BaseModel):
    category_id: uuid.UUID
    subcategory_id: uuid.UUID | None = None
    merchant: str | None = Field(None, max_length=255)
    note: str | None = Field(None, max_length=1000)


class ReclassifyIn(BaseModel):
    transaction_ids: list[uuid.UUID] | None = Field(None, max_length=5000)
    statement_id: uuid.UUID | None = None
    include_ai_classified: bool = Field(False, description="Also re-run AI on non-manual classified transactions")


# ------------------------------------------------------------------ categories

class SubcategoryOut(ORM):
    subcategory_id: uuid.UUID
    category_id: uuid.UUID
    subcategory_name: str
    description: str | None


class CategoryOut(ORM):
    category_id: uuid.UUID
    category_name: str
    description: str | None
    category_type: str
    allowed_direction: str
    is_active: bool
    is_system: bool
    subcategories: list[SubcategoryOut] = []


CategoryType = Literal["income", "expense", "liability", "business", "investment", "transfer", "cash", "refund", "neutral"]


class CategoryCreate(BaseModel):
    category_name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    category_type: CategoryType
    allowed_direction: Literal["debit", "credit", "both"] = "both"


class CategoryUpdate(BaseModel):
    category_name: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = None
    category_type: CategoryType | None = None
    allowed_direction: Literal["debit", "credit", "both"] | None = None
    is_active: bool | None = None


class SubcategoryCreate(BaseModel):
    subcategory_name: str = Field(min_length=1, max_length=100)
    description: str | None = None


class SuggestionOut(ORM):
    suggestion_id: uuid.UUID
    suggested_category: str
    suggested_subcategory: str | None
    reason: str | None
    occurrences: int
    status: str
    example_transaction_id: uuid.UUID | None
    created_at: datetime


class SuggestionDecision(BaseModel):
    action: Literal["approve", "reject"]
    name: str | None = Field(None, max_length=100)
    parent_category_id: uuid.UUID | None = None
    category_type: CategoryType | None = None
    allowed_direction: Literal["debit", "credit", "both"] | None = None


# ------------------------------------------------------------------ review

class ReviewOut(ORM):
    review_id: uuid.UUID
    review_type: str
    entity_type: str | None
    entity_id: uuid.UUID | None
    file_id: uuid.UUID | None
    staging_id: uuid.UUID | None
    title: str
    source_data: dict | None
    ai_result: dict | None
    priority: int
    status: str
    resolution: dict | None
    resolved_at: datetime | None
    created_at: datetime
    allowed_actions: list[str] = []


class ReviewResolveIn(BaseModel):
    action: str = Field(min_length=1, max_length=40)
    payload: dict[str, Any] = Field(default_factory=dict)


# ------------------------------------------------------------------ AI

class AISettingsOut(ORM):
    model_name: str
    temperature: Decimal
    num_ctx: int
    review_threshold: Decimal
    transfer_threshold: Decimal
    batch_size: int
    max_concurrency: int
    request_timeout_seconds: int
    max_retries: int
    chunk_size_lines: int
    enable_cache: bool
    prompt_engine: str
    updated_at: datetime


class AISettingsIn(BaseModel):
    model_name: str | None = Field(None, min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._:/\-]+$")
    temperature: Decimal | None = Field(None, ge=0, le=2)
    num_ctx: int | None = Field(None, ge=2048, le=131072)
    review_threshold: Decimal | None = Field(None, ge=0, le=1)
    transfer_threshold: Decimal | None = Field(None, ge=0, le=1)
    batch_size: int | None = Field(None, ge=1, le=50)
    max_concurrency: int | None = Field(None, ge=1, le=8)
    request_timeout_seconds: int | None = Field(None, ge=10, le=3600)
    max_retries: int | None = Field(None, ge=0, le=5)
    chunk_size_lines: int | None = Field(None, ge=10, le=200)
    enable_cache: bool | None = None
    prompt_engine: Literal["json", "legacy_text"] | None = None


class ChatIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class BenchmarkOut(ORM):
    benchmark_id: uuid.UUID
    model_name: str
    sample_size: int
    category_accuracy: Decimal | None
    avg_latency_ms: int | None
    total_seconds: Decimal | None
    model_memory_mb: int | None
    details: dict | None
    created_at: datetime


class AuditOut(ORM):
    audit_id: uuid.UUID
    case_id: uuid.UUID | None = None
    user_id: uuid.UUID | None
    action: str
    entity_type: str | None
    entity_id: uuid.UUID | None
    before_data: dict | None
    after_data: dict | None
    ip_address: str | None
    created_at: datetime
