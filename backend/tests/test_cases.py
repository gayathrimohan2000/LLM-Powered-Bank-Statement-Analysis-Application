"""Case management and case-level data isolation.

The central scenario: the SAME bank statements are uploaded into two cases. Both cases must process them fully
and independently (own people, accounts, statements, transactions, classifications, reviews), nothing may be
matched, merged or reported across the cases, and each case must still reject duplicates within itself.
"""
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from tests.conftest import SAMPLES, new_api

SBI = "01_SBI_Ravi_Jan.csv"
SBI_FEB = "02_SBI_Ravi_Feb.xlsx"


def counts(api) -> dict:
    out = {}
    for key, url in (("persons", "/persons"), ("accounts", "/accounts"), ("statements", "/statements"),
                     ("transactions", "/transactions"), ("files", "/files")):
        r = api.get(url, params={"page_size": 500})
        assert r.status_code == 200, (url, r.text)
        out[key] = r.json()["total"]
    return out


@pytest.fixture(scope="module")
def two_cases(client, fake_llm):
    """One workspace, two cases, the same two statements uploaded into each."""
    owner = new_api(client, "isolation", with_case=False)
    a = owner.in_case(owner.new_case("Case A — Ravi"))
    b = owner.in_case(owner.new_case("Case B — Ravi again"))
    calls_before = len(fake_llm.calls)
    res_a = a.upload(SBI, SBI_FEB)
    calls_a = fake_llm.calls[calls_before:]
    calls_before = len(fake_llm.calls)
    res_b = b.upload(SBI, SBI_FEB)
    calls_b = fake_llm.calls[calls_before:]
    return {"owner": owner, "a": a, "b": b, "res_a": res_a, "res_b": res_b, "calls_a": calls_a, "calls_b": calls_b}


# ------------------------------------------------------------------ case management

def test_case_crud_and_unique_case_numbers(client):
    api = new_api(client, "crud", with_case=False)
    r1 = client.post("/api/cases", headers=api.h, json={"name": "Loan check — Mehta", "description": "first"})
    r2 = client.post("/api/cases", headers=api.h, json={"name": "Audit 2024"})
    assert r1.status_code == r2.status_code == 201
    c1, c2 = r1.json(), r2.json()
    assert c1["case_number"] != c2["case_number"] and c1["case_number"].startswith("CASE-") and len(c1["case_number"]) == 11
    assert api.post("/cases", json={"name": "loan check — MEHTA"}).status_code == 409  # names are unique per workspace
    r = api.patch(f"/cases/{c1['case_id']}", json={"name": "Loan check — Mehta family", "status": "closed"})
    assert r.status_code == 200 and r.json()["name"] == "Loan check — Mehta family" and r.json()["status"] == "closed"
    assert r.json()["case_number"] == c1["case_number"]  # renaming never changes the case number
    assert api.patch(f"/cases/{c1['case_id']}", json={"name": "Audit 2024"}).status_code == 409
    # a closed case accepts no new statements until it is reopened; its data stays readable
    closed = api.in_case(c1["case_id"])
    one = [("files", (SBI, (SAMPLES / SBI).read_bytes()))]
    assert closed.post("/files/upload", files=one).status_code == 409
    assert closed.post("/files/upload-folder", files=[("files", ("F/" + SBI, (SAMPLES / SBI).read_bytes()))]).status_code == 409
    assert closed.get("/transactions").status_code == 200
    assert api.patch(f"/cases/{c1['case_id']}", json={"status": "open"}).json()["status"] == "open"
    listed = api.get("/cases", params={"search": "audit"}).json()
    assert [c["case_id"] for c in listed["items"]] == [c2["case_id"]]
    # deletion needs the case number as confirmation
    assert api.delete(f"/cases/{c2['case_id']}", params={"confirm": "CASE-999999"}).status_code == 422
    assert api.delete(f"/cases/{c2['case_id']}", params={"confirm": c2["case_number"]}).status_code == 200
    assert api.get(f"/cases/{c2['case_id']}").status_code == 404
    actions = [x["action"] for x in api.get("/audit-logs").json()["items"]]
    assert {"case.create", "case.update", "case.delete"} <= set(actions)


