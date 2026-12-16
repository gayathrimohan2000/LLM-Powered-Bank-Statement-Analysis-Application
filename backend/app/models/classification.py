import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, Numeric, String, Text,
    UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import created_ts, updated_ts, uuid_col, uuid_fk, uuid_pk
from app.models.enums import CATEGORY_TYPES, CLASSIFICATION_STATUS, DIRECTIONS, SUGGESTION_STATUS, ck_in

WS_FK = "workspaces.workspace_id"


def case_fk(name: str):
    return ForeignKeyConstraint(["case_id", "workspace_id"], ["cases.case_id", "cases.workspace_id"], ondelete="CASCADE", name=name)


class Category(Base):
    __tablename__ = "categories"
    category_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    category_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    category_type: Mapped[str] = mapped_column(String(30), nullable=False)
    allowed_direction: Mapped[str] = mapped_column(String(10), nullable=False, default="both")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        UniqueConstraint("category_id", "workspace_id", name="uq_category_ws"),
        Index("uq_category_ws_name", "workspace_id", text("lower(category_name)"), unique=True),
        CheckConstraint(ck_in("category_type", CATEGORY_TYPES), name="category_type"),
        CheckConstraint(ck_in("allowed_direction", DIRECTIONS), name="allowed_direction"),
    )


class Subcategory(Base):
    __tablename__ = "subcategories"
    subcategory_id: Mapped[uuid.UUID] = uuid_pk()
    category_id: Mapped[uuid.UUID] = uuid_fk("categories.category_id", ondelete="CASCADE")
    subcategory_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        UniqueConstraint("subcategory_id", "category_id", name="uq_subcategory_category"),
        Index("uq_subcategory_name", "category_id", text("lower(subcategory_name)"), unique=True),
    )


class TransactionClassification(Base):
    __tablename__ = "transaction_classifications"
    classification_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    transaction_id: Mapped[uuid.UUID] = uuid_col(index=True)
    category_id: Mapped[uuid.UUID] = uuid_col(index=True)
    subcategory_id: Mapped[uuid.UUID | None] = uuid_col(nullable=True, index=True)
    merchant_name: Mapped[str | None] = mapped_column(String(255))
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    classification_reason: Mapped[str] = mapped_column(Text, nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_version: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(120), nullable=False)
    classification_status: Mapped[str] = mapped_column(String(30), nullable=False)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    manually_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    classified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    classified_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        ForeignKeyConstraint(["transaction_id", "workspace_id"], ["transactions.transaction_id", "transactions.workspace_id"],
                             ondelete="CASCADE", name="fk_cls_txn_ws"),
        case_fk("fk_cls_case_ws"),
        ForeignKeyConstraint(["transaction_id", "case_id"], ["transactions.transaction_id", "transactions.case_id"],
                             ondelete="CASCADE", name="fk_cls_txn_case"),
        ForeignKeyConstraint(["category_id", "workspace_id"], ["categories.category_id", "categories.workspace_id"],
                             name="fk_cls_category_ws"),
        # Subcategory must belong to the chosen category (skipped when subcategory_id is NULL).
        ForeignKeyConstraint(["subcategory_id", "category_id"], ["subcategories.subcategory_id", "subcategories.category_id"],
                             name="fk_cls_subcategory_category"),
        CheckConstraint("confidence_score >= 0 AND confidence_score <= 1", name="confidence_range"),
        CheckConstraint(ck_in("classification_status", CLASSIFICATION_STATUS), name="classification_status"),
        Index("uq_cls_current", "transaction_id", unique=True, postgresql_where=text("is_current")),
        Index("ix_cls_ws_current", "workspace_id", "category_id", postgresql_where=text("is_current")),
        Index("ix_cls_case_current", "case_id", "category_id", postgresql_where=text("is_current")),
    )


class CategorySuggestion(Base):
    __tablename__ = "category_suggestions"
    suggestion_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    suggested_category: Mapped[str] = mapped_column(String(100), nullable=False)
    suggested_subcategory: Mapped[str | None] = mapped_column(String(100))
    category_type: Mapped[str | None] = mapped_column(String(30))
    reason: Mapped[str | None] = mapped_column(Text)
    occurrences: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    example_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transactions.transaction_id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    created_category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.category_id", ondelete="SET NULL"))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        CheckConstraint(ck_in("status", SUGGESTION_STATUS), name="status"),
        case_fk("fk_suggestion_case_ws"),
        Index("uq_suggestion_pending", "case_id", text("lower(suggested_category)"),
              text("lower(coalesce(suggested_subcategory, ''))"), unique=True, postgresql_where=text("status = 'pending'")),
    )


class ClassificationCache(Base):
    """Stores only a keyed hash of the normalised narration — never the narration itself."""
    __tablename__ = "classification_cache"
    cache_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    cache_key: Mapped[str] = mapped_column(String(128), nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(20), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("categories.category_id", ondelete="CASCADE"), nullable=False)
    subcategory_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("subcategories.subcategory_id", ondelete="SET NULL"))
    merchant_name: Mapped[str | None] = mapped_column(String(255))
    payment_channel: Mapped[str | None] = mapped_column(String(50))
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = created_ts()
    updated_at: Mapped[datetime] = updated_ts()
    __table_args__ = (
        UniqueConstraint("case_id", "cache_key", name="uq_cache_case_key"),
        case_fk("fk_cache_case_ws"),
        CheckConstraint(ck_in("source", ("ai_validated", "manual")), name="source"),
    )
