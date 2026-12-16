"""Core financial entities.

Case isolation: every row carries case_id; (case_id, workspace_id) references cases, and children reference
their parent through (parent_id, case_id), so no row can be linked to a parent in another case (see models/cases.py).
Identity keys (PAN / account fingerprints) are unique per case, so the same person or account can exist in
several cases independently.

Workspace isolation is enforced by the database: every child row carries workspace_id and
references its parent through a composite (parent_id, workspace_id) foreign key, so a row
can never be linked to a parent in another workspace. Protective FKs use NO ACTION
(checked at statement end) so that deleting a workspace cascades cleanly, while deleting
an individual account/statement with dependants is refused unless the service layer
handles the dependants first (see services/deletion.py).
"""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    Integer, Numeric, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import created_ts, updated_ts, uuid_col, uuid_fk, uuid_pk
from app.models.enums import (
    FILE_STATUS, MATCH_TYPES, OWNERSHIP, RECONCILIATION, STATEMENT_STATUS, TRANSFER_STATUS, TXN_TYPE,
    VERIFICATION, ck_in,
)

MONEY = Numeric(20, 4)
WS_FK = "workspaces.workspace_id"


def case_fk(name: str):
    return ForeignKeyConstraint(["case_id", "workspace_id"], ["cases.case_id", "cases.workspace_id"], ondelete="CASCADE", name=name)


class PersonalInformation(Base):
    __tablename__ = "personal_information"
    person_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    full_name: Mapped[str | None] = mapped_column(String(255))
    normalized_name: Mapped[str | None] = mapped_column(String(255))
    pan_number: Mapped[str | None] = mapped_column(Text)  # Fernet ciphertext
    pan_fingerprint: Mapped[str | None] = mapped_column(String(128))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    address: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(String(255))
    mobile_number: Mapped[str | None] = mapped_column(String(30))
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = created_ts()
    updated_at: Mapped[datetime] = updated_ts()
    __table_args__ = (
        UniqueConstraint("person_id", "workspace_id", name="uq_person_ws"),
        UniqueConstraint("person_id", "case_id", name="uq_person_case"),
        case_fk("fk_person_case_ws"),
        Index("uq_person_case_pan_fingerprint", "case_id", "pan_fingerprint", unique=True,
              postgresql_where=text("pan_fingerprint IS NOT NULL")),
        Index("ix_person_case_name", "case_id", "normalized_name"),
        CheckConstraint(ck_in("verification_status", VERIFICATION), name="verification_status"),
    )


class Bank(Base):
    __tablename__ = "banks"
    bank_id: Mapped[uuid.UUID] = uuid_pk()
    bank_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    bank_code: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = created_ts()


class BankAccount(Base):
    __tablename__ = "bank_accounts"
    account_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    bank_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("banks.bank_id"), nullable=False, index=True)
    account_number: Mapped[str | None] = mapped_column(Text)  # Fernet ciphertext
    account_fingerprint: Mapped[str | None] = mapped_column(String(128), index=True)
    account_last4: Mapped[str | None] = mapped_column(String(4))
    is_masked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    account_type: Mapped[str | None] = mapped_column(String(50))
    customer_id: Mapped[str | None] = mapped_column(String(100))
    branch_name: Mapped[str | None] = mapped_column(String(255))
    ifsc_code: Mapped[str | None] = mapped_column(String(20))
    currency: Mapped[str | None] = mapped_column(String(3))
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = created_ts()
    updated_at: Mapped[datetime] = updated_ts()
    __table_args__ = (
        UniqueConstraint("account_id", "workspace_id", name="uq_account_ws"),
        UniqueConstraint("account_id", "case_id", name="uq_account_case"),
        case_fk("fk_account_case_ws"),
        Index("uq_account_case_fingerprint", "case_id", "account_fingerprint", unique=True,
              postgresql_where=text("account_fingerprint IS NOT NULL")),
        CheckConstraint(ck_in("verification_status", VERIFICATION), name="verification_status"),
        CheckConstraint("currency IS NULL OR currency ~ '^[A-Z]{3}$'", name="currency_iso"),
    )


class AccountHolder(Base):
    __tablename__ = "account_holders"
    holder_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    person_id: Mapped[uuid.UUID] = uuid_col(index=True)
    account_id: Mapped[uuid.UUID] = uuid_col(index=True)
    ownership_type: Mapped[str] = mapped_column(String(30), nullable=False, default="primary")
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        UniqueConstraint("person_id", "account_id", name="uq_holder_person_account"),
        ForeignKeyConstraint(["person_id", "workspace_id"], ["personal_information.person_id", "personal_information.workspace_id"],
                             ondelete="CASCADE", name="fk_holder_person_ws"),
        ForeignKeyConstraint(["account_id", "workspace_id"], ["bank_accounts.account_id", "bank_accounts.workspace_id"],
                             ondelete="CASCADE", name="fk_holder_account_ws"),
        case_fk("fk_holder_case_ws"),
        ForeignKeyConstraint(["person_id", "case_id"], ["personal_information.person_id", "personal_information.case_id"],
                             ondelete="CASCADE", name="fk_holder_person_case"),
        ForeignKeyConstraint(["account_id", "case_id"], ["bank_accounts.account_id", "bank_accounts.case_id"],
                             ondelete="CASCADE", name="fk_holder_account_case"),
        CheckConstraint(ck_in("ownership_type", OWNERSHIP), name="ownership_type"),
        CheckConstraint(ck_in("verification_status", VERIFICATION), name="verification_status"),
    )


