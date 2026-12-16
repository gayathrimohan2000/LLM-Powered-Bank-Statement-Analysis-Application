import hashlib
import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import get_in_workspace, page_params, paginate
from app.core.config import get_settings
from app.core.crypto import mask
from app.core.deps import WorkspaceContext, require
from app.db.session import get_db
from app.models import (
    BankStatement, ExtractionStaging, ManualReviewItem, ProcessingJob, Transaction, TransactionClassification, TransactionSource,
    UploadedFile,
)
from app.schemas.api import FileOut, FileStatusOut, JobOut, Page, SegmentStatus, UploadResult
from app.services import audit, deletion, storage
from app.services.extraction.document import ExtractionError
from app.services.extraction.parsers import detect_file_type
from app.services.ingestion import staging_entities
from app.workers.tasks import create_job, enqueue

router = APIRouter(prefix="/files", tags=["Uploaded statements"])
log = logging.getLogger(__name__)
CHUNK = 1024 * 1024


def start_job(db: Session, job: ProcessingJob) -> None:
    """Commit first so the worker can see the job, then enqueue."""
    db.commit()
    try:
        enqueue(job)
    except Exception as exc:  # broker down: surface a retryable failure instead of silently dropping work
        log.error("enqueue failed: %s", exc)
        job.job_status, job.error_message = "failed", "Task queue unavailable; retry later"
        if job.file_id and job.job_type == "extraction":
            f = db.get(UploadedFile, job.file_id)
            f.processing_status, f.status_message = "failed", "Task queue unavailable; retry later"
    db.commit()


@router.post("/upload", response_model=list[UploadResult], status_code=status.HTTP_201_CREATED,
             summary="Upload one or more statements; each file is validated and processed independently")
async def upload(files: list[UploadFile] = File(...), ctx: WorkspaceContext = Depends(require("upload")), db: Session = Depends(get_db)):
    s = get_settings()
    if len(files) > s.max_files_per_upload:
        raise HTTPException(413, f"At most {s.max_files_per_upload} files per upload")
    results: list[UploadResult] = []
    limit = s.max_upload_mb * 1024 * 1024
    for up in files:
        name = (up.filename or "unnamed").replace("\\", "/").split("/")[-1][:255]
        data = bytearray()
        too_big = False
        while chunk := await up.read(CHUNK):
            data.extend(chunk)
            if len(data) > limit:
                too_big = True
                break
        if too_big:
            results.append(UploadResult(file_name=name, accepted=False, error=f"File exceeds {s.max_upload_mb} MB"))
            continue
        try:
            ftype = detect_file_type(name, bytes(data))
        except ExtractionError as exc:
            results.append(UploadResult(file_name=name, accepted=False, error=exc.message))
            continue
        digest = hashlib.sha256(data).hexdigest()
        dup = db.scalar(select(UploadedFile).where(UploadedFile.workspace_id == ctx.workspace_id, UploadedFile.file_hash == digest,
                                                   UploadedFile.processing_status.not_in(("duplicate", "failed", "cancelled")))
                        .order_by(UploadedFile.uploaded_at))
        file_id = uuid.uuid4()
        if dup:
            f = UploadedFile(file_id=file_id, workspace_id=ctx.workspace_id, file_name=name, file_type=ftype, file_path="-",
                             file_hash=digest, file_size=len(data), processing_status="duplicate", duplicate_of_file_id=dup.file_id,
                             status_message=f"Identical to '{dup.file_name}' uploaded earlier; not processed again",
                             uploaded_by=ctx.user.user_id)
            db.add(f)
            audit.log_ctx(db, ctx, "file.upload_duplicate", entity_type="file", entity_id=file_id, after={"duplicate_of": dup.file_id})
            db.commit()
            results.append(UploadResult(file_name=name, accepted=False, file=FileOut.model_validate(f), error=f.status_message))
            continue
        path = storage.save(ctx.workspace_id, file_id, bytes(data))
        f = UploadedFile(file_id=file_id, workspace_id=ctx.workspace_id, file_name=name, file_type=ftype, file_path=path,
                         file_hash=digest, file_size=len(data), processing_status="queued", uploaded_by=ctx.user.user_id)
        db.add(f)
        db.flush()
        job = create_job(db, ctx.workspace_id, "extraction", file_id=file_id)
        audit.log_ctx(db, ctx, "file.upload", entity_type="file", entity_id=file_id, after={"name": name, "size": len(data), "type": ftype})
        start_job(db, job)
        results.append(UploadResult(file_name=name, accepted=True, file=FileOut.model_validate(f), job_id=job.job_id))
    return results