def test_case_header_is_validated(client):
    api = new_api(client, "hdr")
    other = new_api(client, "hdr-other")
    base = {"Authorization": f"Bearer {api.token}", "X-Workspace-ID": str(api.ws)}
    assert client.get("/api/transactions", headers=base).status_code == 422  # case-scoped endpoint without a case
    assert client.get("/api/transactions", headers={**base, "X-Case-ID": "not-a-uuid"}).status_code == 400
    assert client.get("/api/transactions", headers={**base, "X-Case-ID": str(uuid.uuid4())}).status_code == 404
    # a case of another workspace is not found, even for a valid user
    assert client.get("/api/transactions", headers={**base, "X-Case-ID": str(other.case)}).status_code == 404
    assert client.get(f"/api/cases/{other.case}", headers=base).status_code == 404
    # workspace-level pages work without a case
    assert client.get("/api/categories", headers=base).status_code == 200
    assert client.get("/api/cases", headers=base).status_code == 200


def test_viewer_cannot_manage_cases(client, db):
    from app.models import WorkspaceMember
    api = new_api(client, "viewer-cases")
    db.execute(WorkspaceMember.__table__.update().where(WorkspaceMember.workspace_id == api.ws).values(role="viewer"))
    db.commit()
    assert api.get("/cases").status_code == 200
    assert api.post("/cases", json={"name": "nope"}).status_code == 403
    assert api.patch(f"/cases/{api.case}", json={"name": "nope"}).status_code == 403
    assert api.get("/transactions").status_code == 200


# ------------------------------------------------------------------ identical statements in two cases

def test_identical_statements_are_processed_fully_in_both_cases(two_cases):
    a, b = two_cases["a"], two_cases["b"]
    for res in (two_cases["res_a"], two_cases["res_b"]):
        assert [r["accepted"] for r in res] == [True, True], res  # never flagged as duplicates of the other case
        assert all(r["outcome"] == "new" for r in res)
    ca, cb = counts(a), counts(b)
    assert ca == cb, (ca, cb)
    # Jan 12 rows + Feb 11 rows of which 4 overlap Jan (ground truth: 7 new) -> 19, the same in both cases
    assert ca["transactions"] == 12 + 7 and ca["files"] == 2 and ca["persons"] >= 1 and ca["accounts"] >= 1
    for api in (a, b):
        files = api.get("/files").json()["items"]
        assert {f["processing_status"] for f in files} <= {"completed", "needs_review"}, files
        assert all(f["duplicate_of_file_id"] is None for f in files)


def test_cases_share_no_rows(two_cases, db):
    from app.models import (
        AccountHolder, BankAccount, BankStatement, PersonalInformation, Transaction, TransactionClassification, TransactionSource,
        UploadedFile,
    )
    a, b = two_cases["a"], two_cases["b"]
    for model, pk in ((PersonalInformation, "person_id"), (BankAccount, "account_id"), (BankStatement, "statement_id"),
                      (Transaction, "transaction_id"), (UploadedFile, "file_id"), (AccountHolder, "holder_id")):
        ids_a = set(db.scalars(select(getattr(model, pk)).where(model.case_id == a.case)))
        ids_b = set(db.scalars(select(getattr(model, pk)).where(model.case_id == b.case)))
        assert ids_a and ids_b and not ids_a & ids_b, model.__name__
    # the same PAN and the same account number exist once in EACH case (identity keys are unique per case only)
    pan_fps = db.execute(select(PersonalInformation.pan_fingerprint, func.count()).where(
        PersonalInformation.case_id.in_([a.case, b.case]), PersonalInformation.pan_fingerprint.is_not(None))
        .group_by(PersonalInformation.pan_fingerprint)).all()
    assert pan_fps and all(n == 2 for _fp, n in pan_fps)
    acc_fps = db.execute(select(BankAccount.account_fingerprint, func.count()).where(BankAccount.case_id.in_([a.case, b.case]))
                         .group_by(BankAccount.account_fingerprint)).all()
    assert acc_fps and all(n == 2 for _fp, n in acc_fps)
    # every child row points to parents of its own case
    for src_case, txn_case, st_case in db.execute(
            select(TransactionSource.case_id, Transaction.case_id, BankStatement.case_id)
            .join(Transaction, Transaction.transaction_id == TransactionSource.transaction_id)
            .join(BankStatement, BankStatement.statement_id == TransactionSource.statement_id)
            .where(TransactionSource.case_id.in_([a.case, b.case]))):
        assert src_case == txn_case == st_case
    for cls_case, txn_case in db.execute(select(TransactionClassification.case_id, Transaction.case_id).join(
            Transaction, Transaction.transaction_id == TransactionClassification.transaction_id)
            .where(Transaction.case_id.in_([a.case, b.case]))):
        assert cls_case == txn_case


