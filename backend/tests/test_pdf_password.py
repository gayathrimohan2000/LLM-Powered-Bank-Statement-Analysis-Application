"""Password-protected PDF statements: the password is asked for at upload, checked at once, and never stored."""
import fitz
import pytest

from app.models import UploadedFile
from app.services import storage
from app.services.extraction.document import ExtractionError
from app.services.extraction.parsers import unlock_pdf
from tests.conftest import SAMPLES, new_api

PASSWORD = "RAVI1985"


def _locked_pdf() -> bytes:
    doc = fitz.open(stream=(SAMPLES / "03_HDFC_Ravi.pdf").read_bytes(), filetype="pdf")
    return doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=PASSWORD, owner_pw="owner-" + PASSWORD)


def test_unlock_pdf():
    plain = (SAMPLES / "03_HDFC_Ravi.pdf").read_bytes()
    assert unlock_pdf(plain, None) is plain  # not encrypted: unchanged
    locked = _locked_pdf()
    with pytest.raises(ExtractionError) as e:
        unlock_pdf(locked, None)
    assert e.value.code == "password_required"
    with pytest.raises(ExtractionError) as e:
        unlock_pdf(locked, "wrong")
    assert e.value.code == "wrong_password"
    opened = fitz.open(stream=unlock_pdf(locked, PASSWORD), filetype="pdf")
    assert not opened.needs_pass and opened.page_count >= 1


def test_upload_asks_for_password_and_stores_unlocked_copy(client, fake_llm, db):
    api = new_api(client, "pdfpw")
    locked = _locked_pdf()
    files = [("files", ("hdfc_locked.pdf", locked))]

    r = api.post("/files/upload", files=files)
    assert r.status_code == 201, r.text
    res = r.json()[0]
    assert (res["accepted"], res["outcome"]) == (False, "needs_password")
    assert api.get("/files").json()["total"] == 0  # nothing stored

    res = api.post("/files/upload", files=files, data={"password": "wrong"}).json()[0]
    assert (res["accepted"], res["outcome"]) == (False, "needs_password")
    assert "incorrect" in res["error"].lower()

    res = api.post("/files/upload", files=files, data={"password": PASSWORD}).json()[0]
    assert res["accepted"] and res["outcome"] == "new", res
    f = db.get(UploadedFile, res["file"]["file_id"])
    stored = storage.read(f.file_path)
    assert not fitz.open(stream=stored, filetype="pdf").needs_pass
    assert PASSWORD.encode() not in stored

    # the same locked file again is recognised as a duplicate without asking for the password
    res = api.post("/files/upload", files=files).json()[0]
    assert res["outcome"] == "duplicate"


def test_folder_upload_accepts_password(client, fake_llm):
    api = new_api(client, "pdfpwf")
    files = [("files", ("Bank/hdfc_locked.pdf", _locked_pdf()))]
    body = api.post("/files/upload-folder", files=files).json()
    assert body["results"][0]["outcome"] == "needs_password"
    body = api.post("/files/upload-folder", files=files,
                    data={"password": PASSWORD, "batch_id": body["batch"]["batch_id"]}).json()
    assert body["results"][0]["accepted"] and body["results"][0]["outcome"] == "new"
