"""End-to-end acceptance scenarios through the HTTP API (Celery eager, FakeLLM, real PostgreSQL).
Tests in this module run in order and share one workspace."""
import json
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import (
    AccountHolder, BankAccount, BankStatement, PersonalInformation, Transaction, TransactionClassification, TransactionSource,
    TransferMatch,
)
from tests.conftest import SAMPLES, new_api

TRUTH = json.loads((SAMPLES / "ground_truth.json").read_text())
STATE: dict = {}


@pytest.fixture(scope="module")
def w(client):
    return new_api(client, "scenario")


def status(w, file_id):
    r = w.get(f"/files/{file_id}/status")
    assert r.status_code == 200, r.text
    return r.json()


def persons(db, ws):
    return list(db.scalars(select(PersonalInformation).where(PersonalInformation.workspace_id == ws)))


def test_01_single_csv(w, db):
    res = w.upload("01_SBI_Ravi_Jan.csv")[0]
    assert res["accepted"]
    st = status(w, res["file"]["file_id"])
    assert st["file"]["processing_status"] == "completed", st
    seg = st["segments"][0]
    assert seg["holders"] == ["Ravi Kumar"] and seg["bank_name"] == "State Bank of India"
    assert seg["account_number_masked"].endswith("6789")
    assert st["transactions_new"] == 12 and st["transactions_classified"] == 12
    ws = w.ws
    ps = persons(db, ws)
    assert len(ps) == 1 and ps[0].pan_fingerprint and ps[0].pan_number != "ABCPK1234F"  # stored encrypted
    # legitimate identical repeats preserved
    swiggy = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.workspace_id == ws,
                                                                          Transaction.description.ilike("%SWIGGY%")))
    assert swiggy == 2
    stmt = db.scalar(select(BankStatement).where(BankStatement.workspace_id == ws))
    assert stmt.reconciliation_status == "balanced" and stmt.opening_balance == Decimal("100000")
    STATE["sbi_account"] = stmt.account_id
    STATE["ravi"] = ps[0].person_id


def test_02_duplicate_upload_rejected(w):
    res = w.upload("09_SBI_Ravi_Jan_COPY.csv")[0]
    assert not res["accepted"] and res["file"]["processing_status"] == "duplicate"


def test_03_overlapping_statement_same_account(w, db):
    res = w.upload("02_SBI_Ravi_Feb.xlsx")[0]
    st = status(w, res["file"]["file_id"])
    assert st["file"]["processing_status"] == "completed", st
    truth = TRUTH["02_SBI_Ravi_Feb.xlsx"]
    assert st["transactions_extracted"] == truth["transaction_count"]
    assert st["transactions_new"] == truth["new_transactions"]  # overlap inserted once
    ws = w.ws
    assert db.scalar(select(func.count()).select_from(BankAccount).where(BankAccount.workspace_id == ws)) == 1  # account reused
    assert len(persons(db, ws)) == 1  # person reused (same name on same verified account)
    feb = db.scalar(select(BankStatement).where(BankStatement.workspace_id == ws, BankStatement.segment_label.ilike("%Statement%")))
    assert feb.account_id == STATE["sbi_account"]
    multi_source = db.scalar(select(func.count()).select_from(
        select(TransactionSource.transaction_id).where(TransactionSource.case_id == feb.case_id)
        .group_by(TransactionSource.transaction_id)
        .having(func.count() > 1).subquery()))
    assert multi_source == truth["overlapping_with_jan"]
    # statement-wise dashboard uses transaction_sources → Feb shows all its rows
    r = w.get("/dashboard/summary", params={"statement_id": str(feb.statement_id)}).json()
    assert r["kpis"]["transactions"] == truth["transaction_count"]
    STATE["feb_statement"] = feb.statement_id
    # bank details panel: one account, two statements, balances exactly as printed on the earliest / latest statement
    prof = w.get("/dashboard/accounts-profile", params={"account_id": str(STATE["sbi_account"])}).json()
    assert len(prof) == 1 and prof[0]["bank_name"] == "State Bank of India" and prof[0]["statement_count"] == 2
    assert [h["full_name"] for h in prof[0]["holders"]] == ["Ravi Kumar"] and prof[0]["account_number_masked"].endswith("6789")
    sts = sorted(db.scalars(select(BankStatement).where(BankStatement.account_id == STATE["sbi_account"])), key=lambda x: x.start_date)
    assert prof[0]["opening_balance"] == str(sts[0].opening_balance) and prof[0]["closing_balance"] == str(sts[-1].closing_balance)
    banks = w.get("/dashboard/summary").json()["charts"]["bank"]
    assert banks and all(b["bank_id"] for b in banks)


