"""Legacy plain-text prompt engine — evaluation baseline only.

Implements the same `run(prompt_id, data)` interface as PromptManager but sends the frozen
pre-JSON prompts from legacy_prompts.py, reproducing the old call pattern:
  * one combined structure+mapping call per table segment (no separate structure step),
  * no structure step for text segments (keyword heading scan),
  * one combined metadata call for personal + account information,
  * no subcategory pass, no relationship suggestions before finalisation, no duplicate judgement,
  * the old person-match prompt for possible-duplicate-person reviews.
Answers are converted to the new response contracts so the rest of the pipeline is identical.
Selected per workspace with ai_model_settings.prompt_engine = 'legacy_text'.
"""
from __future__ import annotations

from app.services.llm import legacy_prompts as P
from app.services.llm.prompt_manager import BaseEngine, PromptRun, normalise
from app.services.llm.client import LLMInvalidResponse, SchemaViolation
from app.services.llm.schemas import (
    BankAccountResult, ClassificationBatch, ColumnMapping, ColumnMappingResult, DuplicateBatch, Explanation, HolderLink,
    InsightNarrative, PersonalInformationResult, PersonMatchJudgement, QueryPlan, RelationshipResult, StatementMetadata,
    StatementStructure, SubcategoryBatch, TransferBatch, TxnChunkResult,
)

LAYOUT = {"separate_columns": "separate_debit_credit", "negative_is_debit": "single_signed_amount",
          "positive_is_debit": "single_signed_amount", "indicator_column": "single_amount_with_indicator_column",
          "suffix_indicator": "amount_with_dr_cr_suffix"}


def _no_call(prompt_id: str, data, model: str) -> PromptRun:
    return PromptRun(data=data, prompt_id=prompt_id, prompt_version="legacy-none", prompt_source="legacy_text", model=model,
                     model_version=None, duration_ms=0, attempts=0, called_llm=False)


