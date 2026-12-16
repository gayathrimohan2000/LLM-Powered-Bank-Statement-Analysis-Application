import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import get_in_workspace, page_params, paginate
from app.api.routes.files import start_job
from app.core.deps import WorkspaceContext, require_case
from app.db.session import get_db
from app.models import ManualReviewItem, UploadedFile
from app.schemas.api import Page, ReviewOut, ReviewResolveIn
from app.services.review import ACTIONS, ReviewError, resolve
from app.services.ingestion import file_status_rollup
from app.workers.tasks import create_job

router = APIRouter(prefix="/review", tags=["Manual review"])


def _out(item: ManualReviewItem) -> ReviewOut:
    r = ReviewOut.model_validate(item)
    r.allowed_actions = ACTIONS.get(item.review_type, []) + ["dismiss"] if item.status == "pending" else []
    return r


@router.get("", response_model=Page[ReviewOut])
def list_reviews(status: str = "pending", review_type: str | None = None, file_id: uuid.UUID | None = None, pg=Depends(page_params),
                 ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    q = select(ManualReviewItem).where(ManualReviewItem.workspace_id == ctx.workspace_id)
    if status != "all":
        q = q.where(ManualReviewItem.status == status)
    if review_type:
        q = q.where(ManualReviewItem.review_type == review_type)
    if file_id:
        q = q.where(ManualReviewItem.file_id == file_id)
    items, total = paginate(db, q.order_by(ManualReviewItem.priority, ManualReviewItem.created_at), *pg)
    return Page(items=[_out(i) for i in items], total=total, page=pg[0], page_size=pg[1])


@router.get("/stats", summary="Open review items per type")
def review_stats(ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    rows = db.execute(select(ManualReviewItem.review_type, func.count()).where(
        ManualReviewItem.workspace_id == ctx.workspace_id, ManualReviewItem.status == "pending").group_by(ManualReviewItem.review_type))
    return {t: n for t, n in rows}


@router.get("/{review_id}", response_model=ReviewOut)
def get_review(review_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return _out(get_in_workspace(db, ManualReviewItem, review_id, ctx.workspace_id))


@router.post("/{review_id}/resolve", response_model=ReviewOut,
             summary="Approve / reject / correct a review item. Allowed actions are listed on each item.")
def resolve_review(review_id: uuid.UUID, body: ReviewResolveIn, ctx: WorkspaceContext = Depends(require_case("review")),
                   db: Session = Depends(get_db)):
    item = get_in_workspace(db, ManualReviewItem, review_id, ctx.workspace_id)
    if body.action != "dismiss" and body.action not in ACTIONS.get(item.review_type, []):
        raise HTTPException(422, f"Action must be one of {ACTIONS.get(item.review_type, []) + ['dismiss']}")
    try:
        result = resolve(db, ctx, item, body.action, body.payload)
    except ReviewError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    # follow-up background work
    if result.get("enqueue_classification_for_file"):
        f = db.get(UploadedFile, uuid.UUID(result["enqueue_classification_for_file"]))
        file_status_rollup(db, f)
        f.processing_status = "classifying"
        start_job(db, create_job(db, ctx.workspace_id, "classification", file_id=f.file_id))
    elif result.get("enqueue_classification_for_statement"):
        start_job(db, create_job(db, ctx.workspace_id, "classification", statement_id=uuid.UUID(result["enqueue_classification_for_statement"])))
    elif result.get("retry_file"):
        f = db.get(UploadedFile, uuid.UUID(result["retry_file"]))
        f.processing_status = "queued"
        start_job(db, create_job(db, ctx.workspace_id, "extraction", file_id=f.file_id))
    db.commit()
    return _out(item)