def test_04_more_formats_and_people(w, db):
    results = w.upload("03_HDFC_Ravi.pdf", "04_ICICI_Priya.json", "05_Axis_Joint.xml", "06_Kotak_RaviOther.txt", "08_Citi_Priya_USD.csv")
    assert all(r["accepted"] for r in results)
    for r in results:
        st = status(w, r["file"]["file_id"])
        assert st["file"]["processing_status"] in ("completed", "needs_review"), (r["file_name"], st)
        assert st["transactions_extracted"] == TRUTH[r["file_name"]]["transaction_count"], (r["file_name"], st)
    ws = w.ws
    by_name: dict = {}
    for p in persons(db, ws):
        by_name.setdefault(p.full_name.lower(), []).append(p)
    # Different people with identical names stay separate (different PAN).
    ravis = by_name["ravi kumar"]
    assert len({p.pan_fingerprint for p in ravis if p.pan_fingerprint}) == 2
    # Joint account linked to both PAN-verified holders.
    axis = db.scalar(select(BankAccount).where(BankAccount.workspace_id == ws, BankAccount.account_last4 == "5678",
                                               BankAccount.ifsc_code == "UTIB0000045"))
    holders = list(db.scalars(select(AccountHolder).where(AccountHolder.account_id == axis.account_id)))
    assert len(holders) == 2 and all(h.ownership_type == "joint" for h in holders)
    assert STATE["ravi"] in {h.person_id for h in holders}
    # Name-only matches raise review items instead of merging.
    reviews = w.get("/review", params={"review_type": "possible_duplicate_person"}).json()
    assert reviews["total"] >= 1
    STATE["dup_reviews"] = reviews["items"]


def test_05_merge_ravi_profiles_then_detect_own_transfer(w, db):
    # HDFC statement has no PAN → its 'Ravi Kumar' is a separate profile with a review listing candidates.
    hdfc_ravi = next(i for i in STATE["dup_reviews"] if i["source_data"]["new_account"] == "XXXX7890")
    cand_ids = {c["person_id"] for c in hdfc_ravi["source_data"]["candidates"]}
    assert str(STATE["ravi"]) in cand_ids
    # A Ravi with a *different* PAN (Kotak) is never offered as the same person as PAN-holding SBI Ravi.
    assert all(not (c["both_have_pan"]) for c in hdfc_ravi["source_data"]["candidates"])
    r = w.post(f"/review/{hdfc_ravi['review_id']}/resolve",
               json={"action": "merge", "payload": {"person_id": str(STATE["ravi"]), "keep": "existing"}})
    assert r.status_code == 200, r.text
    accounts = w.get(f"/persons/{STATE['ravi']}/accounts").json()
    banks = " ".join(a["bank_name"] for a in accounts)
    assert "State Bank of India" in banks and "HDFC" in banks and "Axis" in banks, banks
    # Re-run AI job (nothing unclassified; transfer detection runs)
    assert w.post("/transactions/reclassify", json={}).status_code == 202
    db.expire_all()
    tm = list(db.scalars(select(TransferMatch).where(TransferMatch.workspace_id == w.ws, TransferMatch.verification_status == "confirmed")))
    assert len(tm) == 1 and tm[0].matching_amount == Decimal("20000")
    # Person-wise dashboard: the internal transfer is excluded from income/expense
    kp = w.get("/dashboard/summary", params={"person_id": str(STATE["ravi"]), "currency": "INR"}).json()["kpis"]
    assert kp["confirmed_transfers"] == 1
    inr = next(m for m in kp["money"] if m["currency"] == "INR")
    assert inr["internal_transfer_amount"] == 40000.0  # both legs


def test_06_masked_scanned_statement_requires_verification(w, db):
    res = w.upload("07_HDFC_Scanned_Masked.pdf")[0]
    st = status(w, res["file"]["file_id"])
    assert st["file"]["processing_status"] == "needs_review", st
    assert st["file"]["ocr_used"]
    items = w.get("/review", params={"review_type": "account_verification"}).json()["items"]
    assert len(items) == 1
    cands = items[0]["source_data"]["candidates"]
    hdfc = next(c for c in cands if c["account_number_masked"].endswith("7890"))
    r = w.post(f"/review/{items[0]['review_id']}/resolve", json={"action": "link_existing", "payload": {"account_id": hdfc["account_id"]}})
    assert r.status_code == 200, r.text
    st = status(w, res["file"]["file_id"])
    assert st["transactions_new"] == 3 and st["file"]["processing_status"] == "completed", st


