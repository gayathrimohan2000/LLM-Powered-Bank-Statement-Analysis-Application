"""Cases: the unit of data isolation inside a workspace.

Every personal-information, account, statement, transaction, classification, review and job row carries
case_id and references the case through the composite (case_id, workspace_id) foreign key. Children reference
their parents through (parent_id, case_id), so the database itself refuses a link between two cases.
Identity matching (PAN, account number, file hash, transaction fingerprint) is unique per case only: the same
person, account or statement can exist independently in several cases.
"""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import created_ts, updated_ts, uuid_col, uuid_fk, uuid_pk

CASE_STATUS = ("open", "closed")


class Case(Base):
    __tablename__ = "cases"
    case_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk("workspaces.workspace_id", ondelete="CASCADE")
    # Human-readable, globally unique, generated from the case_number_seq sequence: CASE-000123
    case_number: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    created_by: Mapped[uuid.UUID | None] = uuid_fk("users.user_id", ondelete="SET NULL", nullable=True)
    created_at: Mapped[datetime] = created_ts()
    updated_at: Mapped[datetime] = updated_ts()
    __table_args__ = (
        UniqueConstraint("case_id", "workspace_id", name="uq_case_ws"),
        Index("uq_case_ws_name", "workspace_id", text("lower(name)"), unique=True),
        CheckConstraint("status IN ('open', 'closed')", name="status"),
    )


class CaseMember(Base):
    """Who may open a case. Owners and admins of the workspace see every case; everyone else sees only the cases
    they are a member of. The creator becomes a member automatically; owners and admins add or remove others."""
    __tablename__ = "case_members"
    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("cases.case_id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True,
                                               index=True)
    added_by: Mapped[uuid.UUID | None] = uuid_fk("users.user_id", ondelete="SET NULL", nullable=True)
    created_at: Mapped[datetime] = created_ts()


class UploadBatch(Base):
    """One upload action (a set of files or a whole folder) mapped to one case."""
    __tablename__ = "upload_batches"
    batch_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk("workspaces.workspace_id", ondelete="CASCADE")
    case_id: Mapped[uuid.UUID] = uuid_col(index=True)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="files")
    folder_name: Mapped[str | None] = mapped_column(String(255))
    total_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    modified_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_by: Mapped[uuid.UUID | None] = uuid_fk("users.user_id", ondelete="SET NULL", nullable=True)
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        ForeignKeyConstraint(["case_id", "workspace_id"], ["cases.case_id", "cases.workspace_id"], ondelete="CASCADE",
                             name="fk_batch_case_ws"),
        UniqueConstraint("batch_id", "case_id", name="uq_batch_case"),
        CheckConstraint("source_type IN ('files', 'folder')", name="source_type"),
    )
