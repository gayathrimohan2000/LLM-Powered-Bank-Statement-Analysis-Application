"""Stopping or deleting a file while it is being processed takes effect at once, not when the worker next looks."""
import uuid

from app.models import ProcessingJob, UploadedFile
from app.services import pipeline
from tests.conftest import new_api


def _as_if_running(db, file_id: str, job_type: str = "extraction", status: str = "understanding") -> ProcessingJob:
    """The test worker runs eagerly, so put the file back into the middle of processing."""
    f = db.get(UploadedFile, uuid.UUID(file_id))
    f.processing_status = status
    job = ProcessingJob(workspace_id=f.workspace_id, case_id=f.case_id, file_id=f.file_id, job_type=job_type,
                        job_status="running", celery_task_id=str(uuid.uuid4()), started_at=pipeline.now())
    db.add(job)
    db.commit()
    return job


def test_stop_marks_file_and_job_stopped_immediately(client, db):
    api = new_api(client, "stopnow")
    fid = api.upload("01_SBI_Ravi_Jan.csv")[0]["file"]["file_id"]
    job = _as_if_running(db, fid)

    r = api.post(f"/files/{fid}/cancel")
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.get(ProcessingJob, job.job_id).job_status == "cancelled"
    f = db.get(UploadedFile, uuid.UUID(fid))
    assert f.processing_status == "cancelled" and "stopped" in f.status_message.lower()

    # a redelivered task for the stopped job does nothing
    assert pipeline.run_extraction(db, job.job_id) == []
    db.expire_all()
    assert db.get(UploadedFile, uuid.UUID(fid)).processing_status == "cancelled"
    # and it can be processed again later
    assert api.post(f"/files/{fid}/retry").status_code == 200


def test_stop_during_categorisation_keeps_what_was_read(client, db):
    api = new_api(client, "stopcat")
    fid = api.upload("01_SBI_Ravi_Jan.csv")[0]["file"]["file_id"]
    _as_if_running(db, fid, job_type="classification", status="classifying")
    assert api.post(f"/files/{fid}/cancel").status_code == 200
    db.expire_all()
    assert db.get(UploadedFile, uuid.UUID(fid)).processing_status == "partial"


def test_delete_while_processing_stops_and_deletes(client, db):
    api = new_api(client, "delrun")
    fid = api.upload("01_SBI_Ravi_Jan.csv")[0]["file"]["file_id"]
    job = _as_if_running(db, fid)
    job_id = job.job_id

    r = api.delete(f"/files/{fid}")
    assert r.status_code == 200, r.text
    assert api.get(f"/files/{fid}/status").status_code == 404
    db.expire_all()
    # the worker picking up a job whose file is gone exits quietly
    assert pipeline.run_extraction(db, job_id) == []
    pipeline.run_classification(db, job_id)