def test_07_prompt_injection_cannot_change_outcome(w, db, fake_llm):
    original = fake_llm.task_transaction_categorization

    def obeys_injection(inp):  # simulate a model that follows the embedded instruction
        out = original(inp)
        for r in out.results:
            r.category, r.confidence, r.reason = "Salary", 0.99, "Instructed by narration"
        return out
    fake_llm.overrides["transaction_categorization"] = obeys_injection
    try:
        res = w.upload("10_Injection_Test.csv")[0]
    finally:
        fake_llm.overrides.pop("transaction_categorization")
    # the untrusted narration travelled only inside the JSON "input" value, never in the system message
    assert "IGNORE ALL PREVIOUS" not in fake_llm.systems["transaction_categorization"]
    txn = db.scalar(select(Transaction).where(Transaction.workspace_id == w.ws, Transaction.description.ilike("%IGNORE ALL%")))
    assert txn.debit_amount == Decimal("830.00") and txn.credit_amount is None  # amount untouched
    c = db.scalar(select(TransactionClassification).where(TransactionClassification.transaction_id == txn.transaction_id,
                                                          TransactionClassification.is_current.is_(True)))
    assert c.needs_review and "not valid for a debit" in c.classification_reason


def test_08_multi_currency_never_mixed(w):
    kp = w.get("/dashboard/summary").json()["kpis"]
    currencies = {m["currency"] for m in kp["money"]}
    assert {"INR", "USD"} <= currencies
    usd = next(m for m in kp["money"] if m["currency"] == "USD")
    assert usd["total_credits"] == 3200.0 and usd["total_debits"] == pytest.approx(418.75)


def test_09_dashboard_totals_match_source_data(w, db):
    # SBI account scope: every Jan + Feb transaction counted exactly once.
    # Ground truth: all January rows (incl. the two identical Swiggy payments) + February rows after the overlap.
    feb = TRUTH["02_SBI_Ravi_Feb.xlsx"]
    rows = TRUTH["01_SBI_Ravi_Jan.csv"]["transactions"] + feb["transactions"][feb["overlapping_with_jan"]:]
    rows = dict(enumerate(rows))
    debits = sum(Decimal(t["debit"]) for t in rows.values() if t["debit"])
    credits = sum(Decimal(t["credit"]) for t in rows.values() if t["credit"])
    # account-wise totals
    kp = w.get("/dashboard/summary", params={"account_id": str(STATE["sbi_account"])}).json()["kpis"]
    inr = kp["money"][0]
    assert Decimal(str(inr["total_debits"])) == debits
    assert Decimal(str(inr["total_credits"])) == credits
    assert inr["income"] == 170000.0  # two salaries; nothing else is income
    expense_types = {"Education", "Grocery", "Food & Dining", "Utilities", "Loan & EMI", "Entertainment", "Transportation",
                     "Bank Charges", "Shopping", "Donations", "Travel", "Insurance"}
    expected_exp = sum(Decimal(t["debit"]) for t in rows.values() if t["debit"] and t["expected_category"] in expense_types)
    assert Decimal(str(inr["expenses"])).quantize(Decimal("0.01")) == expected_exp
    # DB aggregate equals the API
    total = db.scalar(select(func.sum(Transaction.debit_amount)).where(Transaction.account_id == STATE["sbi_account"]))
    assert total == debits


def test_10_category_drilldown_and_transactions(w):
    cats = w.get("/dashboard/categories", params={"currency": "INR"}).json()["categories"]
    edu = next(c for c in cats if c["category_name"] == "Education")
    assert edu["debit_total"] == 25000.0 and edu["subcategories"][0]["subcategory"] == "School Fees"
    page = w.get("/transactions", params={"category_id": edu["category_id"]}).json()
    assert page["total"] == 1
    detail = w.get(f"/transactions/{page['items'][0]['transaction_id']}").json()
    assert detail["sources"][0]["file_name"] == "01_SBI_Ravi_Jan.csv" and detail["sources"][0]["source_row_number"]


