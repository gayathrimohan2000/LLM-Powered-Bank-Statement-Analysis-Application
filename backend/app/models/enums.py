ROLES = ("owner", "admin", "analyst", "reviewer", "viewer")
VERIFICATION = ("verified", "auto_verified", "pending_review", "rejected")
OWNERSHIP = ("primary", "joint", "unknown")
FILE_STATUS = (
    "uploaded", "queued", "extracting", "understanding", "validating", "needs_review",
    "finalizing", "classifying", "completed", "partial", "failed", "duplicate", "cancelled",
)
STATEMENT_STATUS = ("finalized", "classifying", "completed", "duplicate")
TXN_TYPE = ("debit", "credit")
CATEGORY_TYPES = ("income", "expense", "liability", "business", "investment", "transfer", "cash", "refund", "neutral")
DIRECTIONS = ("debit", "credit", "both")
CLASSIFICATION_STATUS = ("ai_classified", "cache_reused", "manual", "ai_needs_review", "fallback")
TRANSFER_STATUS = ("confirmed", "pending_review", "rejected")
JOB_TYPES = ("extraction", "classification", "transfer_detection")
JOB_STATUS = ("queued", "running", "completed", "partial", "failed", "cancelled")
STAGING_STATUS = ("extracted", "needs_review", "finalized", "rejected", "failed")
REVIEW_TYPES = (
    "account_verification", "unidentified_account_holder", "unverified_account_ownership",
    "possible_duplicate_person", "missing_information", "extraction_error", "potential_duplicate",
    "low_confidence_classification", "category_suggestion", "uncertain_transfer",
)
REVIEW_STATUS = ("pending", "approved", "rejected", "corrected", "dismissed")
SUGGESTION_STATUS = ("pending", "approved", "rejected")
MATCH_TYPES = ("original", "overlap_exact", "overlap_strong", "overlap_weak")
RECONCILIATION = ("balanced", "mismatch", "unknown")

# Which category types contribute to identified income / expense, per direction.
INCOME_TYPES = ("income", "business")
EXPENSE_TYPES = ("expense", "liability", "business")


def ck_in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"
