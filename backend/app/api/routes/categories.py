import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.common import get_in_workspace
from app.core.deps import WorkspaceContext, require, require_case
from app.db.session import get_db
from app.models import Category, CategorySuggestion, ManualReviewItem, Subcategory, TransactionClassification
from app.schemas.api import (
    CategoryCreate, CategoryOut, CategoryUpdate, SubcategoryCreate, SubcategoryOut, SuggestionDecision, SuggestionOut,
)
from app.services import audit
from app.services.review import ReviewError, approve_suggestion

router = APIRouter(prefix="/categories", tags=["Category management"])


def _out(db: Session, c: Category) -> CategoryOut:
    subs = db.scalars(select(Subcategory).where(Subcategory.category_id == c.category_id).order_by(Subcategory.subcategory_name))
    return CategoryOut(**{k: getattr(c, k) for k in CategoryOut.model_fields if k != "subcategories"},
                       subcategories=[SubcategoryOut.model_validate(s) for s in subs])


@router.get("", response_model=list[CategoryOut])
def list_categories(include_inactive: bool = True, ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    q = select(Category).where(Category.workspace_id == ctx.workspace_id)
    if not include_inactive:
        q = q.where(Category.is_active.is_(True))
    return [_out(db, c) for c in db.scalars(q.order_by(Category.category_name))]


@router.post("", response_model=CategoryOut, status_code=201)
def create_category(body: CategoryCreate, ctx: WorkspaceContext = Depends(require("manage_categories")), db: Session = Depends(get_db)):
    c = Category(workspace_id=ctx.workspace_id, is_active=True, **body.model_dump())
    db.add(c)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A category with this name already exists")
    audit.log_ctx(db, ctx, "category.create", entity_type="category", entity_id=c.category_id, after=body.model_dump())
    db.commit()
    return _out(db, c)


@router.patch("/{category_id}", response_model=CategoryOut)
def update_category(category_id: uuid.UUID, body: CategoryUpdate, ctx: WorkspaceContext = Depends(require("manage_categories")),
                    db: Session = Depends(get_db)):
    c = get_in_workspace(db, Category, category_id, ctx.workspace_id)
    data = body.model_dump(exclude_unset=True)
    if c.category_name == "Uncategorized" and (data.get("is_active") is False or "category_name" in data):
        raise HTTPException(400, "'Uncategorized' is required by the classifier and cannot be renamed or disabled")
    before = audit.snapshot(c, ["category_name", "category_type", "allowed_direction", "is_active", "description"])
    for k, v in data.items():
        setattr(c, k, v)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A category with this name already exists")
    audit.log_ctx(db, ctx, "category.update", entity_type="category", entity_id=category_id, before=before, after=data)
    db.commit()
    return _out(db, c)


@router.delete("/{category_id}", status_code=204, summary="Delete an unused category (used ones can only be deactivated)")
def delete_category(category_id: uuid.UUID, ctx: WorkspaceContext = Depends(require("manage_categories")), db: Session = Depends(get_db)):
    c = get_in_workspace(db, Category, category_id, ctx.workspace_id)
    used = db.scalar(select(func.count()).select_from(TransactionClassification).where(TransactionClassification.category_id == category_id))
    if used or c.category_name == "Uncategorized":
        raise HTTPException(409, "Category is in use (classification history is preserved); deactivate it instead")
    audit.log_ctx(db, ctx, "category.delete", entity_type="category", entity_id=category_id, before={"name": c.category_name})
    db.delete(c)
    db.commit()


@router.post("/{category_id}/subcategories", response_model=CategoryOut, status_code=201)
def add_subcategory(category_id: uuid.UUID, body: SubcategoryCreate, ctx: WorkspaceContext = Depends(require("manage_categories")),
                    db: Session = Depends(get_db)):
    c = get_in_workspace(db, Category, category_id, ctx.workspace_id)
    db.add(Subcategory(category_id=c.category_id, **body.model_dump()))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Subcategory already exists")
    audit.log_ctx(db, ctx, "subcategory.create", entity_type="category", entity_id=category_id, after=body.model_dump())
    db.commit()
    return _out(db, c)


@router.delete("/{category_id}/subcategories/{subcategory_id}", response_model=CategoryOut)
def delete_subcategory(category_id: uuid.UUID, subcategory_id: uuid.UUID, ctx: WorkspaceContext = Depends(require("manage_categories")),
                       db: Session = Depends(get_db)):
    c = get_in_workspace(db, Category, category_id, ctx.workspace_id)
    s = db.get(Subcategory, subcategory_id)
    if not s or s.category_id != c.category_id:
        raise HTTPException(404, "Subcategory not found")
    if db.scalar(select(func.count()).select_from(TransactionClassification).where(TransactionClassification.subcategory_id == subcategory_id)):
        raise HTTPException(409, "Subcategory is used by classifications and cannot be deleted")
    db.delete(s)
    audit.log_ctx(db, ctx, "subcategory.delete", entity_type="category", entity_id=category_id, before={"name": s.subcategory_name})
    db.commit()
    return _out(db, c)


@router.get("/suggestions", response_model=list[SuggestionOut], summary="AI-suggested categories awaiting approval")
def suggestions(status: str = "pending", ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return [SuggestionOut.model_validate(s) for s in db.scalars(
        select(CategorySuggestion).where(CategorySuggestion.workspace_id == ctx.workspace_id, CategorySuggestion.status == status)
        .order_by(CategorySuggestion.occurrences.desc()))]


@router.post("/suggestions/{suggestion_id}", response_model=SuggestionOut)
def decide_suggestion(suggestion_id: uuid.UUID, body: SuggestionDecision, ctx: WorkspaceContext = Depends(require_case("manage_categories")),
                      db: Session = Depends(get_db)):
    s = get_in_workspace(db, CategorySuggestion, suggestion_id, ctx.workspace_id)
    if s.status != "pending":
        raise HTTPException(409, "Suggestion already decided")
    if body.action == "approve":
        try:
            approve_suggestion(db, ctx.workspace_id, s, ctx.user.user_id, body.model_dump(exclude_none=True, mode="json"))
        except ReviewError as exc:
            raise HTTPException(422, str(exc))
    else:
        s.status, s.reviewed_by = "rejected", ctx.user.user_id
    for item in db.scalars(select(ManualReviewItem).where(ManualReviewItem.entity_id == suggestion_id, ManualReviewItem.status == "pending")):
        item.status, item.resolved_by = ("approved" if body.action == "approve" else "rejected"), ctx.user.user_id
    audit.log_ctx(db, ctx, f"category_suggestion.{body.action}", entity_type="category_suggestion", entity_id=suggestion_id,
                  after=body.model_dump(mode="json"))
    db.commit()
    return SuggestionOut.model_validate(s)
