import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog

SENSITIVE_KEYS = {"pan_number", "account_number", "password", "password_hash", "entities_encrypted"}


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("***" if k in SENSITIVE_KEYS and v else _clean(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def log(db: Session, action: str, *, workspace_id=None, user_id=None, entity_type: str | None = None,
        entity_id=None, before: dict | None = None, after: dict | None = None, ip: str | None = None, case_id=None) -> None:
    if case_id is None:
        case_id = db.info.get("case_id")
    db.add(AuditLog(workspace_id=workspace_id, case_id=case_id, user_id=user_id, action=action, entity_type=entity_type,
                    entity_id=entity_id, before_data=_clean(before) if before else None,
                    after_data=_clean(after) if after else None, ip_address=ip))


def log_ctx(db: Session, ctx, action: str, **kw) -> None:
    kw.setdefault("case_id", getattr(ctx, "case_id", None))
    log(db, action, workspace_id=ctx.workspace_id, user_id=ctx.user.user_id, ip=ctx.ip, **kw)


def snapshot(obj, fields: list[str]) -> dict:
    return {f: getattr(obj, f) for f in fields}
