"""Case lifecycle: numbering, summaries and deletion."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import (
    BankAccount, BankStatement, Case, ManualReviewItem, PersonalInformation, ProcessingJob, Transaction, UploadedFile,
)

COUNTED = {
    "persons": PersonalInformation, "accounts": BankAccount, "files": UploadedFile, "statements": BankStatement,
    "transactions": Transaction,
}


def next_case_number(db: Session) -> str:
    n = db.scalar(text("SELECT nextval('case_number_seq')"))
    return f"CASE-{n:06d}"


def summaries(db: Session, workspace_id, case_ids: list[uuid.UUID] | None = None) -> dict[uuid.UUID, dict]:
    """Per-case counts for the case list (one grouped query per table, all limited to this workspace)."""
    out: dict[uuid.UUID, dict] = {}

    def where(model, q):
        q = q.where(model.workspace_id == workspace_id)
        return q.where(model.case_id.in_(case_ids)) if case_ids is not None else q

    for key, model in COUNTED.items():
        for cid, n in db.execute(where(model, select(model.case_id, func.count()).group_by(model.case_id))):
            out.setdefault(cid, {})[key] = n
    q = select(ManualReviewItem.case_id, func.count()).where(ManualReviewItem.status == "pending").group_by(ManualReviewItem.case_id)
    for cid, n in db.execute(where(ManualReviewItem, q)):
        out.setdefault(cid, {})["open_reviews"] = n
    q = select(ProcessingJob.case_id, func.count()).where(ProcessingJob.job_status.in_(("queued", "running"))).group_by(ProcessingJob.case_id)
    for cid, n in db.execute(where(ProcessingJob, q)):
        out.setdefault(cid, {})["active_jobs"] = n
    q = select(UploadedFile.case_id, func.max(UploadedFile.uploaded_at)).group_by(UploadedFile.case_id)
    for cid, ts in db.execute(where(UploadedFile, q)):
        out.setdefault(cid, {})["last_upload_at"] = ts
    q = select(Transaction.case_id, func.min(Transaction.transaction_date), func.max(Transaction.transaction_date)).group_by(Transaction.case_id)
    for cid, d0, d1 in db.execute(where(Transaction, q)):
        out.setdefault(cid, {}).update(period_start=d0, period_end=d1)
    return out


def delete_case(db: Session, case: Case) -> dict:
    """Deletes the case and, through the case foreign keys, every row that belongs to it. Returns the counts and the
    stored file paths, which the caller removes from storage after the commit."""
    counts = summaries(db, case.workspace_id, [case.case_id]).get(case.case_id, {})
    paths = [p for p in db.scalars(select(UploadedFile.file_path).where(UploadedFile.case_id == case.case_id)) if p and p != "-"]
    db.delete(case)
    db.flush()
    return {"deleted": {k: counts.get(k, 0) for k in COUNTED}, "_file_paths": paths}
