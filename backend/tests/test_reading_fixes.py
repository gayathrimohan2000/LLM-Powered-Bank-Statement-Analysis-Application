"""Reading fixes found with real-world style exports (synthetic data, no real people or accounts):

* a date format described with a literal month ("DD-Mar-YYYY") must not default every date to January;
* a column mapping that contradicts the table (signed amounts named as the debit column, values named as headings)
  is sent back to the model instead of being applied;
* account details on a separate workbook sheet, or repeated in columns on every row, reach the details step.
"""
import io
from datetime import date

import pytest

from app.services.extraction.parsers import extract_document
from app.services.llm.client import SchemaViolation
from app.services.llm.prompt_manager import PromptManager
from app.services.normalization import choose_date_format, hint_to_strptime, parse_date
from app.services.understanding import (
    check_printed_balances, direction_contradictions, mapping_problems, repair_mapping, understand_segment,
)
from tests.fake_llm import FakeLLM

# ------------------------------------------------------------------ dates


@pytest.mark.parametrize("hint", ["DD-Mar-YYYY", "dd-mar-yyyy", "DD-MMM-YYYY", None])
def test_month_name_in_a_format_hint_reads_the_real_month(hint):
    values = [f"{d:02d}-Mar-2024" for d in range(1, 16)]
    fmt = choose_date_format(values, hint)
    assert parse_date(values[0], fmt) == date(2024, 3, 1) and parse_date(values[-1], fmt) == date(2024, 3, 15)


def test_incomplete_format_is_never_used():
    assert hint_to_strptime("%d-Mar-%Y") is None  # no month directive: would silently mean January
    assert hint_to_strptime("DD-Month") is None
    assert hint_to_strptime("DD-March-YYYY") == "%d-%B-%Y"
    assert hint_to_strptime("YYYY-MM-DD") == "%Y-%m-%d"


# ------------------------------------------------------------------ column mapping checks

SIGNED_HEADER = ["Account No", "Transaction Date", "Particulars", "Signed Amount", "Running Balance"]
SIGNED_ROWS = [["900", "01-Mar-2024", "NEFT SALARY", "75000", "145000"], ["900", "02-Mar-2024", "UPI FEES", "-9500", "135500"]]
DRCR_HEADER = ["Value Date", "Description", "Amount", "Dr/Cr", "Closing Balance"]
DRCR_ROWS = [["2024-02-01", "NEFT SALARY", "70000", "CR", "130000"], ["2024-02-02", "UPI FEES", "9000", "DR", "121000"]]


def _m(**kw):
    base = {k: None for k in ("date_column", "value_date_column", "debit_column", "credit_column", "amount_column",
                              "direction_column", "balance_column", "reference_column", "currency_column")}
    return {**base, "description_columns": [], **kw}


def test_signed_amounts_named_as_debit_column_are_rejected():
    bad = _m(date_column="Transaction Date", description_columns=["Particulars"], debit_column="Signed Amount",
             amount_sign_convention="negative_is_debit")
    problems = mapping_problems(bad, SIGNED_HEADER, SIGNED_ROWS)
    assert any("signed amount" in p for p in problems)
    good = _m(date_column="Transaction Date", description_columns=["Particulars"], amount_column="Signed Amount",
              balance_column="Running Balance", amount_sign_convention="negative_is_debit")
    assert mapping_problems(good, SIGNED_HEADER, SIGNED_ROWS) == []


def test_cell_values_named_as_columns_are_rejected():
    bad = _m(date_column="Value Date", description_columns=["Description"], debit_column="Dr", credit_column="CR",
             direction_column="Dr/Cr")
    problems = mapping_problems(bad, DRCR_HEADER, DRCR_ROWS)
    assert any("'Dr' is not one of the column headings" in p for p in problems)
    assert any("no amount_column" in p for p in problems)
    same = _m(date_column="Value Date", description_columns=["Description"], amount_column="Amount", debit_column="Dr/Cr",
              direction_column="Dr/Cr")
    assert any("direction_column must be" in p for p in mapping_problems(same, DRCR_HEADER, DRCR_ROWS))
    good = _m(date_column="Value Date", description_columns=["Description"], amount_column="Amount", direction_column="Dr/Cr",
              balance_column="Closing Balance", amount_sign_convention="indicator_column")
    assert mapping_problems(good, DRCR_HEADER, DRCR_ROWS) == []