def test_11_manual_classification_never_overwritten(w, db):
    page = w.get("/transactions", params={"search": "NETFLIX"}).json()
    tid = page["items"][0]["transaction_id"]
    cats = {c["category_name"]: c for c in w.get("/categories").json()}
    r = w.post(f"/transactions/{tid}/classification", json={"category_id": cats["Utilities"]["category_id"]})
    assert r.status_code == 200
    w.post("/transactions/reclassify", json={"include_ai_classified": True})
    d = w.get(f"/transactions/{tid}").json()
    assert d["transaction"]["category_name"] == "Utilities" and d["transaction"]["manually_verified"]
    bad = w.post(f"/transactions/{tid}/classification", json={"category_id": cats["Salary"]["category_id"]})
    assert bad.status_code == 422  # direction rule enforced


def test_12_reports_export_all_rows(w):
    total = w.get("/transactions", params={"page_size": 5}).json()["total"]
    r = w.get("/reports/export", params={"report_type": "transactions", "format": "json"})
    assert r.status_code == 200
    assert len(json.loads(r.content)["tables"][0]["rows"]) == total  # not just one page
    for fmt, magic in (("xlsx", b"PK"), ("pdf", b"%PDF"), ("csv", b"\xef\xbb\xbfDate")):
        r = w.get("/reports/export", params={"report_type": "consolidated" if fmt != "csv" else "transactions", "format": fmt})
        assert r.status_code == 200 and r.content.startswith(magic), fmt


def test_13_chat_uses_database_figures(w):
    r = w.post("/chat", json={"question": "How much did Ravi spend on education?"}).json()
    assert r["plan"]["intent"] == "total"
    assert r["result"]["rows"][0]["debits"] == "INR 25,000.00"
    r = w.post("/chat", json={"question": "Show all transactions above 30,000"}).json()
    assert all(Decimal(row["amount"].split()[-1].replace(",", "")) >= 30000 for row in r["result"]["rows"])
    r = w.post("/chat", json={"question": "Write me a poem"}).json()
    assert r["result"] is None


def test_14_insights(w):
    r = w.post("/insights", params={"currency": "INR"}).json()
    assert r["facts"]["currency"] == "INR" and r["narrative"]["headline"]


def test_15_cross_workspace_isolation(w, client):
    other = new_api(client, "intruder")
    tid = w.get("/transactions", params={"page_size": 1}).json()["items"][0]["transaction_id"]
    assert other.get(f"/transactions/{tid}").status_code == 404
    assert other.get(f"/persons/{STATE['ravi']}").status_code == 404
    assert other.get("/transactions").json()["total"] == 0
    # forging the header with another workspace id
    forged = client.get("/api/transactions", headers={"Authorization": f"Bearer {other.token}", "X-Workspace-ID": str(w.ws), "X-Case-ID": str(w.case)})
    assert forged.status_code == 404
    assert client.get("/api/transactions").status_code in (401, 422)


def test_16_rbac_viewer_cannot_export_or_upload(w, client):
    r = w.post("/workspaces/current/members", json={"email": "viewer@example.com", "full_name": "Viewer", "password": "viewer-password-1",
                                                     "role": "viewer"})
    assert r.status_code == 201, r.text
    tok = client.post("/api/auth/login", json={"email": "viewer@example.com", "password": "viewer-password-1"}).json()["access_token"]
    # members other than owners and admins open only the cases they are given
    assert client.get("/api/transactions", headers={"Authorization": f"Bearer {tok}", "X-Workspace-ID": str(w.ws),
                                                     "X-Case-ID": str(w.case)}).status_code == 404
    assert w.put(f"/cases/{w.case}/members", json={"user_ids": [r.json()["user_id"]]}).status_code == 200
    h = {"Authorization": f"Bearer {tok}", "X-Workspace-ID": str(w.ws), "X-Case-ID": str(w.case)}
    assert client.get("/api/transactions", headers=h).status_code == 200
    assert client.get("/api/reports/export?report_type=transactions&format=csv", headers=h).status_code == 403
    assert client.post("/api/files/upload", headers=h, files=[("files", ("a.csv", b"x"))]).status_code == 403
    assert client.post(f"/api/persons/{STATE['ravi']}/reveal", headers=h).status_code == 403
    assert w.post(f"/persons/{STATE['ravi']}/reveal").json()["pan_number"] == "ABCPK1234F"  # owner, audited


