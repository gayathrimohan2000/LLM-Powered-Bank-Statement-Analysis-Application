import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import created_ts, uuid_fk, uuid_pk
from app.models.enums import ROLES, ck_in


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = created_ts()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Part of every access token; raised on password change, "sign out everywhere" and deactivation,
    # which makes every token issued before that invalid at once.
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Workspace(Base):
    __tablename__ = "workspaces"
    workspace_id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    created_by: Mapped[uuid.UUID | None] = uuid_fk("users.user_id", ondelete="SET NULL", nullable=True)
    retention_days: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (CheckConstraint("retention_days IS NULL OR retention_days > 0", name="retention_positive"),)


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"
    member_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk("workspaces.workspace_id", ondelete="CASCADE")
    user_id: Mapped[uuid.UUID] = uuid_fk("users.user_id", ondelete="CASCADE")
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id"),
        CheckConstraint(ck_in("role", ROLES), name="role"),
    )
