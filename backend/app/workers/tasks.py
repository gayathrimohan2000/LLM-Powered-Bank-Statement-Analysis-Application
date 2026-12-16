import logging
import uuid

from app.core.case_scope import current_case
from app.db.session import SessionLocal
from app.models import ProcessingJob, UploadedFile
from app.services import pipeline
from app.workers.celery_app import celery_app

log = logging.getLogger(__name__)


def create_job(db, workspace_id, job_type: str, file_id=None, statement_id=None, case_id=None) -> ProcessingJob:
    """Every job belongs to exactly one case: the given one, else its file's, else the session's case."""
    if case_id is None and file_id is not None:
        f = db.get(UploadedFile, file_id)
        case_id = f.case_id if f is not None else None
    if case_id is None:
        case_id = current_case(db)
    job = ProcessingJob(workspace_id=workspace_id, case_id=case_id, file_id=file_id, statement_id=statement_id, job_type=job_type,
                        job_status="queued")
    db.add(job)
    db.flush()
    return job


def enqueue(job: ProcessingJob) -> None:
    task = process_file if job.job_type == "extraction" else classify
    result = task.apply_async(args=[str(job.job_id)])
    job.celery_task_id = result.id


@celery_app.task(name="app.workers.tasks.process_file")
def process_file(job_id: str) -> None:
    with SessionLocal() as db:
        statements = pipeline.run_extraction(db, uuid.UUID(job_id))
        job = db.get(ProcessingJob, uuid.UUID(job_id))
        if statements:
            cjob = create_job(db, job.workspace_id, "classification", file_id=job.file_id, case_id=job.case_id)
            db.commit()
            enqueue(cjob)
            db.commit()


@celery_app.task(name="app.workers.tasks.classify")
def classify(job_id: str) -> None:
    with SessionLocal() as db:
        pipeline.run_classification(db, uuid.UUID(job_id))


@celery_app.task(name="app.workers.tasks.apply_retention")
def apply_retention() -> int:
    """Every 6 hours (beat schedule): delete files past their workspace's retention period."""
    from app.services.retention import apply_retention as run
    with SessionLocal() as db:
        deleted = run(db)
    if deleted:
        log.info("retention: deleted %d expired file(s)", len(deleted))
    return len(deleted)