def test_matching_and_llm_requests_never_see_the_other_case(two_cases, db):
    from app.models import AICallLog, ClassificationCache, ManualReviewItem, TransactionClassification
    a, b = two_cases["a"], two_cases["b"]
    # case B behaved exactly like a fresh case: the same LLM requests as case A, no cache reuse from case A
    assert sorted(two_cases["calls_a"]) == sorted(two_cases["calls_b"])
    assert "transaction_categorization" in two_cases["calls_b"]
    sa = sorted(db.scalars(select(TransactionClassification.classification_status).where(TransactionClassification.case_id == a.case)))
    sb = sorted(db.scalars(select(TransactionClassification.classification_status).where(TransactionClassification.case_id == b.case)))
    assert sa == sb
    assert db.scalar(select(func.count()).select_from(ClassificationCache).where(ClassificationCache.case_id == b.case)) == \
        db.scalar(select(func.count()).select_from(ClassificationCache).where(ClassificationCache.case_id == a.case))
    # no "possible duplicate person" between the cases: Ravi of case B was never compared with Ravi of case A
    for api in (a, b):
        items = api.get("/review", params={"review_type": "possible_duplicate_person", "status": "pending"}).json()["items"]
        assert items == []
    reviews_b = set(db.scalars(select(ManualReviewItem.case_id).where(ManualReviewItem.workspace_id == b.ws)))
    assert reviews_b <= {uuid.UUID(a.case), uuid.UUID(b.case)}
    # every LLM call is logged against the case whose data it carried
    logged = set(db.scalars(select(AICallLog.case_id).where(AICallLog.workspace_id == a.ws)))
    assert {uuid.UUID(a.case), uuid.UUID(b.case)} <= logged


def test_one_case_cannot_reach_the_others_records(two_cases):
    a, b = two_cases["a"], two_cases["b"]
    txn_a = a.get("/transactions", params={"page_size": 1}).json()["items"][0]["transaction_id"]
    person_a = a.get("/persons").json()["items"][0]["person_id"]
    account_a = a.get("/accounts").json()["items"][0]["account_id"]
    statement_a = a.get("/statements").json()["items"][0]["statement_id"]
    file_a = a.get("/files").json()["items"][0]["file_id"]
    for url in (f"/transactions/{txn_a}", f"/persons/{person_a}", f"/accounts/{account_a}", f"/statements/{statement_a}",
                f"/files/{file_a}/status", f"/persons/{person_a}/accounts"):
        assert a.get(url).status_code == 200, url
        assert b.get(url).status_code == 404, url
    assert b.delete(f"/files/{file_a}").status_code == 404
    assert b.post(f"/transactions/{txn_a}/classification", json={"category_id": str(uuid.uuid4())}).status_code in (404, 422)
    assert b.patch(f"/persons/{person_a}", json={"full_name": "Hijacked"}).status_code == 404
    # filters naming another case's ids return nothing instead of that case's data
    assert b.get("/transactions", params={"account_id": account_a}).json()["total"] == 0
    s = b.get("/dashboard/summary", params={"account_id": account_a}).json()
    assert all(k["transaction_count"] == 0 for k in s["kpis"]["by_currency"]) if s["kpis"].get("by_currency") else True


