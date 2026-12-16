import uuid
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services.analytics import Scope


def get_in_workspace(db: Session, model, pk, workspace_id):
    """Loads a row of this workspace — and, for case data in a case-bound request, of this case — or 404."""
    obj = db.get(model, pk)
    if obj is None or getattr(obj, "workspace_id", None) != workspace_id:
        raise HTTPException(404, f"{model.__name__} not found")
    case_id = db.info.get("case_id")
    if case_id is not None and hasattr(obj, "case_id") and obj.case_id != case_id:
        raise HTTPException(404, f"{model.__name__} not found")
    return obj


def page_params(page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=500)) -> tuple[int, int]:
    return page, page_size


def paginate(db: Session, q, page: int, page_size: int, scalars: bool = True):
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    rows = q.limit(page_size).offset((page - 1) * page_size)
    items = list(db.scalars(rows)) if scalars else list(db.execute(rows).mappings())
    return items, total


def scope_params(
    person_id: uuid.UUID | None = None, bank_id: uuid.UUID | None = None, account_id: uuid.UUID | None = None,
    statement_id: uuid.UUID | None = None, category_id: uuid.UUID | None = None, subcategory_id: uuid.UUID | None = None,
    merchant: str | None = Query(None, max_length=255), date_from: date | None = None, date_to: date | None = None,
    currency: str | None = Query(None, pattern=r"^([A-Z]{3}|N/A)$"), direction: str | None = Query(None, pattern="^(debit|credit)$"),
    min_amount: Decimal | None = Query(None, ge=0), max_amount: Decimal | None = Query(None, ge=0),
    search: str | None = Query(None, max_length=200), needs_review: bool | None = None, uncategorized_only: bool = False,
) -> Scope:
    return Scope(person_id=person_id, bank_id=bank_id, account_id=account_id, statement_id=statement_id, category_id=category_id,
                 subcategory_id=subcategory_id, merchant=merchant, date_from=date_from, date_to=date_to, currency=currency,
                 direction=direction, min_amount=min_amount, max_amount=max_amount, search=search, needs_review=needs_review,
                 uncategorized_only=uncategorized_only)
