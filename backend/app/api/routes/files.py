import hashlib
import logging
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.common import get_in_workspace, page_params, paginate
from app.core.config import get_settings
from app.core.crypto import mask
from app.core.deps import CaseContext, WorkspaceContext, require_case
from app.db.session import get_db
from app.models import (
    BankStatement, ExtractionStaging, ManualReviewItem, ProcessingJob, Transaction, TransactionClassification, TransactionSource,
    UploadBatch, UploadedFile,
)
from app.schemas.api import BatchOut, FileOut, FileStatusOut, FolderUploadOut, JobOut, Page, SegmentStatus, UploadResult
from app.services import audit, deletion, storage
from app.services.extraction.document import ExtractionError
from app.services.extraction.parsers import detect_file_type, unlock_pdf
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


def clean_relative_path(raw: str | None) -> str | None:
    """'/Statements\\2024/../jan/./sbi.csv' -> 'Statements/2024/jan/sbi.csv': never absolute, '.' and '..' dropped."""
    if not raw:
        return None
    parts = [p for p in raw.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    return "/".join(p[:255] for p in parts)[:1024] or None


IGNORED_NAMES = {"thumbs.db", "desktop.ini", ".ds_store"}


def _ignored(name: str) -> bool:
    n = name.lower()
    return n in IGNORED_NAMES or n.startswith(".") or n.startswith("~$")


async def _read_limited(up: UploadFile, limit: int) -> bytes | None:
    data = bytearray()
    while chunk := await up.read(CHUNK):
        data.extend(chunk)
        if len(data) > limit:
            return None
    return bytes(data)


def _lock_case_uploads(db: Session, case_id) -> None:
    """Serialise uploads per case so two identical files cannot both become the processed copy."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"upload:{case_id}"})


def _store_one(db: Session, ctx: CaseContext, batch: UploadBatch, name: str, rel: str | None, data: bytes, folder_mode: bool,
               password: str | None = None) -> UploadResult:
    """Duplicate detection is by (case, SHA-256 of the file as uploaded): files of other cases are never consulted.

    A password-protected PDF is unlocked here with ``password`` and only the unlocked copy is stored; without the
    right password it is not stored and the result asks for it (outcome ``needs_password``)."""
    try:
        ftype = detect_file_type(name, data)
    except ExtractionError as exc:
        batch.rejected_files += 1
        return UploadResult(file_name=name, relative_path=rel, accepted=False, error=exc.message, outcome="rejected")
    digest = hashlib.sha256(data).hexdigest()
    _lock_case_uploads(db, ctx.case_id)
    dup = db.scalar(select(UploadedFile).where(UploadedFile.case_id == ctx.case_id, UploadedFile.file_hash == digest,
                                               UploadedFile.processing_status.not_in(("duplicate", "failed", "cancelled")))
                    .order_by(UploadedFile.uploaded_at))
    file_id = uuid.uuid4()
    if dup and folder_mode:
        batch.skipped_files += 1
        db.commit()
        return UploadResult(file_name=name, relative_path=rel, accepted=False, outcome="skipped", file=FileOut.model_validate(dup),
                            error=f"Unchanged: identical to '{dup.relative_path or dup.file_name}' already in this case")
    if dup:
        f = UploadedFile(file_id=file_id, workspace_id=ctx.workspace_id, case_id=ctx.case_id, batch_id=batch.batch_id, file_name=name,
                         relative_path=rel, file_type=ftype, file_path="-", file_hash=digest, file_size=len(data),
                         processing_status="duplicate", duplicate_of_file_id=dup.file_id,
                         status_message=f"Identical to '{dup.file_name}' uploaded earlier in this case; not processed again",
                         uploaded_by=ctx.user.user_id)
        db.add(f)
        batch.skipped_files += 1
        audit.log_ctx(db, ctx, "file.upload_duplicate", entity_type="file", entity_id=file_id, after={"duplicate_of": dup.file_id})
        db.commit()
        return UploadResult(file_name=name, relative_path=rel, accepted=False, file=FileOut.model_validate(f), error=f.status_message,
                            outcome="duplicate")
    previous = None
    if rel:
        previous = db.scalar(select(UploadedFile).where(UploadedFile.case_id == ctx.case_id, UploadedFile.relative_path == rel,
                                                        UploadedFile.file_hash != digest, UploadedFile.processing_status != "duplicate")
                             .order_by(UploadedFile.uploaded_at.desc()))
    if ftype == "pdf":
        try:
            data = unlock_pdf(data, password)
        except ExtractionError as exc:
            batch.rejected_files += 1
            needs = exc.code in ("password_required", "wrong_password")
            return UploadResult(file_name=name, relative_path=rel, accepted=False, error=exc.message,
                                outcome="needs_password" if needs else "rejected")
    outcome = "modified" if previous else "new"
    path = storage.save(ctx.workspace_id, file_id, data)
    f = UploadedFile(file_id=file_id, workspace_id=ctx.workspace_id, case_id=ctx.case_id, batch_id=batch.batch_id, file_name=name,
                     relative_path=rel, file_type=ftype, file_path=path, file_hash=digest, file_size=len(data), processing_status="queued",
                     uploaded_by=ctx.user.user_id,
                     status_message=(f"New version of {rel} (earlier version uploaded {previous.uploaded_at:%Y-%m-%d %H:%M}); "
                                     "transactions already in this case are linked, not duplicated") if previous else None)
    db.add(f)
    db.flush()
    if previous:
        batch.modified_files += 1
    else:
        batch.new_files += 1
    job = create_job(db, ctx.workspace_id, "extraction", file_id=file_id, case_id=ctx.case_id)
    audit.log_ctx(db, ctx, "file.upload", entity_type="file", entity_id=file_id,
                  after={"name": name, "path": rel, "size": len(data), "type": ftype, "outcome": outcome, "batch": batch.batch_id})
    start_job(db, job)
    return UploadResult(file_name=name, relative_path=rel, accepted=True, file=FileOut.model_validate(f), job_id=job.job_id,
                        outcome=outcome)


def _new_batch(db: Session, ctx: CaseContext, source_type: str, folder_name: str | None) -> UploadBatch:
    b = UploadBatch(workspace_id=ctx.workspace_id, case_id=ctx.case_id, source_type=source_type, folder_name=folder_name,
                    total_files=0, new_files=0, modified_files=0, skipped_files=0, rejected_files=0, uploaded_by=ctx.user.user_id)
    db.add(b)
    db.flush()
    return b


def _require_open(ctx: CaseContext) -> None:
    if ctx.case.status != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Case {ctx.case.case_number} is closed. Reopen it to upload statements.")


@router.post("/upload", response_model=list[UploadResult], status_code=status.HTTP_201_CREATED,
             summary="Upload one or more statements into the selected case; each file is validated and processed independently")
async def upload(files: list[UploadFile] = File(...),
                 password: str | None = Form(None, max_length=256, description="Open password for protected PDFs; never stored"),
                 ctx: CaseContext = Depends(require_case("upload")), db: Session = Depends(get_db)):
    _require_open(ctx)
    s = get_settings()
    if len(files) > s.max_files_per_upload:
        raise HTTPException(413, f"At most {s.max_files_per_upload} files per upload")
    limit = s.max_upload_mb * 1024 * 1024
    batch = _new_batch(db, ctx, "files", None)
    results: list[UploadResult] = []
    for up in files:
        name = (up.filename or "unnamed").replace("\\", "/").split("/")[-1][:255]
        batch.total_files += 1
        data = await _read_limited(up, limit)
        if data is None:
            batch.rejected_files += 1
            results.append(UploadResult(file_name=name, accepted=False, error=f"File exceeds {s.max_upload_mb} MB", outcome="rejected"))
            continue
        results.append(_store_one(db, ctx, batch, name, None, data, folder_mode=False, password=password))
    db.commit()
    return results


@router.post("/upload-folder", response_model=FolderUploadOut, status_code=status.HTTP_201_CREATED,
             summary="Upload a folder (with subfolders) into the selected case: unchanged files are skipped, new and modified files processed")
async def upload_folder(files: list[UploadFile] = File(..., description="Each file's filename is its path inside the folder"),
                        folder_name: str | None = Form(None, max_length=255),
                        batch_id: uuid.UUID | None = Form(None, description="Continue a folder upload sent in several requests"),
                        password: str | None = Form(None, max_length=256, description="Open password for protected PDFs; never stored"),
                        ctx: CaseContext = Depends(require_case("upload")), db: Session = Depends(get_db)):
    _require_open(ctx)
    s = get_settings()
    if len(files) > s.max_files_per_upload:
        raise HTTPException(413, f"At most {s.max_files_per_upload} files per request; send the folder in parts with batch_id")
    limit = s.max_upload_mb * 1024 * 1024
    if batch_id:
        batch = db.get(UploadBatch, batch_id)
        if batch is None or batch.case_id != ctx.case_id or batch.source_type != "folder":
            raise HTTPException(404, "Upload batch not found in this case")
    else:
        first = clean_relative_path(files[0].filename) if files else None
        root = (folder_name or (first.split("/")[0] if first and "/" in first else None) or "folder")[:255]
        batch = _new_batch(db, ctx, "folder", root)
        audit.log_ctx(db, ctx, "folder.upload", entity_type="upload_batch", entity_id=batch.batch_id, after={"folder": root})
    results: list[UploadResult] = []
    for up in files:
        rel = clean_relative_path(up.filename) or "unnamed"
        name = rel.split("/")[-1][:255]
        batch.total_files += 1
        if _ignored(name):
            batch.rejected_files += 1
            results.append(UploadResult(file_name=name, relative_path=rel, accepted=False, outcome="rejected",
                                        error="System or hidden file ignored"))
            continue
        data = await _read_limited(up, limit)
        if data is None:
            batch.rejected_files += 1
            results.append(UploadResult(file_name=name, relative_path=rel, accepted=False, outcome="rejected",
                                        error=f"File exceeds {s.max_upload_mb} MB"))
            continue
        results.append(_store_one(db, ctx, batch, name, rel, data, folder_mode=True, password=password))
    db.commit()
    db.refresh(batch)
    return FolderUploadOut(batch=BatchOut.model_validate(batch), results=results)


@router.get("/batches", response_model=Page[BatchOut], summary="Upload batches (files and folders) of the selected case")
def list_batches(pg=Depends(page_params), ctx: CaseContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    q = select(UploadBatch).where(UploadBatch.case_id == ctx.case_id).order_by(UploadBatch.created_at.desc())
    items, total = paginate(db, q, *pg)
    return Page(items=[BatchOut.model_validate(b) for b in items], total=total, page=pg[0], page_size=pg[1])


@router.get("", response_model=Page[FileOut])
def list_files(status_filter: str | None = None, search: str | None = None, batch_id: uuid.UUID | None = None, pg=Depends(page_params),
               ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    q = select(UploadedFile).where(UploadedFile.workspace_id == ctx.workspace_id, UploadedFile.case_id == ctx.case_id)
    if status_filter:
        q = q.where(UploadedFile.processing_status == status_filter)
    if search:
        q = q.where(UploadedFile.file_name.ilike(f"%{search}%") | UploadedFile.relative_path.ilike(f"%{search}%"))
    if batch_id:
        q = q.where(UploadedFile.batch_id == batch_id)
    items, total = paginate(db, q.order_by(UploadedFile.uploaded_at.desc()), *pg)
    return Page(items=[FileOut.model_validate(i) for i in items], total=total, page=pg[0], page_size=pg[1])


@router.get("/status", response_model=list[FileStatusOut], summary="Live status for several files (upload screen polling)")
def statuses(ids: str, ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    out = []
    for raw in ids.split(",")[:50]:
        try:
            out.append(file_status(uuid.UUID(raw.strip()), ctx, db))
        except (ValueError, HTTPException):
            continue
    return out


@router.get("/{file_id}/status", response_model=FileStatusOut)
def file_status(file_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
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
def retry(file_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("upload")), db: Session = Depends(get_db)):
    f = get_in_workspace(db, UploadedFile, file_id, ctx.workspace_id)
    if f.processing_status == "duplicate" and f.duplicate_of_file_id:
        raise HTTPException(409, "This upload is a duplicate of another file")
    active = db.scalar(select(ProcessingJob).where(ProcessingJob.file_id == file_id, ProcessingJob.job_status.in_(("queued", "running"))))
    if active:
        raise HTTPException(409, "A job for this file is already queued or running")
    has_statements = db.scalar(select(func.count()).select_from(BankStatement).where(BankStatement.file_id == file_id))
    pending_staging = db.scalar(select(func.count()).select_from(ExtractionStaging).where(
        ExtractionStaging.file_id == file_id, ExtractionStaging.status != "finalized"))
    if f.processing_status in ("failed", "cancelled") and db.scalar(select(UploadedFile.file_id).where(
            UploadedFile.case_id == f.case_id, UploadedFile.file_hash == f.file_hash, UploadedFile.file_id != f.file_id,
            UploadedFile.processing_status.not_in(("duplicate", "failed", "cancelled")))):
        raise HTTPException(409, "An identical file has since been processed in this case")
    jtype = "classification" if has_statements and not pending_staging else "extraction"
    f.processing_status, f.status_message = "queued", None
    job = create_job(db, ctx.workspace_id, jtype, file_id=file_id, case_id=ctx.case_id)
    audit.log_ctx(db, ctx, "file.retry", entity_type="file", entity_id=file_id, after={"job_type": jtype})
    start_job(db, job)
    return JobOut.model_validate(job)


ACTIVE_FILE_STATUS = ("uploaded", "queued", "extracting", "understanding", "validating", "finalizing", "classifying")


def stop_file_jobs(db: Session, f: UploadedFile) -> list[ProcessingJob]:
    """Stop a file's queued and running jobs now.

    The job is marked cancelled at once (a redelivered or late task then does nothing) and its Celery task is revoked;
    a running one is terminated, so a long AI call does not have to finish first. Data already finalised is kept."""
    from datetime import datetime, timezone
    from app.workers.celery_app import celery_app
    jobs = list(db.scalars(select(ProcessingJob).where(ProcessingJob.file_id == f.file_id,
                                                       ProcessingJob.job_status.in_(("queued", "running")))))
    for j in jobs:
        running = j.job_status == "running"
        j.cancel_requested = True
        j.job_status, j.completed_at, j.progress_message = "cancelled", datetime.now(timezone.utc), "Stopped by user"
        if j.celery_task_id:
            try:
                celery_app.control.revoke(j.celery_task_id, terminate=running, signal="SIGTERM")
            except Exception as exc:  # noqa: BLE001 — the job is already marked cancelled; the worker checks that too
                log.warning("could not revoke task %s: %s", j.celery_task_id, exc)
    if f.processing_status in ACTIVE_FILE_STATUS:
        categorising = any(j.job_type == "classification" for j in jobs) and db.scalar(
            select(func.count()).select_from(BankStatement).where(BankStatement.file_id == f.file_id))
        if categorising:  # transactions were already read: keep them, categorisation is just incomplete
            f.processing_status, f.status_message = "partial", "Categorisation stopped by user; retry to finish it"
        else:
            f.processing_status, f.status_message = "cancelled", "Stopped by user; retry to process it again"
    return jobs


@router.post("/{file_id}/cancel", response_model=list[JobOut], summary="Stop processing this file now")
def cancel(file_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("upload")), db: Session = Depends(get_db)):
    f = get_in_workspace(db, UploadedFile, file_id, ctx.workspace_id)
    jobs = stop_file_jobs(db, f)
    audit.log_ctx(db, ctx, "file.cancel", entity_type="file", entity_id=file_id, after={"jobs": len(jobs)})
    db.commit()
    return [JobOut.model_validate(j) for j in jobs]


@router.delete("/{file_id}", summary="Delete a file and its statements; transactions also proven by other statements are kept")
def delete(file_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("delete_data")), db: Session = Depends(get_db)):
    f = get_in_workspace(db, UploadedFile, file_id, ctx.workspace_id)
    stop_file_jobs(db, f)  # deleting a file that is still being processed stops it first
    db.commit()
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
