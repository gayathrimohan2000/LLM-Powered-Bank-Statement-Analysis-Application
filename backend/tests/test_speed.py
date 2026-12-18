"""Processing speed paths: remembered column layouts and round-level subcategory passes.

Both must save LLM calls without changing what is extracted or how results are validated.
"""
from collections import Counter

from sqlalchemy import select

from app.models import AIModelSetting
from app.services.extraction.parsers import extract_document
from app.services.llm.prompt_manager import PromptManager
from app.services.understanding import understand_segment
from tests.conftest import SAMPLES, new_api
from tests.fake_llm import FakeLLM

SBI_JAN = "01_SBI_Ravi_Jan.csv"


def _segment(name):
    return extract_document(name, (SAMPLES / name).read_bytes()).segments[0]


def _first_read(llm):
    first = understand_segment(PromptManager(llm, log_calls=False), _segment(SBI_JAN), SBI_JAN)
    assert first.status == "extracted" and first.structure["header_signature"]
    return first


def test_identical_headings_reuse_the_layout_without_layout_calls():
    llm = FakeLLM()
    first = _first_read(llm)
    llm.calls.clear()
    known = {first.structure["header_signature"]: first.structure}
    again = understand_segment(PromptManager(llm, log_calls=False), _segment(SBI_JAN), SBI_JAN, known_layouts=known)
    assert "statement_structure" not in llm.calls and "column_mapping" not in llm.calls
    assert "personal_information" in llm.calls and "bank_account" in llm.calls  # per-document details are still read
    assert again.status == "extracted" and again.structure["layout_reused"]
    assert again.transactions == first.transactions and again.skipped == first.skipped
    assert any("layout reused" in w for w in again.warnings)


def test_layout_that_does_not_fit_falls_back_to_the_model():
    llm = FakeLLM()
    first = _first_read(llm)
    broken = {**first.structure, "debit_column": "No Such Column", "credit_column": "Nor This", "amount_column": None}
    llm.calls.clear()
    again = understand_segment(PromptManager(llm, log_calls=False), _segment(SBI_JAN), SBI_JAN,
                               known_layouts={first.structure["header_signature"]: broken})
    assert "column_mapping" in llm.calls
    assert not again.structure.get("layout_reused") and again.transactions == first.transactions


def test_remembered_currency_must_appear_in_the_new_document():
    llm = FakeLLM()
    first = _first_read(llm)
    foreign = {**first.structure, "currency": "JPY", "structure": {**(first.structure["structure"] or {}), "currency": "JPY"}}
    again = understand_segment(PromptManager(llm, log_calls=False), _segment(SBI_JAN), SBI_JAN,
                               known_layouts={first.structure["header_signature"]: foreign})
    assert again.structure["layout_reused"] and again.structure["currency"] != "JPY"
    assert all(t.get("currency") != "JPY" for t in again.transactions)


def test_subcategory_pass_runs_once_per_category_for_all_batches(client, fake_llm, db):
    api = new_api(client, "speed")
    setting = db.scalar(select(AIModelSetting).where(AIModelSetting.workspace_id == api.ws))
    setting.batch_size = 2  # many small categorisation batches
    db.commit()
    seen: list[tuple[str, int]] = []
    plain_categorise = fake_llm.task_transaction_categorization
    plain_subcategory = fake_llm.task_subcategory_identification

    def categorise_without_subcategories(inp):
        out = plain_categorise(inp)
        for r, t in zip(out.results, inp["transactions"]):
            if t["direction"] == "debit":
                r.category = "Shopping"  # one category spread over several batches
            r.subcategory = None  # every answer now needs the subcategory pass
        return out

    def record_subcategory(inp):
        seen.append((inp["category"], len(inp["transactions"])))
        return plain_subcategory(inp)

    fake_llm.overrides.update(transaction_categorization=categorise_without_subcategories, subcategory_identification=record_subcategory)
    try:
        (res,) = api.upload(SBI_JAN)
    finally:
        fake_llm.overrides.pop("transaction_categorization", None)
        fake_llm.overrides.pop("subcategory_identification", None)
    assert api.get(f"/files/{res['file']['file_id']}/status").json()["file"]["processing_status"] == "completed"
    per_category = Counter(cat for cat, _n in seen)
    assert seen and all(n == 1 for n in per_category.values()), per_category  # one call per category, not per batch
    assert dict(seen)["Shopping"] > 2  # one call covered the Shopping answers of several batches of 2