def test_dashboards_reports_and_chat_are_per_case(two_cases, client):
    a, b = two_cases["a"], two_cases["b"]
    ka, kb = a.get("/dashboard/summary").json()["kpis"], b.get("/dashboard/summary").json()["kpis"]
    assert ka == kb  # identical data -> identical, separate figures (not doubled)
    csv_a = a.get("/reports/export", params={"report_type": "transactions", "format": "csv"})
    assert csv_a.status_code == 200
    assert csv_a.text.strip().count("\n") == 19  # header + this case's 19 rows only (not 38)
    opts = b.get("/dashboard/options").json()
    assert len(opts["persons"]) == len(a.get("/dashboard/options").json()["persons"])
    ans = b.post("/chat", json={"question": "How many transactions are there?"})
    assert ans.status_code == 200


def test_deleting_data_in_one_case_leaves_the_other_untouched(client):
    owner = new_api(client, "del", with_case=False)
    a = owner.in_case(owner.new_case("keep"))
    b = owner.in_case(owner.new_case("drop"))
    a.upload(SBI)
    b.upload(SBI)
    before = counts(a)
    fid = b.get("/files").json()["items"][0]["file_id"]
    assert b.delete(f"/files/{fid}").status_code == 200
    assert counts(b)["transactions"] == 0 and counts(a) == before
    case_b = owner.get(f"/cases/{b.case}").json()
    assert owner.delete(f"/cases/{b.case}", params={"confirm": case_b["case_number"]}).status_code == 200
    assert counts(a) == before
    assert b.get("/transactions").status_code == 404  # the case is gone


# ------------------------------------------------------------------ duplicates within one case

def test_duplicates_are_still_rejected_inside_a_case(two_cases):
    a = two_cases["a"]
    before = counts(a)
    again = a.upload(SBI)[0]
    assert not again["accepted"] and again["outcome"] == "duplicate"  # same file, same case
    # an alternative export of the same month: overlapping rows are linked, never imported twice
    alt = a.upload("11_SBI_Ravi_Jan_AltExport.csv")[0]
    assert alt["accepted"]
    after = counts(a)
    assert after["transactions"] - before["transactions"] == 2  # only the 2 genuinely new rows (ground truth)
    assert after["persons"] == before["persons"] and after["accounts"] == before["accounts"]
    # the other case is not affected by any of this
    assert counts(two_cases["b"])["transactions"] == before["transactions"]


def test_database_refuses_cross_case_links(two_cases, db):
    from app.core.case_scope import CaseScopeViolation, set_case_scope
    from app.models import AccountHolder, BankAccount, PersonalInformation, Transaction
    a, b = two_cases["a"], two_cases["b"]
    person_a = db.scalar(select(PersonalInformation).where(PersonalInformation.case_id == a.case))
    account_b = db.scalar(select(BankAccount).where(BankAccount.case_id == b.case))
    # composite (person_id, case_id) / (account_id, case_id) foreign keys reject a holder spanning two cases
    db.add(AccountHolder(workspace_id=a.ws, case_id=a.case, person_id=person_a.person_id, account_id=account_b.account_id,
                         ownership_type="primary", verification_status="verified"))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
    # a session bound to case A refuses to write a row of case B ...
    set_case_scope(db, a.case)
    try:
        txn_b = db.scalar(select(Transaction).where(Transaction.case_id == b.case))
        assert txn_b is None  # ... and cannot even read it
        db.add(PersonalInformation(workspace_id=a.ws, case_id=b.case, full_name="x"))
        with pytest.raises(CaseScopeViolation):
            db.flush()
    finally:
        db.rollback()
        set_case_scope(db, None)


# ------------------------------------------------------------------ folder uploads

def _folder(files: dict[str, bytes]):
    return [("files", (path, data)) for path, data in files.items()]