@router.get("", response_model=Page[FileOut])
def list_files(status_filter: str | None = None, search: str | None = None, pg=Depends(page_params),
               ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    q = select(UploadedFile).where(UploadedFile.workspace_id == ctx.workspace_id)
    if status_filter:
        q = q.where(UploadedFile.processing_status == status_filter)
    if search:
        q = q.where(UploadedFile.file_name.ilike(f"%{search}%"))
    items, total = paginate(db, q.order_by(UploadedFile.uploaded_at.desc()), *pg)
    return Page(items=[FileOut.model_validate(i) for i in items], total=total, page=pg[0], page_size=pg[1])


@router.get("/status", response_model=list[FileStatusOut], summary="Live status for several files (upload screen polling)")
def statuses(ids: str, ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    out = []
    for raw in ids.split(",")[:50]:
        try:
            out.append(file_status(uuid.UUID(raw.strip()), ctx, db))
        except (ValueError, HTTPException):
            continue
    return out


@router.get("/{file_id}/status", response_model=FileStatusOut)
def file_status(file_id: uuid.UUID, ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    f = get_in_workspace(db, UploadedFile, file_id, ctx.workspace_id)
    jobs = list(db.scalars(select(ProcessingJob).where(ProcessingJob.file_id == file_id).order_by(ProcessingJob.created_at)))
    segs = []
    for st in db.scalars(select(ExtractionStaging).where(ExtractionStaging.file_id == file_id).order_by(ExtractionStaging.segment_index)):
        ent = staging_entities(st)
        acc = ent.get("account") or {}
        segs.append(SegmentStatus(segment_index=st.segment_index, label=st.segment_label, status=st.status, extraction_mode=st.extraction_mode,
                                  transaction_count=st.transaction_count, holders=[h.get("full_name") for h in ent.get("holders", [])],
                                  bank_name=acc.get("bank_name"), account_number_masked=mask(acc.get("account_number")),
                                  warnings=(st.warnings or [])[:20], error_count=len(st.validation_errors or []), statement_id=st.statement_id))
    stmt_ids = select(BankStatement.statement_id).where(BankStatement.file_id == file_id)
    extracted = db.scalar(select(func.count()).select_from(TransactionSource).where(TransactionSource.statement_id.in_(stmt_ids))) or 0
    new = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.statement_id.in_(stmt_ids))) or 0
    classified = db.scalar(select(func.count()).select_from(TransactionClassification).join(
        Transaction, Transaction.transaction_id == TransactionClassification.transaction_id).where(
        Transaction.statement_id.in_(stmt_ids), TransactionClassification.is_current.is_(True))) or 0
    reviews = db.scalar(select(func.count()).select_from(ManualReviewItem).where(ManualReviewItem.file_id == file_id,
                                                                                ManualReviewItem.status == "pending")) or 0
    return FileStatusOut(file=FileOut.model_validate(f), jobs=[JobOut.model_validate(j) for j in jobs], segments=segs,
                         transactions_extracted=extracted, transactions_new=new, transactions_classified=classified, open_reviews=reviews)


@router.post("/{file_id}/retry", response_model=JobOut, summary="Re-run extraction (idempotent: finalised segments are skipped)")
def retry(file_id: uuid.UUID, ctx: WorkspaceContext = Depends(require("upload")), db: Session = Depends(get_db)):
    f = get_in_workspace(db, UploadedFile, file_id, ctx.workspace_id)
    if f.processing_status == "duplicate" and f.duplicate_of_file_id:
        raise HTTPException(409, "This upload is a duplicate of another file")
    active = db.scalar(select(ProcessingJob).where(ProcessingJob.file_id == file_id, ProcessingJob.job_status.in_(("queued", "running"))))
    if active:
        raise HTTPException(409, "A job for this file is already queued or running")
    has_statements = db.scalar(select(func.count()).select_from(BankStatement).where(BankStatement.file_id == file_id))
    pending_staging = db.scalar(select(func.count()).select_from(ExtractionStaging).where(
        ExtractionStaging.file_id == file_id, ExtractionStaging.status != "finalized"))
    jtype = "classification" if has_statements and not pending_staging else "extraction"
    f.processing_status, f.status_message = "queued", None
    job = create_job(db, ctx.workspace_id, jtype, file_id=file_id)
    audit.log_ctx(db, ctx, "file.retry", entity_type="file", entity_id=file_id, after={"job_type": jtype})
    start_job(db, job)
    return JobOut.model_validate(job)


@router.post("/{file_id}/cancel", response_model=list[JobOut])
def cancel(file_id: uuid.UUID, ctx: WorkspaceContext = Depends(require("upload")), db: Session = Depends(get_db)):
    get_in_workspace(db, UploadedFile, file_id, ctx.workspace_id)
    from app.workers.celery_app import celery_app
    jobs = list(db.scalars(select(ProcessingJob).where(ProcessingJob.file_id == file_id, ProcessingJob.job_status.in_(("queued", "running")))))
    for j in jobs:
        j.cancel_requested = True
        if j.job_status == "queued":
            j.job_status = "cancelled"
            if j.celery_task_id:
                try:
                    celery_app.control.revoke(j.celery_task_id)
                except Exception:  # noqa: BLE001
                    pass
    audit.log_ctx(db, ctx, "file.cancel", entity_type="file", entity_id=file_id)
    db.commit()
    return [JobOut.model_validate(j) for j in jobs]


@router.delete("/{file_id}", summary="Delete a file and its statements; transactions also proven by other statements are kept")
def delete(file_id: uuid.UUID, ctx: WorkspaceContext = Depends(require("delete_data")), db: Session = Depends(get_db)):
    f = get_in_workspace(db, UploadedFile, file_id, ctx.workspace_id)
    if db.scalar(select(ProcessingJob).where(ProcessingJob.file_id == file_id, ProcessingJob.job_status == "running")):
        raise HTTPException(409, "Cancel the running job before deleting")
    for dup in db.scalars(select(UploadedFile).where(UploadedFile.duplicate_of_file_id == file_id)):
        dup.duplicate_of_file_id = None
    name = f.file_name
    stats = deletion.delete_file(db, f)
    path = stats.pop("_file_path")
    audit.log_ctx(db, ctx, "file.delete", entity_type="file", entity_id=file_id, before={"name": name}, after=stats)
    db.commit()
    if path and path != "-":
        deletion.remove_blob(path)
    return stats
