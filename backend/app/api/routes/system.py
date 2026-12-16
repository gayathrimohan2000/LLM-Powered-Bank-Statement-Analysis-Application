import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.common import get_in_workspace, page_params, paginate
from app.api.routes.files import start_job
from app.core.config import get_settings
from app.core.deps import WorkspaceContext, require, require_case
from app.db.session import get_db
from app.models import AuditLog, Case, ProcessingJob
from app.schemas.api import AuditOut, JobOut, Page
from app.services import audit
from app.workers.tasks import create_job

router = APIRouter(tags=["Jobs, audit & health"])


@router.get("/jobs", response_model=Page[JobOut])
def list_jobs(job_status: str | None = None, file_id: uuid.UUID | None = None, pg=Depends(page_params),
              ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    q = select(ProcessingJob).where(ProcessingJob.workspace_id == ctx.workspace_id)
    if job_status:
        q = q.where(ProcessingJob.job_status == job_status)
    if file_id:
        q = q.where(ProcessingJob.file_id == file_id)
    items, total = paginate(db, q.order_by(ProcessingJob.created_at.desc()), *pg)
    return Page(items=[JobOut.model_validate(j) for j in items], total=total, page=pg[0], page_size=pg[1])


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return JobOut.model_validate(get_in_workspace(db, ProcessingJob, job_id, ctx.workspace_id))


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("upload")), db: Session = Depends(get_db)):
    job = get_in_workspace(db, ProcessingJob, job_id, ctx.workspace_id)
    if job.job_status not in ("queued", "running"):
        raise HTTPException(409, "Job is not active")
    job.cancel_requested = True
    if job.job_status == "queued":
        job.job_status = "cancelled"
    audit.log_ctx(db, ctx, "job.cancel", entity_type="job", entity_id=job_id)
    db.commit()
    return JobOut.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=JobOut, status_code=202, summary="Create a new job of the same type (idempotent processing)")
def retry_job(job_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("upload")), db: Session = Depends(get_db)):
    job = get_in_workspace(db, ProcessingJob, job_id, ctx.workspace_id)
    if job.job_status in ("queued", "running"):
        raise HTTPException(409, "Job is still active")
    new = create_job(db, ctx.workspace_id, job.job_type, file_id=job.file_id, statement_id=job.statement_id, case_id=ctx.case_id)
    audit.log_ctx(db, ctx, "job.retry", entity_type="job", entity_id=job_id, after={"new_job": new.job_id})
    start_job(db, new)
    return JobOut.model_validate(new)


@router.get("/audit-logs", response_model=Page[AuditOut])
def audit_logs(action: str | None = None, case_id: uuid.UUID | None = None, pg=Depends(page_params), ctx: WorkspaceContext = Depends(require("manage_users")),
               db: Session = Depends(get_db)):
    q = select(AuditLog).where(AuditLog.workspace_id == ctx.workspace_id)
    if action:
        q = q.where(AuditLog.action.ilike(f"{action}%"))
    if case_id:
        q = q.where(AuditLog.case_id == case_id)
    items, total = paginate(db, q.order_by(AuditLog.created_at.desc()), *pg)
    return Page(items=[AuditOut.model_validate(a) for a in items], total=total, page=pg[0], page_size=pg[1])


@router.get("/changes", summary="A cheap stamp that changes whenever the data changes (pages poll it to refresh live); "
            "with X-Case-ID only that case's data counts")
def changes(x_case_id: str | None = Header(None, alias="X-Case-ID"), ctx: WorkspaceContext = Depends(require("view")),
            db: Session = Depends(get_db)):
    case_id = None
    if x_case_id:
        try:
            case_id = uuid.UUID(x_case_id)
        except ValueError:
            raise HTTPException(400, "Invalid X-Case-ID")
        case = db.get(Case, case_id)
        if case is None or case.workspace_id != ctx.workspace_id:
            raise HTTPException(404, "Case not found")
    # Raw SQL (not covered by the session case scope): filters on the case explicitly.
    flt = "workspace_id = :ws" + (" AND case_id = :case" if case_id else "")
    row = db.execute(text(f"""
        SELECT (SELECT max(created_at) FROM audit_logs WHERE {flt}),
               (SELECT count(*) FROM processing_jobs WHERE {flt}),
               (SELECT coalesce(sum(processed_records), 0) FROM processing_jobs WHERE {flt}),
               (SELECT max(completed_at) FROM processing_jobs WHERE {flt}),
               (SELECT count(*) FROM processing_jobs WHERE {flt} AND job_status IN ('queued', 'running')),
               (SELECT max(classified_at) FROM transaction_classifications WHERE {flt}),
               (SELECT max(updated_at) FROM cases WHERE workspace_id = :ws),
               (SELECT count(*) FROM cases WHERE workspace_id = :ws)
    """), {"ws": ctx.workspace_id, "case": case_id}).one()
    return {"stamp": "|".join(str(v) for v in row), "active_jobs": row[4]}


@router.get("/health/live", include_in_schema=False)
def live():
    return {"status": "ok"}


@router.get("/health", summary="Database, queue and local LLM availability")
def health(db: Session = Depends(get_db)):
    import httpx
    import redis
    out = {"database": False, "queue": False, "llm": False}
    try:
        db.execute(text("SELECT 1"))
        out["database"] = True
    except Exception:  # noqa: BLE001
        pass
    s = get_settings()
    try:
        out["queue"] = bool(redis.Redis.from_url(s.redis_url, socket_timeout=2).ping())
    except Exception:  # noqa: BLE001
        pass
    try:
        out["llm"] = httpx.get(f"{s.ollama_base_url}/api/version", timeout=3).status_code == 200
    except Exception:  # noqa: BLE001
        pass
    out["status"] = "ok" if out["database"] and out["queue"] else "degraded"
    return out
