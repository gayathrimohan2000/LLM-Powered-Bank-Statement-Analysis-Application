from celery import Celery
from celery.signals import setup_logging, worker_ready

from app.core.config import get_settings

settings = get_settings()
celery_app = Celery("bank_statement_ai", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"])
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_acks_late=True,  # a crashed worker's task is redelivered (processing is idempotent)
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_always_eager=settings.celery_task_always_eager,
    task_routes={"app.workers.tasks.process_file": {"queue": "extraction"},
                 "app.workers.tasks.classify": {"queue": "classification"},
                 "app.workers.tasks.apply_retention": {"queue": "classification"}},
    # Runs inside the worker (`celery worker -B`); deployments with several workers should run one `celery beat`.
    beat_schedule={"apply-retention": {"task": "app.workers.tasks.apply_retention", "schedule": 6 * 3600}},
    result_expires=86400,
    broker_connection_retry_on_startup=True,
)


@setup_logging.connect
def _logging(**_):
    from app.core.logging import configure_logging
    configure_logging(settings.json_logs)


@worker_ready.connect
def _recover(**_):
    from app.db.session import SessionLocal
    from app.services.pipeline import recover_stale_jobs
    from app.workers.tasks import enqueue
    with SessionLocal() as db:
        recover_stale_jobs(db, settings.stale_job_minutes, enqueue=enqueue)
