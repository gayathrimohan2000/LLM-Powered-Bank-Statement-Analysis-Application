import uuid

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import mapped_column


def uuid_pk():
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def uuid_fk(target: str, ondelete: str = "RESTRICT", nullable: bool = False, index: bool = True):
    return mapped_column(UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), nullable=nullable, index=index)


def uuid_col(nullable: bool = False, index: bool = False):
    return mapped_column(UUID(as_uuid=True), nullable=nullable, index=index)


def created_ts():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def updated_ts():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
