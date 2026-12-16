"""Pydantic response contracts for every prompt in backend/prompts/.

Each prompt file's `output_schema` is the JSON Schema of the model registered for it in
RESPONSE_MODELS (kept in sync by scripts/sync_prompt_schemas.py and enforced by a unit test).
The JSON Schema is sent to Ollama as the `format` constraint and checked with jsonschema;
the Pydantic model then validates the same response again as the backend's typed contract."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# ------------------------------------------------------------------ statement structure identification

class StatementStructure(BaseModel):
    is_bank_statement: bool = Field(description="True if this content is (part of) a bank account statement with transactions")
    content_type: Literal["transaction_table", "transaction_text", "account_summary", "other"] = Field(
        description="What this section mainly contains")
    header_row_number: int | None = Field(description="row/line number of the column-heading row; null if there is none")
    column_headers: list[str] = Field(default_factory=list, description="Column headings exactly as written, left to right")
    amount_layout: Literal["separate_debit_credit", "single_signed_amount", "single_amount_with_indicator_column",
                           "amount_with_dr_cr_suffix", "unknown"] = Field(description="How money in/out is represented")
    date_format: str | None = Field(None, description="Date pattern of the transaction dates, e.g. DD/MM/YYYY")
    currency: str | None = Field(None, description="ISO 4217 code only if stated in the content")


# ------------------------------------------------------------------ column mapping

class ColumnMappingResult(BaseModel):
    date_column: str | None = Field(description="Exact header text of the transaction/posting date column")
    value_date_column: str | None = None
    description_columns: list[str] = Field(default_factory=list, description="Exact header text(s) of narration/description/particulars columns")
    debit_column: str | None = Field(None, description="Header of withdrawal/debit column, if separate columns are used")
    credit_column: str | None = Field(None, description="Header of deposit/credit column, if separate columns are used")
    amount_column: str | None = Field(None, description="Header of a single combined amount column, if used")
    direction_column: str | None = Field(None, description="Header of a column holding Dr/Cr indicator, if any")
    amount_sign_convention: Literal["separate_columns", "negative_is_debit", "positive_is_debit", "indicator_column", "suffix_indicator"] | None = None
    balance_column: str | None = None
    reference_column: str | None = Field(None, description="Header of cheque/reference/UTR number column")
    currency_column: str | None = None
    date_format: str | None = Field(None, description="Date pattern like DD/MM/YYYY, DD-MMM-YY, YYYY-MM-DD")
    currency: str | None = Field(None, description="ISO 4217 code if stated, e.g. INR, USD")


class ColumnMapping(BaseModel):
    """Legacy combined structure + mapping answer (kept for the legacy plain-text engine)."""
    is_transaction_table: bool = Field(description="True if the rows contain bank transactions")
    header_row_number: int | None = Field(None, description="'row' number of the header row with column titles")
    date_column: str | None = Field(None, description="Exact header text of the transaction/posting date column")
    value_date_column: str | None = None
    description_columns: list[str] = Field(default_factory=list, description="Exact header text(s) of narration/description/particulars columns")
    debit_column: str | None = Field(None, description="Header of withdrawal/debit column, if separate columns are used")
    credit_column: str | None = Field(None, description="Header of deposit/credit column, if separate columns are used")
    amount_column: str | None = Field(None, description="Header of a single combined amount column, if used")
    direction_column: str | None = Field(None, description="Header of a column holding Dr/Cr indicator, if any")
    amount_sign_convention: Literal["separate_columns", "negative_is_debit", "positive_is_debit", "indicator_column", "suffix_indicator"] | None = None
    balance_column: str | None = None
    reference_column: str | None = Field(None, description="Header of cheque/reference/UTR number column")
    currency_column: str | None = None
    date_format: str | None = Field(None, description="Date pattern like DD/MM/YYYY, DD-MMM-YY, YYYY-MM-DD")
    currency: str | None = Field(None, description="ISO 4217 code if stated, e.g. INR, USD")


class HolderInfo(BaseModel):
    full_name: str | None = None
    pan_number: str | None = None
    date_of_birth: str | None = None
    address: str | None = None
    email: str | None = None
    mobile_number: str | None = None


class AccountInfo(BaseModel):
    bank_name: str | None = None
    account_number: str | None = None
    account_type: str | None = None
    customer_id: str | None = None
    branch_name: str | None = None
    ifsc_code: str | None = None
    currency: str | None = None


class StatementInfo(BaseModel):
    period_start: str | None = None
    period_end: str | None = None
    statement_date: str | None = None
    opening_balance: str | None = None
    closing_balance: str | None = None


class StatementMetadata(BaseModel):
    """Legacy combined metadata answer (kept for the legacy plain-text engine)."""
    holders: list[HolderInfo] = Field(default_factory=list, description="Every account holder named (joint accounts have several)")
    account: AccountInfo = Field(default_factory=AccountInfo)
    statement: StatementInfo = Field(default_factory=StatementInfo)


class PersonalInformationResult(BaseModel):
    holders: list[HolderInfo] = Field(default_factory=list, description="Every account holder named (joint accounts have several); empty if none is named")


class BankAccountResult(BaseModel):
    account: AccountInfo = Field(default_factory=AccountInfo)
    statement: StatementInfo = Field(default_factory=StatementInfo)


# ------------------------------------------------------------------ text-mode transaction extraction

class ExtractedTxn(BaseModel):
    line_number: int = Field(description="Line number where the transaction starts")
    date: str = Field(description="Date exactly as written")
    value_date: str | None = None
    description: str = Field(description="Narration exactly as written (may span following lines)")
    debit: str | None = Field(None, description="Withdrawal amount exactly as written")
    credit: str | None = Field(None, description="Deposit amount exactly as written")
    amount: str | None = Field(None, description="Single amount when debit/credit columns are not separated")
    direction: Literal["debit", "credit"] | None = None
    balance: str | None = None
    reference: str | None = None


class TxnChunkResult(BaseModel):
    transactions: list[ExtractedTxn] = Field(default_factory=list)


# ------------------------------------------------------------------ categorisation

CHANNELS = ("UPI", "NEFT", "RTGS", "IMPS", "ATM", "CARD", "CHEQUE", "CASH", "NACH/ECS", "NETBANKING", "WALLET", "INTERNAL", "OTHER")
Channel = Literal["UPI", "NEFT", "RTGS", "IMPS", "ATM", "CARD", "CHEQUE", "CASH", "NACH/ECS", "NETBANKING", "WALLET", "INTERNAL", "OTHER"]


class TxnClassification(BaseModel):
    transaction_id: str
    category: str
    subcategory: str | None = None
    # Required key (value may be null): small models drop optional keys to save tokens, which left every merchant empty.
    merchant: str | None = Field(description="Shop / company / payee / employer name copied from the narration; null only if none is named")
    payment_channel: Channel | None = None
    counterparty: str | None = Field(None, description="Other party name as written in the narration, else null")
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(description="At most 8 words of evidence; never a copy of the narration")
    needs_review: bool = False
    suggested_category: str | None = Field(None, description="Only if no existing category fits")

    @field_validator("reason")
    @classmethod
    def _short_reason(cls, v: str) -> str:
        return v.strip()[:300]
    suggested_subcategory: str | None = None


class ClassificationBatch(BaseModel):
    results: list[TxnClassification]


# ------------------------------------------------------------------ subcategory identification

class SubcategoryChoice(BaseModel):
    transaction_id: str
    subcategory: str | None = Field(description="One name from the given subcategory list, or null if none fits")
    confidence: float = Field(ge=0, le=1)


class SubcategoryBatch(BaseModel):
    results: list[SubcategoryChoice]


# ------------------------------------------------------------------ person / account relationships

class HolderLink(BaseModel):
    holder_ref: str = Field(description="holder_ref from the input")
    ownership_type: Literal["primary", "joint", "unknown"]
    matched_person_ref: str | None = Field(description="person_ref of the existing person who is this holder, or null")
    match_strength: Literal["strong", "possible", "none"]
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(description="At most 15 words of evidence")


class AccountMatch(BaseModel):
    matched_account_ref: str | None = Field(description="account_ref of the existing account this statement belongs to, or null")
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(description="At most 15 words of evidence")


class RelationshipResult(BaseModel):
    holder_links: list[HolderLink] = Field(default_factory=list)
    account_match: AccountMatch


# ------------------------------------------------------------------ duplicate transactions

class DuplicateJudgement(BaseModel):
    pair_ref: str
    is_same_transaction: bool
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(description="At most 12 words of evidence")


class DuplicateBatch(BaseModel):
    judgements: list[DuplicateJudgement]


# ------------------------------------------------------------------ own-account transfers

class TransferJudgement(BaseModel):
    pair_id: str
    is_own_account_transfer: bool
    confidence: float = Field(ge=0, le=1)
    reason: str


class TransferBatch(BaseModel):
    judgements: list[TransferJudgement]


# ------------------------------------------------------------------ entity resolution

class PersonMatchJudgement(BaseModel):
    verdict: Literal["likely_same", "unclear", "likely_different"]
    reason: str


# ------------------------------------------------------------------ chat / insights

GroupBy = Literal["category", "subcategory", "merchant", "month", "account", "bank", "person", "payment_channel"]


class QueryFilters(BaseModel):
    person_name: str | None = None
    bank_name: str | None = None
    account_hint: str | None = Field(None, description="Last digits of an account number if mentioned")
    category: str | None = None
    subcategory: str | None = None
    merchant: str | None = None
    direction: Literal["debit", "credit"] | None = None
    min_amount: float | None = None
    max_amount: float | None = None
    date_from: str | None = Field(None, description="YYYY-MM-DD")
    date_to: str | None = Field(None, description="YYYY-MM-DD")
    text_search: str | None = None


class QueryPlan(BaseModel):
    intent: Literal["total", "count", "list_transactions", "breakdown", "compare", "top_merchants", "monthly_summary",
                    "unusual_spending", "unsupported"]
    group_by: GroupBy | None = None
    compare_by: Literal["account", "bank", "person", "category", "month"] | None = None
    filters: QueryFilters = Field(default_factory=QueryFilters)
    sort: Literal["amount_desc", "amount_asc", "date_desc", "date_asc"] | None = None
    limit: int | None = Field(None, ge=1, le=200)


class Explanation(BaseModel):
    answer: str
    key_points: list[str] = Field(default_factory=list)


class InsightItem(BaseModel):
    title: str
    detail: str
    severity: Literal["info", "positive", "warning"]


class InsightNarrative(BaseModel):
    headline: str
    insights: list[InsightItem]


# ------------------------------------------------------------------ prompt_id -> response contract

RESPONSE_MODELS: dict[str, type[BaseModel]] = {
    "statement_structure": StatementStructure,
    "column_mapping": ColumnMappingResult,
    "personal_information": PersonalInformationResult,
    "bank_account": BankAccountResult,
    "transaction_extraction": TxnChunkResult,
    "relationship_identification": RelationshipResult,
    "duplicate_identification": DuplicateBatch,
    "transaction_categorization": ClassificationBatch,
    "subcategory_identification": SubcategoryBatch,
    "own_account_transfer": TransferBatch,
    "financial_insights": InsightNarrative,
    "question_planning": QueryPlan,
    "answer_explanation": Explanation,
    "connection_test": Explanation,
}


def _strip_titles(node):
    if isinstance(node, dict):
        return {k: _strip_titles(v) for k, v in node.items() if k != "title" or not isinstance(v, str)}
    if isinstance(node, list):
        return [_strip_titles(v) for v in node]
    return node


def contract_schema(prompt_id: str) -> dict:
    """JSON Schema of the response contract, without Pydantic's generated titles."""
    return _strip_titles(RESPONSE_MODELS[prompt_id].model_json_schema())