class UploadedFile(Base):
    __tablename__ = "uploaded_files"
    file_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    batch_id: Mapped[uuid.UUID | None] = uuid_col(nullable=True, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Path inside an uploaded folder (e.g. "2024/jan/sbi.csv"); NULL for files uploaded individually.
    relative_path: Mapped[str | None] = mapped_column(String(1024))
    file_type: Mapped[str] = mapped_column(String(30), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    processing_status: Mapped[str] = mapped_column(String(30), nullable=False, default="uploaded")
    status_message: Mapped[str | None] = mapped_column(Text)
    duplicate_of_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("uploaded_files.file_id", ondelete="SET NULL"))
    ocr_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    uploaded_by: Mapped[uuid.UUID | None] = uuid_fk("users.user_id", ondelete="SET NULL", nullable=True)
    uploaded_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        UniqueConstraint("file_id", "workspace_id", name="uq_file_ws"),
        UniqueConstraint("file_id", "case_id", name="uq_file_case"),
        case_fk("fk_file_case_ws"),
        ForeignKeyConstraint(["batch_id", "case_id"], ["upload_batches.batch_id", "upload_batches.case_id"], name="fk_file_batch_case"),
        Index("ix_file_ws_hash", "workspace_id", "file_hash"),
        # Duplicate detection is by (case, file hash): one processed copy of a file per case.
        Index("uq_file_case_hash_active", "case_id", "file_hash", unique=True,
              postgresql_where=text("processing_status NOT IN ('duplicate', 'failed', 'cancelled')")),
        Index("ix_file_case_path", "case_id", "relative_path"),
        CheckConstraint(ck_in("processing_status", FILE_STATUS), name="processing_status"),
        CheckConstraint("file_size >= 0", name="file_size"),
    )


class BankStatement(Base):
    __tablename__ = "bank_statements"
    statement_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    account_id: Mapped[uuid.UUID] = uuid_col(index=True)
    file_id: Mapped[uuid.UUID] = uuid_col(index=True)
    segment_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    segment_label: Mapped[str | None] = mapped_column(String(255))
    statement_date: Mapped[date | None] = mapped_column(Date)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str | None] = mapped_column(String(3))
    opening_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    closing_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    total_transactions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_transactions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_transactions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reconciliation_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    processing_status: Mapped[str] = mapped_column(String(30), nullable=False, default="finalized")
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        UniqueConstraint("statement_id", "account_id", name="uq_statement_account"),
        UniqueConstraint("file_id", "segment_index", name="uq_statement_file_segment"),
        ForeignKeyConstraint(["account_id", "workspace_id"], ["bank_accounts.account_id", "bank_accounts.workspace_id"],
                             name="fk_statement_account_ws"),
        ForeignKeyConstraint(["file_id", "workspace_id"], ["uploaded_files.file_id", "uploaded_files.workspace_id"],
                             name="fk_statement_file_ws"),
        UniqueConstraint("statement_id", "case_id", name="uq_statement_case"),
        case_fk("fk_statement_case_ws"),
        ForeignKeyConstraint(["account_id", "case_id"], ["bank_accounts.account_id", "bank_accounts.case_id"], name="fk_statement_account_case"),
        ForeignKeyConstraint(["file_id", "case_id"], ["uploaded_files.file_id", "uploaded_files.case_id"], name="fk_statement_file_case"),
        CheckConstraint("end_date IS NULL OR start_date IS NULL OR end_date >= start_date", name="period_order"),
        CheckConstraint("total_transactions >= 0", name="total_nonneg"),
        CheckConstraint(ck_in("processing_status", STATEMENT_STATUS), name="processing_status"),
        CheckConstraint(ck_in("reconciliation_status", RECONCILIATION), name="reconciliation_status"),
    )


