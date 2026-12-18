"""File processing orchestration (runs inside Celery workers; callable directly in tests).

Each file is processed independently. Each segment is staged, then finalised in its own DB
transaction, so a failure in one segment or file never leaves partial data elsewhere.
Re-running a job is idempotent: finalised segments are skipped, statements are unique per
(file, segment) and transactions per (account, fingerprint).
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.case_scope import set_case_scope
from app.core.crypto import mask
from app.models import BankStatement, ExtractionStaging, ManualReviewItem, PersonalInformation, ProcessingJob, UploadedFile
from app.services import storage
from app.services.classification import ai_settings, classify_transactions, pending_transactions
from app.services.extraction.document import ExtractionError
from app.services.extraction.parsers import extract_document
from app.services.ingestion import NeedsReview, file_status_rollup, finalize_segment, set_staging_entities, staging_entities
from app.services import duplicates, relationships
from app.services.llm.client import LLMError
from app.services.llm.prompt_manager import get_prompt_manager
from app.services.review_queue import create_review
from app.services.transfers import detect_transfers
from app.services.understanding import SegmentResult, understand_segment

log = logging.getLogger(__name__)


def now():
    return datetime.now(timezone.utc)


class Cancelled(Exception):
    pass


def _is_cancelled(db: Session, job: ProcessingJob) -> bool:
    db.refresh(job, attribute_names=["cancel_requested"])
    return job.cancel_requested


def _upsert_staging(db: Session, file: UploadedFile, res: SegmentResult) -> ExtractionStaging:
    st = db.scalar(select(ExtractionStaging).where(ExtractionStaging.file_id == file.file_id,
                                                   ExtractionStaging.segment_index == res.index))
    if st is None:
        st = ExtractionStaging(workspace_id=file.workspace_id, case_id=file.case_id, file_id=file.file_id, segment_index=res.index, extraction_mode=res.mode)
        db.add(st)
    status = {"extracted": "extracted", "needs_review": "needs_review", "failed": "failed", "not_transactions": "rejected"}[res.status]
    st.segment_label, st.extraction_mode, st.status = res.label[:255], res.mode, status
    st.structure, st.statement_info, st.transactions = res.structure, res.statement_info or None, res.transactions or None
    st.transaction_count = len(res.transactions)
    st.skipped_rows, st.validation_errors, st.warnings = res.skipped[:500] or None, res.errors[:500] or None, res.warnings or None
    set_staging_entities(st, res.entities or {"holders": [], "account": {}})
    st.ai_provenance = res.provenance or None
    db.flush()
    return st


# How many recent finalised statements are searched for a layout with identical column headings.
LAYOUT_LOOKBACK = 300


def known_layouts(db: Session, workspace_id) -> dict[str, dict]:
    """Column mappings of earlier statements in this workspace and case (the session is case-scoped), keyed by their
    header signature, newest first. Only statements that were finalised and whose balances did not contradict the
    extracted rows count: a layout is reused only after it has been proven on real data."""
    rows = db.execute(
        select(ExtractionStaging.structure)
        .join(BankStatement, BankStatement.statement_id == ExtractionStaging.statement_id)
        .where(ExtractionStaging.workspace_id == workspace_id, ExtractionStaging.status == "finalized",
               ExtractionStaging.extraction_mode == "table", BankStatement.reconciliation_status != "mismatch")
        .order_by(ExtractionStaging.created_at.desc()).limit(LAYOUT_LOOKBACK))
    out: dict[str, dict] = {}
    for (structure,) in rows:
        sig = (structure or {}).get("header_signature")
        if sig and sig not in out and structure.get("date_column"):
            out[sig] = structure
    return out


def _supersede_open_reviews(db: Session, staging_ids: list) -> None:
    """A re-read section replaces what an earlier attempt reported about it: its still-open review items are closed
    (dismissed, with the reason recorded) so only findings about the current reading remain."""
    for item in db.scalars(select(ManualReviewItem).where(ManualReviewItem.staging_id.in_(staging_ids),
                                                          ManualReviewItem.status == "pending")):
        item.status, item.resolved_at = "dismissed", now()
        item.resolution = {"action": "superseded_by_reprocessing"}


def run_extraction(db: Session, job_id) -> list:
    """Returns the statement ids finalised in this run."""
    job = db.get(ProcessingJob, job_id)
    if job is None or job.file_id is None or job.job_status in ("completed", "cancelled"):
        return []  # deleted with its file, or stopped by the user before this (possibly redelivered) task started
    # Everything below — entity resolution, duplicate detection, LLM requests — sees only this job's case.
    set_case_scope(db, job.case_id)
    file = db.get(UploadedFile, job.file_id)
    if job.job_status in ("completed", "cancelled"):
        return []
    if job.cancel_requested:
        job.job_status, file.processing_status, job.completed_at = "cancelled", "cancelled", now()
        db.commit()
        return []
    job.job_status, job.started_at, job.attempts = "running", now(), job.attempts + 1
    job.error_message = None
    file.processing_status, file.status_message = "extracting", None
    db.commit()

    def progress(msg: str):
        job.progress_message = msg[:500]
        db.commit()

    statements: list = []
    try:
        data = storage.read(file.file_path)
        doc = extract_document(file.file_name, data)
        file.page_count, file.ocr_used = doc.page_count, doc.ocr_used
        job.total_records = len(doc.segments)
        progress(f"Read {len(doc.segments)} section(s){' using OCR' if doc.ocr_used else ''}")
        pm = get_prompt_manager(db, file.workspace_id)
        settings = ai_settings(db, file.workspace_id)
        chunk = settings.chunk_size_lines if settings else 40
        done_segments = set(db.scalars(select(ExtractionStaging.segment_index).where(
            ExtractionStaging.file_id == file.file_id, ExtractionStaging.status == "finalized")))

        layouts = known_layouts(db, file.workspace_id) if any(sg.mode == "table" for sg in doc.segments) else {}
        for segment in doc.segments:
            if segment.index in done_segments:
                job.processed_records += 1
                continue
            if _is_cancelled(db, job):
                raise Cancelled()
            file.processing_status = "understanding"
            db.commit()
            res = understand_segment(pm, segment, file.file_name, chunk_size=chunk, progress=progress,
                                     cancelled=lambda: _is_cancelled(db, job), known_layouts=layouts)
            res.warnings = doc.warnings + res.warnings
            file.processing_status = "validating"
            st = _upsert_staging(db, file, res)
            _supersede_open_reviews(db, [st.staging_id])
            db.commit()
            job.processed_records += 1
            if res.status == "not_transactions":
                continue
            if res.status in ("failed", "needs_review"):
                job.failed_records += 1
                create_review(db, file.workspace_id, "extraction_error", f"{file.file_name} — {segment.label}: {res.failure}",
                              entity_type="staging", entity_id=st.staging_id, file_id=file.file_id, staging_id=st.staging_id,
                              source_data={"errors": res.errors[:50], "structure": res.structure, "warnings": res.warnings[:20]},
                              ai_result={"structure": res.structure}, priority=20)
                db.commit()
                continue
            progress(f"{segment.label}: checking people and accounts against the workspace")
            st.relationship_suggestions = relationships.suggest(db, pm, file.workspace_id, staging_entities(st))
            if st.relationship_suggestions and st.relationship_suggestions.get("prompt"):
                st.ai_provenance = {**(st.ai_provenance or {}), "relationship_identification": st.relationship_suggestions["prompt"]}
            file.processing_status = "finalizing"
            db.commit()
            try:
                outcome = finalize_segment(db, st)
                db.commit()
                statements.append(outcome.statement.statement_id)
                if outcome.duplicate_review_id:
                    progress(f"{segment.label}: judging possible duplicate transactions")
                    duplicates.judge_review(db, pm, outcome.duplicate_review_id)
                progress(f"{segment.label}: {outcome.new_transactions} new, {outcome.duplicate_transactions} already known")
            except NeedsReview as nr:
                db.rollback()
                st = db.get(ExtractionStaging, st.staging_id)
                st.status = "needs_review"
                ent = staging_entities(st)
                create_review(db, file.workspace_id, nr.review_type, f"{file.file_name}: {nr.title}", entity_type="staging",
                              entity_id=st.staging_id, file_id=file.file_id, staging_id=st.staging_id,
                              source_data={**nr.source_data, "holders": [h.get("full_name") for h in ent.get("holders", [])],
                                           "period": st.statement_info, "transaction_count": st.transaction_count},
                              ai_result={"account": {**ent.get("account", {}), "account_number": mask(ent.get("account", {}).get("account_number"))},
                                         "suggested_account": (st.relationship_suggestions or {}).get("account")},
                              priority=10)
                db.commit()

        # Sections an earlier run produced that this run no longer finds (e.g. a details-only sheet now read as context):
        # their unfinished staging rows and open reviews no longer describe the file.
        current = {sg.index for sg in doc.segments}
        stale = [s for s in db.scalars(select(ExtractionStaging).where(ExtractionStaging.file_id == file.file_id))
                 if s.segment_index not in current and s.status != "finalized"]
        if stale:
            _supersede_open_reviews(db, [s.staging_id for s in stale])
            for s in stale:
                s.status = "rejected"
            db.commit()
        stagings = list(db.scalars(select(ExtractionStaging).where(ExtractionStaging.file_id == file.file_id)))
        finalized = [s for s in stagings if s.status == "finalized"]
        if not finalized and not any(s.status == "needs_review" for s in stagings):
            file.processing_status = "failed"
            file.status_message = next((f"{s.segment_label}: extraction failed" for s in stagings if s.status == "failed"),
                                       "No bank transactions were found in this file")
            job.job_status = "failed"
        else:
            file.processing_status = "classifying" if finalized else "needs_review"
            file_status_rollup(db, file)
            job.job_status = "completed" if job.failed_records == 0 else "partial"
        job.completed_at = now()
        job.progress_message = "Extraction finished"
        db.commit()
    except Cancelled:
        db.rollback()
        job.job_status, job.completed_at, file.processing_status = "cancelled", now(), "cancelled"
        db.commit()
    except InterruptedError:
        db.rollback()
        job.job_status, job.completed_at, file.processing_status = "cancelled", now(), "cancelled"
        db.commit()
    except ExtractionError as exc:
        db.rollback()
        job.job_status, job.error_message, job.completed_at = "failed", f"{exc.code}: {exc.message}", now()
        file.processing_status, file.status_message = "failed", exc.message
        db.commit()
    except LLMError as exc:
        db.rollback()
        job.job_status, job.error_message, job.completed_at = "failed", f"{exc.code}: {exc}", now()
        file.processing_status, file.status_message = "failed", f"AI processing failed ({exc.code}); retry when the model is available"
        db.commit()
    except Exception as exc:  # noqa: BLE001 — record and surface every failure
        log.exception("extraction failed for file %s", file.file_id)
        db.rollback()
        job.job_status, job.error_message, job.completed_at = "failed", f"internal_error: {str(exc)[:500]}", now()
        file.processing_status, file.status_message = "failed", "Unexpected processing error"
        db.commit()
    return statements


def run_classification(db: Session, job_id) -> None:
    job = db.get(ProcessingJob, job_id)
    if job is None or job.job_status in ("completed", "cancelled"):
        return  # deleted with its file, or stopped by the user
    set_case_scope(db, job.case_id)
    file = db.get(UploadedFile, job.file_id) if job.file_id else None
    job.job_status, job.started_at, job.attempts = "running", now(), job.attempts + 1
    if file and file.processing_status not in ("duplicate",):
        file.processing_status = "classifying"
    db.commit()
    ws = job.workspace_id
    try:
        pm = get_prompt_manager(db, ws)
        if file:
            stmt_ids = list(db.scalars(select(BankStatement.statement_id).where(BankStatement.file_id == file.file_id)))
            txns = [t for sid in stmt_ids for t in pending_transactions(db, ws, statement_id=sid)]
        elif job.statement_id:
            txns = pending_transactions(db, ws, statement_id=job.statement_id)
        else:
            txns = pending_transactions(db, ws)
        job.total_records = len(txns)
        db.commit()

        def progress(done, total, failed):
            job.processed_records, job.failed_records = done - failed, failed
            job.progress_message = f"Categorised {done}/{total}"
            db.commit()

        stats = classify_transactions(db, pm, ws, txns, progress=progress, cancelled=lambda: _is_cancelled(db, job))
        job.progress_message = f"Cache {stats['cache']}, AI {stats['ai']}, review {stats['review']}, failed {stats['failed']}; detecting transfers"
        db.commit()
        tstats = detect_transfers(db, pm, ws)
        relationships.enrich_person_reviews(db, pm, ws)
        job.job_status = "completed" if stats["failed"] == 0 else "partial"
        job.progress_message = (f"Categorised {stats['total'] - stats['failed']}/{stats['total']} "
                                f"(cache {stats['cache']}, review {stats['review']}); transfers confirmed {tstats['confirmed']}, "
                                f"to review {tstats['review']}")
        if file and file.processing_status == "classifying":
            pending_review = db.scalar(select(ExtractionStaging.staging_id).where(ExtractionStaging.file_id == file.file_id,
                                                                                  ExtractionStaging.status == "needs_review"))
            file.processing_status = "needs_review" if pending_review else ("completed" if stats["failed"] == 0 else "partial")
        job.completed_at = now()
        db.commit()
    except InterruptedError:
        db.rollback()
        job.job_status, job.completed_at = "cancelled", now()
        if file:
            file.processing_status = "partial"
        db.commit()
    except LLMError as exc:
        db.rollback()
        job.job_status, job.error_message, job.completed_at = "failed", f"{exc.code}: {exc}", now()
        if file:
            file.processing_status, file.status_message = "partial", "Categorisation incomplete: AI model unavailable; retry later"
        db.commit()
    except Exception as exc:  # noqa: BLE001
        log.exception("classification job %s failed", job_id)
        db.rollback()
        job.job_status, job.error_message, job.completed_at = "failed", f"internal_error: {str(exc)[:500]}", now()
        if file:
            file.processing_status = "partial"
        db.commit()


MAX_JOB_ATTEMPTS = 3


def recover_stale_jobs(db: Session, minutes: int, enqueue=None) -> int:
    """Jobs left 'running' by a stopped or crashed worker (started more than `minutes` ago; 0 = all) are re-queued.
    Processing is idempotent, so a re-run only does the work that is still missing. A job that keeps getting
    interrupted is marked failed after MAX_JOB_ATTEMPTS so a person can look at it."""
    from datetime import timedelta
    cutoff = now() - timedelta(minutes=minutes)
    stale = list(db.scalars(select(ProcessingJob).where(ProcessingJob.job_status == "running", ProcessingJob.started_at <= cutoff)))
    requeue = []
    for j in stale:
        if enqueue is None or j.attempts >= MAX_JOB_ATTEMPTS:
            j.job_status, j.error_message, j.completed_at = "failed", "Worker stopped while processing; retry the job", now()
        else:
            j.job_status, j.progress_message = "queued", "Re-queued after a worker restart"
            requeue.append(j)
    db.commit()
    for j in requeue:
        enqueue(j)
    db.commit()
    return len(stale)