def test_folder_upload_maps_every_file_to_the_case_and_skips_unchanged_files(client, db):
    from app.models import BankStatement, PersonalInformation, Transaction, UploadedFile
    owner = new_api(client, "folder", with_case=False)
    a = owner.in_case(owner.new_case("Folder case"))
    sbi, feb, icici = (SAMPLES / SBI).read_bytes(), (SAMPLES / SBI_FEB).read_bytes(), (SAMPLES / "04_ICICI_Priya.json").read_bytes()
    folder = {"Statements/2024/jan/sbi.csv": sbi, "Statements/2024/feb/sbi.xlsx": feb, "Statements/.DS_Store": b"\x00\x01",
              "Statements/notes/readme.docx": b"PK\x03\x04 not a statement"}
    r = a.post("/files/upload-folder", files=_folder(folder))
    assert r.status_code == 201, r.text
    body = r.json()
    batch = body["batch"]
    assert batch["folder_name"] == "Statements" and batch["total_files"] == 4
    assert (batch["new_files"], batch["skipped_files"], batch["modified_files"], batch["rejected_files"]) == (2, 0, 0, 2)
    by_path = {x["relative_path"]: x for x in body["results"]}
    assert by_path["Statements/2024/jan/sbi.csv"]["outcome"] == "new"
    assert by_path["Statements/.DS_Store"]["outcome"] == "rejected"
    # every file — subfolders included — and everything extracted from it carries the case id
    files = list(db.scalars(select(UploadedFile).where(UploadedFile.batch_id == uuid.UUID(batch["batch_id"]))))
    assert {f.relative_path for f in files} == {"Statements/2024/jan/sbi.csv", "Statements/2024/feb/sbi.xlsx"}
    assert {f.case_id for f in files} == {uuid.UUID(a.case)}
    for model in (BankStatement, Transaction, PersonalInformation):
        assert set(db.scalars(select(model.case_id).where(model.workspace_id == a.ws))) == {uuid.UUID(a.case)}
    n_txn = counts(a)["transactions"]

    # the same folder again, with one changed file and one new file
    folder2 = {**folder, "Statements/2024/jan/sbi.csv": sbi + b"\n", "Statements/2024/icici.json": icici}
    r2 = a.post("/files/upload-folder", files=_folder(folder2))
    b2 = r2.json()
    out = {x["relative_path"]: x["outcome"] for x in b2["results"]}
    assert out["Statements/2024/feb/sbi.xlsx"] == "skipped"  # identical (case, hash): not processed again
    assert out["Statements/2024/jan/sbi.csv"] == "modified"  # same path, new content: processed
    assert out["Statements/2024/icici.json"] == "new"
    assert (b2["batch"]["new_files"], b2["batch"]["modified_files"], b2["batch"]["skipped_files"]) == (1, 1, 1)
    # the modified file contains the same transactions: linked, not imported twice; ICICI adds its own rows
    assert counts(a)["transactions"] == n_txn + 5  # ICICI's 5 rows; the re-exported SBI file adds none
    batches = a.get("/files/batches").json()
    assert batches["total"] == 2

    # the same folder under ANOTHER case is processed from scratch (never skipped because of case A)
    b = owner.in_case(owner.new_case("Folder case B"))
    r3 = b.post("/files/upload-folder", files=_folder(folder)).json()
    assert r3["batch"]["new_files"] == 2 and r3["batch"]["skipped_files"] == 0


def test_folder_upload_in_parts_continues_one_batch(client):
    owner = new_api(client, "parts", with_case=False)
    a = owner.in_case(owner.new_case("Parts"))
    first = a.post("/files/upload-folder", files=_folder({"Bank/a/sbi.csv": (SAMPLES / SBI).read_bytes()}),
                   data={"folder_name": "Bank"}).json()
    bid = first["batch"]["batch_id"]
    second = a.post("/files/upload-folder", files=_folder({"Bank/b/feb.xlsx": (SAMPLES / SBI_FEB).read_bytes()}),
                    data={"batch_id": bid}).json()
    assert second["batch"]["batch_id"] == bid and second["batch"]["total_files"] == 2 and second["batch"]["new_files"] == 2
    other = owner.in_case(owner.new_case("Parts other"))
    assert other.post("/files/upload-folder", files=_folder({"x/y.csv": b"a,b"}), data={"batch_id": bid}).status_code == 404
    listed = a.get("/files", params={"batch_id": bid}).json()
    assert listed["total"] == 2