def test_indicator_column_named_as_amount_gets_data_facts_back():
    bad = _m(date_column="Value Date", description_columns=["Description"], credit_column="Dr/Cr")
    problems = mapping_problems(bad, DRCR_HEADER, DRCR_ROWS)
    assert any("'Dr/Cr' holds debit/credit indicator words" in p for p in problems)
    assert any("numbers: ['Amount', 'Closing Balance']" in p and "words: ['Dr/Cr']" in p for p in problems)


def test_amount_named_as_debit_next_to_a_dr_cr_column_is_rejected():
    bad = _m(date_column="Value Date", description_columns=["Description"], debit_column="Amount", direction_column="Dr/Cr")
    assert any("amounts are in one column" in p for p in mapping_problems(bad, DRCR_HEADER, DRCR_ROWS))


@pytest.mark.parametrize("answer", [
    {"debit_column": "Amount", "direction_column": "Dr/Cr"},                          # amount named as debit
    {"debit_column": "Dr/Cr", "amount_column": "Amount", "direction_column": "Dr/Cr"},  # indicator named as debit
    {"credit_column": "Dr/Cr", "amount_column": "Amount"},                             # indicator named as credit, no direction
])
def test_role_mix_ups_proven_by_the_data_are_repaired(answer):
    fixed, notes = repair_mapping(_m(date_column="Value Date", description_columns=["Description"], **answer), DRCR_HEADER, DRCR_ROWS)
    assert notes and fixed["amount_column"] == "Amount" and fixed["direction_column"] == "Dr/Cr"
    assert fixed["debit_column"] is None and fixed["credit_column"] is None
    assert mapping_problems(fixed, DRCR_HEADER, DRCR_ROWS) == []


def test_signed_column_named_as_debit_is_repaired():
    fixed, notes = repair_mapping(_m(date_column="Transaction Date", description_columns=["Particulars"], debit_column="Signed Amount"),
                                  SIGNED_HEADER, SIGNED_ROWS)
    assert notes and fixed["amount_column"] == "Signed Amount" and fixed["amount_sign_convention"] == "negative_is_debit"


PAIR_HEADER = ["Posting Date", "Transaction Details", "Deposit Amount", "Withdrawal Amount", "Available Balance", "UTR"]
PAIR_ROWS = [["02-04-2024", "UPI SCHOOL FEES", "", "10,000.00", "150,000.00", "T-002"],
             ["01-04-2024", "NEFT SALARY", "80,000.00", "", "160,000.00", "T-001"],
             ["31-03-2024", "Opening balance", "", "", "80,000.00", ""]]


def test_missing_deposit_column_is_never_silently_dropped():
    only_debit = _m(date_column="Posting Date", description_columns=["Transaction Details"], debit_column="Withdrawal Amount",
                    balance_column="Available Balance", reference_column="UTR")
    assert any("would be lost" in p for p in mapping_problems(only_debit, PAIR_HEADER, PAIR_ROWS))
    fixed, notes = repair_mapping(only_debit, PAIR_HEADER, PAIR_ROWS)
    assert fixed["credit_column"] == "Deposit Amount" and notes  # the opening-balance row (balance only) is not a gap
    assert mapping_problems(fixed, PAIR_HEADER, PAIR_ROWS) == []


def test_nothing_is_invented_when_the_model_named_no_amount_column():
    fixed, notes = repair_mapping(_m(date_column="Value Date", description_columns=["Description"], direction_column="Dr/Cr"),
                                  DRCR_HEADER, DRCR_ROWS)
    assert fixed["amount_column"] is None and not notes  # left for the model to answer again


def test_running_balance_proves_a_wrong_direction():
    all_debits = [{"row_number": 2, "transaction_date": "2024-02-01", "debit": "70000", "credit": None, "balance": "130000"},
                  {"row_number": 3, "transaction_date": "2024-02-02", "debit": "9000", "credit": None, "balance": "121000"},
                  {"row_number": 4, "transaction_date": "2024-02-03", "debit": "13000", "credit": None, "balance": "134000"}]
    assert direction_contradictions(all_debits) == [4]  # balance rose by 13000: it was a credit
    all_debits[2]["debit"], all_debits[2]["credit"] = None, "13000"
    assert direction_contradictions(all_debits) == []