class LegacyPromptEngine(BaseEngine):
    engine = "legacy_text"

    def __init__(self, llm, db=None, workspace_id=None, *, log_calls: bool = True):
        super().__init__(llm, db, workspace_id, log_calls=log_calls)
        self._mapping_cache: dict[str, ColumnMapping] = {}
        self._metadata_cache: dict[str, StatementMetadata] = {}

    def _legacy(self, prompt_id, key, system, user, model_cls, item_count=None) -> PromptRun:
        return self._call(prompt_id=prompt_id, version=P.PROMPT_VERSIONS[key], source="legacy_text", system=system, user=user,
                          model_cls=model_cls, item_count=item_count)

    def run(self, prompt_id: str, data: dict, *, item_count: int | None = None, purpose: str | None = None,
            check=None) -> PromptRun:
        data = normalise(data)
        handler = getattr(self, f"_{prompt_id}")
        run = handler(data, item_count, purpose)
        if check is not None:  # legacy prompts have no retry-with-feedback path: a failed check is an invalid answer
            try:
                check(run.data.model_dump())
            except SchemaViolation as exc:
                raise LLMInvalidResponse(f"{prompt_id}: {exc}") from exc
        return run

    # ---------------------------------------------------------------- extraction
    def _statement_structure(self, d, n, purpose):
        if d["extraction_mode"] == "text":  # legacy had no structure step for text
            return _no_call("statement_structure", StatementStructure(
                is_bank_statement=True, content_type="transaction_text", header_row_number=None, column_headers=[],
                amount_layout="unknown"), self.model)
        run = self._legacy("statement_structure", "structure", P.STRUCTURE_SYSTEM,
                           P.structure_user(d["segment_label"], d.get("first_rows", []), d.get("last_rows", [])), ColumnMapping)
        cm: ColumnMapping = run.data
        self._mapping_cache[d["segment_label"]] = cm
        header = next((r["cells"] for r in d.get("first_rows", []) if r["row"] == cm.header_row_number), [])
        # The old pipeline proceeded whenever a date column was mapped, whatever is_transaction_table said.
        is_txn = bool(cm.is_transaction_table or cm.date_column)
        run.data = StatementStructure(
            is_bank_statement=is_txn, content_type="transaction_table" if is_txn else "other",
            header_row_number=cm.header_row_number, column_headers=[c for c in header if c],
            amount_layout=LAYOUT.get(cm.amount_sign_convention or "", "unknown"), date_format=cm.date_format, currency=cm.currency)
        return run

    def _column_mapping(self, d, n, purpose):
        cm = self._mapping_cache.pop(d["segment_label"], None)
        if cm is not None:  # answered by the combined legacy call above
            fields = ColumnMappingResult.model_fields
            return _no_call("column_mapping", ColumnMappingResult(**{k: v for k, v in cm.model_dump().items() if k in fields}), self.model)
        rows = [{"row": 1, "cells": d["header_cells"]}] + [{"row": i + 2, "cells": r} for i, r in enumerate(d["sample_rows"])]
        run = self._legacy("column_mapping", "structure", P.STRUCTURE_SYSTEM, P.structure_user(d["segment_label"], rows, []), ColumnMapping)
        fields = ColumnMappingResult.model_fields
        run.data = ColumnMappingResult(**{k: v for k, v in run.data.model_dump().items() if k in fields})
        return run

    def _metadata(self, d) -> tuple[StatementMetadata, PromptRun | None]:
        key = d["file_name"] + "\n" + "\n".join(d["document_lines"])
        if key in self._metadata_cache:
            return self._metadata_cache.pop(key), None
        run = self._legacy("personal_information", "metadata", P.METADATA_SYSTEM, P.metadata_user(d["document_lines"], d["file_name"]),
                           StatementMetadata)
        self._metadata_cache[key] = run.data
        return run.data, run

    def _personal_information(self, d, n, purpose):
        meta, run = self._metadata(d)
        out = PersonalInformationResult(holders=meta.holders)
        if run is None:
            return _no_call("personal_information", out, self.model)
        run.prompt_id, run.data = "personal_information", out
        return run

    def _bank_account(self, d, n, purpose):
        meta, run = self._metadata(d)
        out = BankAccountResult(account=meta.account, statement=meta.statement)
        if run is None:
            return _no_call("bank_account", out, self.model)
        run.data = out
        return run

    def _transaction_extraction(self, d, n, purpose):
        return self._legacy("transaction_extraction", "text_extract", P.TEXT_EXTRACT_SYSTEM,
                            P.text_extract_user(d["lines"], d.get("column_headings", [])), TxnChunkResult)

    # ---------------------------------------------------------------- relationships / duplicates
    def _relationship_identification(self, d, n, purpose):
        if purpose != "review_enrichment":  # legacy made no relationship call before finalisation
            return _no_call("relationship_identification", RelationshipResult(
                holder_links=[], account_match={"matched_account_ref": None, "confidence": 0, "reason": "legacy: not used"}), self.model)
        holder = d["statement_holders"][0]
        links, last = [], None
        for c in d["candidate_persons"]:
            run = self._legacy("relationship_identification", "person_match", P.PERSON_MATCH_SYSTEM, P.data_block({
                "name_a": holder.get("full_name"), "name_b": c.get("full_name"),
                "same_date_of_birth": (c.get("dob_relation") or {}).get(holder["holder_ref"]) == "same",
                "both_have_different_pan": (c.get("pan_relation") or {}).get(holder["holder_ref"]) == "different"}), PersonMatchJudgement)
            j: PersonMatchJudgement = run.data
            last = run
            links.append(HolderLink(holder_ref=holder["holder_ref"], ownership_type="unknown",
                                    matched_person_ref=c["person_ref"] if j.verdict == "likely_same" else None,
                                    match_strength="possible" if j.verdict == "likely_same" else "none",
                                    confidence=0.8 if j.verdict != "unclear" else 0.4, reason=j.reason[:200]))
        links = [next((x for x in links if x.matched_person_ref), links[0])] if links else []
        result = RelationshipResult(holder_links=links, account_match={"matched_account_ref": None, "confidence": 0, "reason": "legacy"})
        if last is None:
            return _no_call("relationship_identification", result, self.model)
        last.data = result
        return last

    def _duplicate_identification(self, d, n, purpose):
        return _no_call("duplicate_identification", DuplicateBatch(judgements=[]), self.model)

    # ---------------------------------------------------------------- classification
    def _transaction_categorization(self, d, n, purpose):
        return self._legacy("transaction_categorization", "classify", P.CLASSIFY_SYSTEM,
                            P.classify_user(d["taxonomy"], d["transactions"]), ClassificationBatch, n)

    def _subcategory_identification(self, d, n, purpose):
        return _no_call("subcategory_identification", SubcategoryBatch(results=[]), self.model)

    def _own_account_transfer(self, d, n, purpose):
        return self._legacy("own_account_transfer", "transfer", P.TRANSFER_SYSTEM, P.transfer_user(d["pairs"]), TransferBatch, n)

    # ---------------------------------------------------------------- insights / chat
    def _financial_insights(self, d, n, purpose):
        return self._legacy("financial_insights", "insights", P.INSIGHTS_SYSTEM, P.insights_user(d["facts"]), InsightNarrative)

    def _question_planning(self, d, n, purpose):
        period = d.get("data_period") or {}
        return self._legacy("question_planning", "chat_plan", P.CHAT_PLAN_SYSTEM,
                            P.chat_plan_user(d["question"], d["known_entities"], d["today"], period.get("first"), period.get("last")), QueryPlan)

    def _answer_explanation(self, d, n, purpose):
        return self._legacy("answer_explanation", "chat_explain", P.CHAT_EXPLAIN_SYSTEM,
                            P.chat_explain_user(d["question"], d["plan"], d["result"]), Explanation)

    def _connection_test(self, d, n, purpose):
        return self._call(prompt_id="connection_test", version="legacy-test", source="legacy_text",
                          system="Reply with a short greeting in 'answer' and an empty key_points list.", user=d["message"],
                          model_cls=Explanation)