class Transaction(Base):
    __tablename__ = "transactions"
    transaction_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    account_id: Mapped[uuid.UUID] = uuid_col(index=True)
    statement_id: Mapped[uuid.UUID] = uuid_col(index=True)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    value_date: Mapped[date | None] = mapped_column(Date)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    debit_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    credit_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    balance: Mapped[Decimal | None] = mapped_column(MONEY)
    currency: Mapped[str | None] = mapped_column(String(3))
    reference_number: Mapped[str | None] = mapped_column(String(255))
    payment_channel: Mapped[str | None] = mapped_column(String(50))
    counterparty_name: Mapped[str | None] = mapped_column(String(255))
    transaction_type: Mapped[str] = mapped_column(String(20), nullable=False)
    transaction_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    source_order: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        UniqueConstraint("transaction_id", "workspace_id", name="uq_txn_ws"),
        UniqueConstraint("transaction_id", "case_id", name="uq_txn_case"),
        # Accounts belong to one case, so this also prevents importing a transaction twice within a case.
        UniqueConstraint("account_id", "transaction_fingerprint", name="uq_txn_account_fingerprint"),
        case_fk("fk_txn_case_ws"),
        ForeignKeyConstraint(["account_id", "case_id"], ["bank_accounts.account_id", "bank_accounts.case_id"], name="fk_txn_account_case"),
        ForeignKeyConstraint(["account_id", "workspace_id"], ["bank_accounts.account_id", "bank_accounts.workspace_id"],
                             name="fk_txn_account_ws"),
        # A transaction can only reference a statement of the *same* account.
        ForeignKeyConstraint(["statement_id", "account_id"], ["bank_statements.statement_id", "bank_statements.account_id"],
                             name="fk_txn_statement_account"),
        CheckConstraint(ck_in("transaction_type", TXN_TYPE), name="transaction_type"),
        CheckConstraint(
            "(transaction_type = 'debit' AND debit_amount IS NOT NULL AND debit_amount >= 0 AND credit_amount IS NULL) OR "
            "(transaction_type = 'credit' AND credit_amount IS NOT NULL AND credit_amount >= 0 AND debit_amount IS NULL)",
            name="amount_direction"),
        Index("ix_txn_ws_date", "workspace_id", "transaction_date"),
        Index("ix_txn_case_date", "case_id", "transaction_date"),
        Index("ix_txn_account_date", "account_id", "transaction_date"),
    )


class TransactionSource(Base):
    __tablename__ = "transaction_sources"
    source_id: Mapped[uuid.UUID] = uuid_pk()
    case_id: Mapped[uuid.UUID] = uuid_fk("cases.case_id", ondelete="CASCADE")
    transaction_id: Mapped[uuid.UUID] = uuid_fk("transactions.transaction_id", ondelete="CASCADE")
    statement_id: Mapped[uuid.UUID] = uuid_fk("bank_statements.statement_id", ondelete="CASCADE")
    source_row_number: Mapped[int | None] = mapped_column(Integer)
    source_page_number: Mapped[int | None] = mapped_column(Integer)
    match_type: Mapped[str] = mapped_column(String(20), nullable=False, default="original")
    original_record: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        UniqueConstraint("transaction_id", "statement_id", name="uq_source_txn_statement"),
        ForeignKeyConstraint(["transaction_id", "case_id"], ["transactions.transaction_id", "transactions.case_id"],
                             ondelete="CASCADE", name="fk_source_txn_case"),
        ForeignKeyConstraint(["statement_id", "case_id"], ["bank_statements.statement_id", "bank_statements.case_id"],
                             ondelete="CASCADE", name="fk_source_statement_case"),
        CheckConstraint(ck_in("match_type", MATCH_TYPES), name="match_type"),
    )


class TransferMatch(Base):
    __tablename__ = "transfer_matches"
    transfer_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    debit_transaction_id: Mapped[uuid.UUID] = uuid_col(index=True)
    credit_transaction_id: Mapped[uuid.UUID] = uuid_col(index=True)
    matching_amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    matching_reason: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False)
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        ForeignKeyConstraint(["debit_transaction_id", "workspace_id"], ["transactions.transaction_id", "transactions.workspace_id"],
                             ondelete="CASCADE", name="fk_transfer_debit_ws"),
        ForeignKeyConstraint(["credit_transaction_id", "workspace_id"], ["transactions.transaction_id", "transactions.workspace_id"],
                             ondelete="CASCADE", name="fk_transfer_credit_ws"),
        case_fk("fk_transfer_case_ws"),
        ForeignKeyConstraint(["debit_transaction_id", "case_id"], ["transactions.transaction_id", "transactions.case_id"],
                             ondelete="CASCADE", name="fk_transfer_debit_case"),
        ForeignKeyConstraint(["credit_transaction_id", "case_id"], ["transactions.transaction_id", "transactions.case_id"],
                             ondelete="CASCADE", name="fk_transfer_credit_case"),
        UniqueConstraint("debit_transaction_id", "credit_transaction_id", name="uq_transfer_pair"),
        CheckConstraint("debit_transaction_id <> credit_transaction_id", name="distinct_legs"),
        CheckConstraint("matching_amount >= 0", name="amount_nonneg"),
        CheckConstraint(ck_in("verification_status", TRANSFER_STATUS), name="verification_status"),
        Index("uq_transfer_debit_active", "debit_transaction_id", unique=True,
              postgresql_where=text("verification_status <> 'rejected'")),
        Index("uq_transfer_credit_active", "credit_transaction_id", unique=True,
              postgresql_where=text("verification_status <> 'rejected'")),
    )