def test_printed_balance_that_contradicts_the_running_balances_is_dropped():
    txns = [{"transaction_date": "2024-03-01", "credit": "75000", "debit": None, "balance": "145000"},
            {"transaction_date": "2024-03-02", "credit": None, "debit": "9500", "balance": "135500"}]
    stmt = {"opening_balance": "70000", "closing_balance": "145000"}  # closing read from the first row
    warns = check_printed_balances(stmt, txns)
    assert stmt == {"opening_balance": "70000", "closing_balance": None} and len(warns) == 1
    ok = {"opening_balance": "70000", "closing_balance": "135500"}
    assert check_printed_balances(ok, txns) == [] and ok["closing_balance"] == "135500"


def test_a_failed_check_is_sent_back_to_the_model():
    class Recorder:
        model = "rec"

        def structured(self, system, user, schema, *, format_schema=None, validator=None, temperature=None):
            self.validator = validator
            raise AssertionError("stop")
    rec = Recorder()

    def check(answer):
        raise SchemaViolation("debit_column 'Dr' is not one of the column headings")
    with pytest.raises(AssertionError):
        PromptManager(rec, log_calls=False).run("connection_test", {"message": "hi"}, check=check)
    with pytest.raises(SchemaViolation, match="not one of the column headings"):
        rec.validator({"answer": "ok", "key_points": []})


# ------------------------------------------------------------------ account details reach the details step

def _workbook(sheets: dict[str, list[list]]) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


SUMMARY = [["Bank", "Example Bank"], ["Account Holder", "Test Holder"], ["Account Number", "990000000002"]]
TXNS = [["Value Date", "Description", "Amount", "Dr/Cr", "Closing Balance"], ["2024-02-01", "NEFT SALARY", 70000, "CR", 130000]]


def test_details_sheet_becomes_context_of_the_only_transaction_sheet():
    doc = extract_document("w.xlsx", _workbook({"Account Summary": SUMMARY, "Transactions": TXNS}))
    assert [s.label for s in doc.segments] == ["Sheet: Transactions"]
    assert any("990000000002" in line and "Account Summary" in line for line in doc.segments[0].context_lines)


def test_details_sheet_is_not_guessed_onto_one_of_several_tables():
    doc = extract_document("w.xlsx", _workbook({"Account Summary": SUMMARY, "Jan": TXNS, "Feb": TXNS}))
    assert len(doc.segments) == 2 and not any(s.context_lines for s in doc.segments)
    assert any("not attached" in w for w in doc.warnings)


def test_details_repeated_on_every_row_are_shown_to_the_details_step():
    csv = ("Account No,Customer Name,Bank,IFSC,Transaction Date,Particulars,Signed Amount,Running Balance\n"
           "990000000003,Test Person,Example,EXMP0000000,01-Mar-2024,NEFT SALARY,75000,145000\n"
           "990000000003,Test Person,Example,EXMP0000000,02-Mar-2024,UPI FEES,-9500,135500\n"
           "990000000003,Test Person,Example,EXMP0000000,03-Mar-2024,UPI GROCERY,-2650,132850\n").encode()
    llm, seen = FakeLLM(), {}
    plain = llm.task_personal_information

    def capture(inp):
        seen["lines"] = inp["document_lines"]
        return plain(inp)
    llm.overrides["personal_information"] = capture
    understand_segment(PromptManager(llm, log_calls=False), extract_document("p.csv", csv).segments[0], "p.csv")
    assert any("Account No: 990000000003" in line and "Customer Name: Test Person" in line for line in seen["lines"])


def test_skipped_rows_with_a_broken_balance_go_to_review():
    # The 02-Apr row has no amount anywhere, yet its balance jumped: a transaction is missing, so nothing is finalised.
    csv = ("Txn Date,Narration,Withdrawal Amt,Closing Balance\n"
           "01-04-2024,UPI GROCERY,1000.00,9000.00\n"
           "02-04-2024,NEFT SALARY,,59000.00\n"
           "03-04-2024,UPI FUEL,2000.00,57000.00\n"
           "04-04-2024,UPI RENT,5000.00,52000.00\n"
           "05-04-2024,UPI FOOD,500.00,51500.00\n").encode()
    seg = understand_segment(PromptManager(FakeLLM(), log_calls=False), extract_document("a.csv", csv).segments[0], "a.csv")
    assert seg.status == "needs_review" and "missing transactions" in seg.failure
