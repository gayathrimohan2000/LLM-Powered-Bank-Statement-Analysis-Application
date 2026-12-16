"""Prompt management: per-workspace custom prompt versions, prompt test runs and the LLM call log.

The default prompts are the JSON files in backend/prompts/ (version-controlled, read-only at runtime).
A workspace administrator can save custom versions; at most one version per (workspace, prompt) is active.
When none is active the file default is used. Every LLM call records which prompt version and model
version produced it in ai_call_logs (no statement content is logged)."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import created_ts, uuid_fk, uuid_pk
from app.models.enums import ck_in

WS_FK = "workspaces.workspace_id"
CALL_STATUS = ("ok", "invalid_response", "timeout", "unavailable", "error", "input_invalid")


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    version_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    prompt_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    base_version: Mapped[str] = mapped_column(String(40), nullable=False)  # file default version it was derived from
    content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    change_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_ts()
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("workspace_id", "prompt_id", "version", name="uq_prompt_version"),
        Index("uq_prompt_active", "workspace_id", "prompt_id", unique=True, postgresql_where=text("is_active")),
    )


class PromptTestRun(Base):
    __tablename__ = "prompt_test_runs"
    run_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE")
    prompt_id: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    is_draft: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    model_name: Mapped[str | None] = mapped_column(String(100))
    model_version: Mapped[str | None] = mapped_column(String(100))
    input_data: Mapped[dict | None] = mapped_column(JSONB)
    expected_output: Mapped[dict | None] = mapped_column(JSONB)
    actual_output: Mapped[dict | None] = mapped_column(JSONB)
    raw_response: Mapped[str | None] = mapped_column(Text)
    schema_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    matches_expected: Mapped[bool | None] = mapped_column(Boolean)
    comparison: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    attempts: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (Index("ix_prompt_test_ws_prompt", "workspace_id", "prompt_id", "created_at"),)


class AICallLog(Base):
    __tablename__ = "ai_call_logs"
    call_id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = uuid_fk(WS_FK, ondelete="CASCADE", index=False)
    # The case whose data was sent (NULL for workspace-level calls such as prompt tests). No FK: logs outlive cases.
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    prompt_id: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    prompt_source: Mapped[str] = mapped_column(String(20), nullable=False)  # file | custom | legacy_text | draft
    engine: Mapped[str] = mapped_column(String(20), nullable=False)  # json | legacy_text
    model_name: Mapped[str | None] = mapped_column(String(100))
    model_version: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(50))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    item_count: Mapped[int | None] = mapped_column(Integer)  # batch size for batched prompts
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = created_ts()
    __table_args__ = (
        CheckConstraint(ck_in("status", CALL_STATUS), name="call_status"),
        Index("ix_ai_call_ws_created", "workspace_id", "created_at"),
        Index("ix_ai_call_ws_prompt", "workspace_id", "prompt_id"),
    )
