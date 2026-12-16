"""Workspace data retention: files older than the workspace's retention period are deleted with the same
safe deletion used by the UI (transactions still proven by a newer statement are kept)."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.case_scope import set_case_scope
from app.models import ProcessingJob, UploadedFile, Workspace
from app.services import audit, deletion


def apply_retention(db: Session, now: datetime | None = None) -> list[dict]:
    """Delete expired files in every workspace that has a retention period. Each file is committed
    separately so one failure does not block the rest; blobs are removed only after their commit."""
    now = now or datetime.now(timezone.utc)
    done = []
    for ws in list(db.scalars(select(Workspace).where(Workspace.retention_days.is_not(None)))):
        cutoff = now - timedelta(days=ws.retention_days)
        expired = list(db.scalars(select(UploadedFile).where(UploadedFile.workspace_id == ws.workspace_id,
                                                             UploadedFile.uploaded_at < cutoff)
                                  .order_by(UploadedFile.uploaded_at)))
        for f in expired:
            busy = db.scalar(select(ProcessingJob.job_id).where(ProcessingJob.file_id == f.file_id,
                                                                ProcessingJob.job_status.in_(("queued", "running"))))
            if busy:
                continue
            for dup in db.scalars(select(UploadedFile).where(UploadedFile.duplicate_of_file_id == f.file_id)):
                dup.duplicate_of_file_id = None
            file_id, name, case_id = f.file_id, f.file_name, f.case_id
            set_case_scope(db, case_id)  # the deletion runs inside the file's case only
            try:
                stats = deletion.delete_file(db, f)
            finally:
                set_case_scope(db, None)
            path = stats.pop("_file_path")
            audit.log(db, "file.retention_delete", workspace_id=ws.workspace_id, case_id=case_id, entity_type="file", entity_id=file_id,
                      before={"name": name}, after={**stats, "retention_days": ws.retention_days})
            db.commit()
            if path and path != "-":
                deletion.remove_blob(path)
            done.append({"workspace_id": str(ws.workspace_id), "file_id": str(file_id), **stats})
    return done