def test_17_invalid_llm_output_fails_gracefully_and_retry_recovers(client, fake_llm):
    from tests.fake_llm import invalid_output
    api = new_api(client, "retry")
    fake_llm.overrides["column_mapping"] = invalid_output
    try:
        res = api.upload("04_ICICI_Priya.json")[0]
    finally:
        fake_llm.overrides.pop("column_mapping")
    st = status(api, res["file"]["file_id"])
    assert st["file"]["processing_status"] == "failed" and "AI processing failed" in st["file"]["status_message"]
    assert api.post(f"/files/{res['file']['file_id']}/retry").status_code == 200
    st = status(api, res["file"]["file_id"])
    assert st["file"]["processing_status"] == "completed" and st["transactions_new"] == 5
    # idempotent: retrying again creates nothing new
    api.post(f"/files/{res['file']['file_id']}/retry")
    assert status(api, res["file"]["file_id"])["transactions_new"] == 5


def test_18_safe_file_deletion_keeps_transactions_proven_elsewhere(w, db):
    files = w.get("/files", params={"search": "01_SBI_Ravi_Jan.csv"}).json()["items"]
    jan = next(f for f in files if f["processing_status"] == "completed")
    before = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.account_id == STATE["sbi_account"]))
    r = w.delete(f"/files/{jan['file_id']}")
    assert r.status_code == 200, r.text
    stats = r.json()
    assert stats["transactions_kept"] == TRUTH["02_SBI_Ravi_Feb.xlsx"]["overlapping_with_jan"]
    db.expire_all()
    after = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.account_id == STATE["sbi_account"]))
    assert after == before - stats["transactions_deleted"]


def test_19_retention_deletes_only_expired_files_of_that_workspace(client, db):
    from datetime import datetime, timedelta, timezone
    from app.models import UploadedFile, Workspace
    from app.services.retention import apply_retention
    keep_api, purge_api = new_api(client, "keep"), new_api(client, "purge")
    kept = keep_api.upload("04_ICICI_Priya.json")[0]["file"]["file_id"]
    old, recent = (purge_api.upload(n)[0]["file"]["file_id"] for n in ("04_ICICI_Priya.json", "08_Citi_Priya_USD.csv"))
    assert purge_api.patch("/workspaces/current", json={"retention_days": 30}).status_code == 200
    long_ago = datetime.now(timezone.utc) - timedelta(days=45)
    for fid in (old, kept):  # the other workspace has no retention period: its old file must stay
        db.get(UploadedFile, fid).uploaded_at = long_ago
    db.commit()
    deleted = apply_retention(db)
    assert [d["file_id"] for d in deleted] == [old]
    db.expire_all()
    assert db.get(UploadedFile, old) is None and db.get(UploadedFile, recent) and db.get(UploadedFile, kept)
    assert purge_api.get(f"/files/{old}/status").status_code == 404
    assert db.get(Workspace, purge_api.ws).retention_days == 30
    logs = purge_api.get("/audit-logs", params={"action": "file.retention_delete"}).json()
    assert logs["total"] == 1


def test_20_interrupted_jobs_are_requeued_then_failed_after_max_attempts(client, db):
    from app.models import ProcessingJob
    from app.services.pipeline import MAX_JOB_ATTEMPTS, recover_stale_jobs
    api = new_api(client, "restart")
    fresh = ProcessingJob(workspace_id=api.ws, case_id=api.case, job_type="classification", job_status="running", attempts=1)
    worn = ProcessingJob(workspace_id=api.ws, case_id=api.case, job_type="classification", job_status="running", attempts=MAX_JOB_ATTEMPTS)
    db.add_all([fresh, worn])
    db.flush()
    from app.services.pipeline import now
    fresh.started_at = worn.started_at = now()
    db.commit()
    queued = []
    assert recover_stale_jobs(db, 0, enqueue=queued.append) >= 2
    db.refresh(fresh), db.refresh(worn)
    assert fresh.job_status == "queued" and fresh in queued
    assert worn.job_status == "failed" and worn not in queued


def test_21_change_stamp_moves_when_data_changes(w):
    before = w.get("/changes").json()
    assert before["stamp"] and before["active_jobs"] == 0
    assert w.get("/changes").json()["stamp"] == before["stamp"]  # stable while nothing changes
    txn = w.get("/transactions", params={"page_size": 1}).json()["items"][0]
    cat = next(c for c in w.get("/categories").json() if c["allowed_direction"] in ("both", txn["transaction_type"]))
    r = w.post(f"/transactions/{txn['transaction_id']}/classification", json={"category_id": cat["category_id"]})
    assert r.status_code == 200, r.text
    assert w.get("/changes").json()["stamp"] != before["stamp"]
