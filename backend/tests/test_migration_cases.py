"""The case-management migration preserves data uploaded before cases existed.

Runs on its own scratch database: migrate to the last pre-case revision, insert data the old way (no case_id),
migrate to head and check that everything landed, intact, in one "Existing data" case per workspace. Then
downgrade and upgrade again to prove both directions work with data present.
"""
import uuid
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from tests.conftest import _admin_dsn, base_url

SCRATCH = "bsa_migtest"
PRE_CASE = "02c7d9e4a1b0"


@pytest.fixture
def scratch():
    with psycopg.connect(_admin_dsn(), autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {SCRATCH} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {SCRATCH}")
    url = base_url.rsplit("/", 1)[0] + "/" + SCRATCH
    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.attributes["database_url"] = url
    yield cfg, url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(_admin_dsn(), autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {SCRATCH} WITH (FORCE)")


def _seed(conn, ws_name: str, files: int = 2) -> dict:
    ids = {k: uuid.uuid4() for k in ("ws", "bank", "acc", "person", "stmt", "txn")}
    ids["files"] = [uuid.uuid4() for _ in range(files)]
    conn.execute("INSERT INTO workspaces (workspace_id, name) VALUES (%s, %s)", (ids["ws"], ws_name))
    conn.execute("INSERT INTO banks (bank_id, bank_name, normalized_name) VALUES (%s, %s, %s)",
                 (ids["bank"], f"{ws_name} bank", f"{ws_name.lower()} bank"))
    conn.execute("INSERT INTO personal_information (person_id, workspace_id, full_name, normalized_name, pan_fingerprint, verification_status)"
                 " VALUES (%s, %s, 'Ravi Kumar', 'ravi kumar', 'fp-pan', 'verified')", (ids["person"], ids["ws"]))
    conn.execute("INSERT INTO bank_accounts (account_id, workspace_id, bank_id, account_fingerprint, is_masked, verification_status)"
                 " VALUES (%s, %s, %s, 'fp-acc', false, 'verified')", (ids["acc"], ids["ws"], ids["bank"]))
    conn.execute("INSERT INTO account_holders (holder_id, workspace_id, person_id, account_id, ownership_type, verification_status)"
                 " VALUES (%s, %s, %s, %s, 'primary', 'verified')", (uuid.uuid4(), ids["ws"], ids["person"], ids["acc"]))
    for i, fid in enumerate(ids["files"]):  # the same file uploaded twice before cases existed
        conn.execute("INSERT INTO uploaded_files (file_id, workspace_id, file_name, file_type, file_path, file_hash, file_size,"
                     " processing_status, ocr_used, uploaded_at) VALUES (%s, %s, 'jan.csv', 'csv', '/x', 'samehash', 10,"
                     " 'completed', false, now() + make_interval(secs => %s))", (fid, ids["ws"], i))
    conn.execute("INSERT INTO bank_statements (statement_id, workspace_id, account_id, file_id, segment_index, total_transactions,"
                 " new_transactions, duplicate_transactions, reconciliation_status, processing_status)"
                 " VALUES (%s, %s, %s, %s, 0, 1, 1, 0, 'balanced', 'completed')", (ids["stmt"], ids["ws"], ids["acc"], ids["files"][0]))
    conn.execute("INSERT INTO transactions (transaction_id, workspace_id, account_id, statement_id, transaction_date, description,"
                 " transaction_type, debit_amount, transaction_fingerprint) VALUES (%s, %s, %s, %s, '2024-01-05', 'ATM', 'debit', 500,"
                 " 'fp-txn')", (ids["txn"], ids["ws"], ids["acc"], ids["stmt"]))
    conn.execute("INSERT INTO transaction_sources (source_id, transaction_id, statement_id, source_row_number, match_type, original_record)"
                 " VALUES (%s, %s, %s, 1, 'original', '{}')", (uuid.uuid4(), ids["txn"], ids["stmt"]))
    return ids


def test_case_migration_preserves_existing_data(scratch):
    cfg, dsn = scratch
    command.upgrade(cfg, PRE_CASE)
    with psycopg.connect(dsn, autocommit=True) as conn:
        w1 = _seed(conn, "Alpha")
        w2 = _seed(conn, "Beta", files=1)
        empty_ws = uuid.uuid4()
        conn.execute("INSERT INTO workspaces (workspace_id, name) VALUES (%s, 'Empty')", (empty_ws,))

    command.upgrade(cfg, "head")
    with psycopg.connect(dsn) as conn:
        cases = conn.execute("SELECT workspace_id, case_id, case_number, name, status FROM cases").fetchall()
        assert len(cases) == 2  # one per workspace holding data; none for the empty workspace
        by_ws = {r[0]: r for r in cases}
        assert set(by_ws) == {w1["ws"], w2["ws"]}
        assert all(r[3] == "Existing data" and r[4] == "open" and r[2].startswith("CASE-") for r in cases)
        assert len({r[2] for r in cases}) == 2
        for w in (w1, w2):
            case = by_ws[w["ws"]][1]
            for table in ("personal_information", "bank_accounts", "account_holders", "uploaded_files", "bank_statements",
                          "transactions"):
                rows = conn.execute(f"SELECT case_id FROM {table} WHERE workspace_id = %s", (w["ws"],)).fetchall()
                assert rows and {r[0] for r in rows} == {case}, table
            assert conn.execute("SELECT case_id FROM transaction_sources WHERE transaction_id = %s", (w["txn"],)).fetchone()[0] == case
            # data itself untouched
            assert conn.execute("SELECT description, debit_amount FROM transactions WHERE transaction_id = %s",
                                (w["txn"],)).fetchone() == ("ATM", 500)
        # the second identical upload became a duplicate of the first, so the new (case, hash) rule holds
        st = dict(conn.execute("SELECT file_id, processing_status FROM uploaded_files WHERE workspace_id = %s", (w1["ws"],)).fetchall())
        assert st == {w1["files"][0]: "completed", w1["files"][1]: "duplicate"}
        assert conn.execute("SELECT duplicate_of_file_id FROM uploaded_files WHERE file_id = %s",
                            (w1["files"][1],)).fetchone()[0] == w1["files"][0]
        # the same PAN/account fingerprints now coexist in different cases
        assert conn.execute("SELECT count(*) FROM personal_information WHERE pan_fingerprint = 'fp-pan'").fetchone()[0] == 2

    command.downgrade(cfg, PRE_CASE)
    with psycopg.connect(dsn) as conn:
        assert conn.execute("SELECT count(*) FROM transactions").fetchone()[0] == 2
        assert conn.execute("SELECT to_regclass('cases')").fetchone()[0] is None
    command.upgrade(cfg, "head")
    with psycopg.connect(dsn) as conn:
        assert conn.execute("SELECT count(*) FROM transactions WHERE case_id IS NOT NULL").fetchone()[0] == 2
