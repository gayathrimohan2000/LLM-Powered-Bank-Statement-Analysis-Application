from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.case_scope import current_case
from app.models import ManualReviewItem


def create_review(db: Session, workspace_id, review_type: str, title: str, *, entity_type: str | None = None,
                  entity_id=None, file_id=None, staging_id=None, source_data: dict | None = None,
                  ai_result: dict | None = None, priority: int = 50, case_id=None) -> ManualReviewItem:
    """Idempotent: an open item for the same (type, entity) is reused and refreshed. Review items belong to the case
    being processed (the session's case unless given)."""
    case_id = case_id or current_case(db)
    if entity_id is not None:
        existing = db.scalar(select(ManualReviewItem).where(
            ManualReviewItem.workspace_id == workspace_id, ManualReviewItem.case_id == case_id, ManualReviewItem.review_type == review_type,
            ManualReviewItem.entity_id == entity_id, ManualReviewItem.status == "pending"))
        if existing:
            existing.title, existing.source_data, existing.ai_result = title, source_data, ai_result
            return existing
    item = ManualReviewItem(workspace_id=workspace_id, case_id=case_id, review_type=review_type, title=title[:255], entity_type=entity_type,
                            entity_id=entity_id, file_id=file_id, staging_id=staging_id, source_data=source_data,
                            ai_result=ai_result, priority=priority, status="pending")
    db.add(item)
    db.flush()
    return item
