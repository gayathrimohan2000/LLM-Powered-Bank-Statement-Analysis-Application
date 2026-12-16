"""Manual review resolution. Every action is audited; manual decisions are marked so later AI
runs never overwrite them (manually_verified classifications, verified holders/persons)."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.crypto import encrypt, fingerprint, normalize_pan
from app.models import (
    AccountHolder, BankAccount, BankStatement, Category, CategorySuggestion, ExtractionStaging, ManualReviewItem,
    PersonalInformation, Subcategory, Transaction, TransactionSource, TransferMatch,
)
from app.services import audit, classification
from app.services.ingestion import NeedsReview, finalize_segment, link_holder, normalize_name
from app.services.review_queue import create_review


class ReviewError(ValueError):
    pass


def _uuid(v, name):
    try:
        return uuid.UUID(str(v))
    except (TypeError, ValueError):
        raise ReviewError(f"'{name}' must be a valid id")


def _finish(item: ManualReviewItem, status: str, user_id, resolution: dict):
    item.status, item.resolved_by, item.resolved_at = status, user_id, datetime.now(timezone.utc)
    item.resolution = resolution


def resolve(db: Session, ctx, item: ManualReviewItem, action: str, payload: dict) -> dict:
    ws, uid = ctx.workspace_id, ctx.user.user_id
    if item.status != "pending":
        raise ReviewError("This review item is already resolved")
    result: dict = {"action": action}
    if action == "dismiss":
        _finish(item, "dismissed", uid, {"action": action, "note": payload.get("note")})
        audit.log_ctx(db, ctx, "review.dismiss", entity_type="review", entity_id=item.review_id)
        return result
    handler = HANDLERS.get(item.review_type)
    if not handler:
        raise ReviewError(f"No handler for {item.review_type}")
    status, extra = handler(db, ctx, item, action, payload or {})
    result.update(extra or {})
    _finish(item, status, uid, {"action": action, **{k: str(v) for k, v in (payload or {}).items()}})
    audit.log_ctx(db, ctx, f"review.{item.review_type}.{action}", entity_type="review", entity_id=item.review_id,
                  before={"source": item.source_data, "ai": item.ai_result}, after=result)
    return result


# ------------------------------------------------------------------ handlers

def _account_verification(db, ctx, item, action, p):
    st = db.get(ExtractionStaging, item.staging_id) if item.staging_id else None
    if not st or st.workspace_id != ctx.workspace_id:
        raise ReviewError("Staged statement no longer exists")
    if action == "reject":
        st.status = "rejected"
        return "rejected", {}
    if action == "link_existing":
        resolution = {"action": "link_existing", "account_id": str(_uuid(p.get("account_id"), "account_id"))}
    elif action == "create_new":
        resolution = {"action": "create_new", "bank_name": p.get("bank_name"), "account_number": p.get("account_number")}
    else:
        raise ReviewError("Use link_existing, create_new or reject")
    try:
        outcome = finalize_segment(db, st, resolution)
    except NeedsReview as nr:
        raise ReviewError(nr.title)
    return "corrected", {"statement_id": str(outcome.statement.statement_id), "new_transactions": outcome.new_transactions,
                         "enqueue_classification_for_file": str(st.file_id)}


def _extraction_error(db, ctx, item, action, p):
    if action == "retry":
        return "approved", {"retry_file": str(item.file_id)}
    if action == "accept" and item.staging_id:
        st = db.get(ExtractionStaging, item.staging_id)
        if not st or not st.transactions:
            raise ReviewError("Nothing valid to accept in this segment")
        try:
            outcome = finalize_segment(db, st)
        except NeedsReview as nr:
            st.status = "needs_review"
            create_review(db, ctx.workspace_id, nr.review_type, nr.title, entity_type="staging", entity_id=st.staging_id,
                          file_id=st.file_id, staging_id=st.staging_id, source_data=nr.source_data, priority=10)
            return "approved", {"follow_up": nr.review_type}
        return "approved", {"statement_id": str(outcome.statement.statement_id),
                            "enqueue_classification_for_file": str(st.file_id)}
    if action == "acknowledge":
        return "approved", {}
    raise ReviewError("Use retry, accept, acknowledge or dismiss")


def _unidentified_holder(db, ctx, item, action, p):
    acc = db.scalar(select(BankAccount).where(BankAccount.workspace_id == ctx.workspace_id,
                                              BankAccount.account_id == item.entity_id))
    if not acc:
        raise ReviewError("Account not found")
    if action == "assign_person":
        person = db.scalar(select(PersonalInformation).where(PersonalInformation.workspace_id == ctx.workspace_id,
                                                             PersonalInformation.person_id == _uuid(p.get("person_id"), "person_id")))
        if not person:
            raise ReviewError("Person not found")
    elif action == "create_person":
        if not p.get("full_name"):
            raise ReviewError("full_name is required")
        pan = normalize_pan(p.get("pan_number"))
        person = PersonalInformation(workspace_id=ctx.workspace_id, case_id=ctx.case_id, full_name=p["full_name"][:255],
                                     normalized_name=normalize_name(p["full_name"]), pan_number=encrypt(pan),
                                     pan_fingerprint=fingerprint("pan", ctx.workspace_id, pan) if pan else None,
                                     verification_status="verified")
        db.add(person)
        db.flush()
    else:
        raise ReviewError("Use assign_person, create_person or dismiss")
    link_holder(db, ctx.workspace_id, person, acc, p.get("ownership_type") or "primary", "verified")
    return "corrected", {"person_id": str(person.person_id)}


def _ownership(db, ctx, item, action, p):
    h = db.scalar(select(AccountHolder).where(AccountHolder.workspace_id == ctx.workspace_id, AccountHolder.holder_id == item.entity_id))
    if not h:
        raise ReviewError("Holder link not found")
    if action == "approve":
        h.verification_status = "verified"
        if p.get("ownership_type") in ("primary", "joint"):
            h.ownership_type = p["ownership_type"]
        return "approved", {}
    if action == "reject":
        h.verification_status = "rejected"
        return "rejected", {}
    raise ReviewError("Use approve or reject")


def merge_persons(db: Session, ws, keep: PersonalInformation, remove: PersonalInformation) -> None:
    if keep.pan_fingerprint and remove.pan_fingerprint and keep.pan_fingerprint != remove.pan_fingerprint:
        raise ReviewError("These people have different PAN numbers and cannot be merged")
    for h in list(db.scalars(select(AccountHolder).where(AccountHolder.person_id == remove.person_id))):
        if db.scalar(select(AccountHolder).where(AccountHolder.person_id == keep.person_id, AccountHolder.account_id == h.account_id)):
            db.delete(h)
        else:
            h.person_id = keep.person_id
    db.flush()
    for f in ("full_name", "normalized_name", "date_of_birth", "address", "email", "mobile_number"):
        if getattr(keep, f) in (None, "") and getattr(remove, f):
            setattr(keep, f, getattr(remove, f))
    if not keep.pan_fingerprint and remove.pan_fingerprint:
        keep.pan_number, keep.pan_fingerprint = remove.pan_number, remove.pan_fingerprint
        remove.pan_fingerprint = None
        db.flush()
    keep.verification_status = "verified"
    db.delete(remove)
    db.flush()


def _dup_person(db, ctx, item, action, p):
    sd = item.source_data or {}
    if action == "keep_separate":
        return "rejected", {}
    if action == "merge":
        target = str(_uuid(p.get("person_id"), "person_id"))
        if target not in {c["person_id"] for c in sd.get("candidates", [])}:
            raise ReviewError("person_id must be one of the listed candidates")
        a = db.get(PersonalInformation, uuid.UUID(target))
        b = db.get(PersonalInformation, _uuid(sd.get("new_person_id"), "new_person_id"))
        if not a or not b or a.workspace_id != ctx.workspace_id or b.workspace_id != ctx.workspace_id:
            raise ReviewError("One of the people no longer exists")
        keep, remove = (b, a) if p.get("keep") == "new" else (a, b)
        merge_persons(db, ctx.workspace_id, keep, remove)
        return "approved", {"kept_person_id": str(keep.person_id)}
    raise ReviewError("Use merge or keep_separate")


def _potential_dup(db, ctx, item, action, p):
    if action == "approve":
        return "approved", {}
    if action != "reject":
        raise ReviewError("Use approve (they are duplicates) or reject (they are different transactions)")
    statement = db.get(BankStatement, item.entity_id)
    if not statement or statement.workspace_id != ctx.workspace_id:
        raise ReviewError("Statement not found")
    wanted = {str(x) for x in (p.get("transaction_ids") or [m["transaction_id"] for m in (item.source_data or {}).get("matches", [])])}
    created = 0
    from app.core.crypto import global_hash
    for src in list(db.scalars(select(TransactionSource).where(TransactionSource.statement_id == statement.statement_id,
                                                               TransactionSource.match_type == "overlap_weak"))):
        if str(src.transaction_id) not in wanted:
            continue
        n = src.original_record.get("normalized", {})
        ttype = "debit" if n.get("debit") is not None else "credit"
        amount = Decimal(n["debit"] if ttype == "debit" else n["credit"])
        txn = Transaction(workspace_id=ctx.workspace_id, case_id=statement.case_id, account_id=statement.account_id, statement_id=statement.statement_id,
                          transaction_date=date.fromisoformat(n["transaction_date"]),
                          value_date=date.fromisoformat(n["value_date"]) if n.get("value_date") else None,
                          description=n["description"], debit_amount=amount if ttype == "debit" else None,
                          credit_amount=amount if ttype == "credit" else None,
                          balance=Decimal(n["balance"]) if n.get("balance") else None, currency=n.get("currency"),
                          reference_number=n.get("reference"), transaction_type=ttype,
                          transaction_fingerprint=global_hash("txn-split", str(src.source_id)))
        db.add(txn)
        db.flush()
        src.transaction_id, src.match_type = txn.transaction_id, "original"
        created += 1
    statement.new_transactions += created
    statement.duplicate_transactions -= created
    return "rejected", {"split_transactions": created, "enqueue_classification_for_statement": str(statement.statement_id)}


def _low_conf(db, ctx, item, action, p):
    txn = db.scalar(select(Transaction).where(Transaction.workspace_id == ctx.workspace_id, Transaction.transaction_id == item.entity_id))
    if not txn:
        raise ReviewError("Transaction not found")
    if action == "approve":
        c = classification.approve_current(db, ctx.workspace_id, txn, ctx.user.user_id)
        if not c:
            raise ReviewError("Transaction has no classification")
        return "approved", {}
    if action == "correct":
        try:
            classification.manual_classify(db, ctx.workspace_id, txn, _uuid(p.get("category_id"), "category_id"),
                                           _uuid(p["subcategory_id"], "subcategory_id") if p.get("subcategory_id") else None,
                                           p.get("merchant"), ctx.user.user_id, p.get("note"))
        except ValueError as exc:
            raise ReviewError(str(exc))
        return "corrected", {}
    raise ReviewError("Use approve or correct")


def approve_suggestion(db: Session, ws, s: CategorySuggestion, user_id, p: dict) -> Category:
    parent_id = p.get("parent_category_id")
    if parent_id:  # approve as a subcategory of an existing category
        cat = db.scalar(select(Category).where(Category.workspace_id == ws, Category.category_id == _uuid(parent_id, "parent_category_id")))
        if not cat:
            raise ReviewError("Parent category not found")
        sub_name = (p.get("name") or s.suggested_category)[:100]
        if not db.scalar(select(Subcategory).where(Subcategory.category_id == cat.category_id, Subcategory.subcategory_name.ilike(sub_name))):
            db.add(Subcategory(category_id=cat.category_id, subcategory_name=sub_name))
    else:
        name = (p.get("name") or s.suggested_category)[:100]
        cat = db.scalar(select(Category).where(Category.workspace_id == ws, Category.category_name.ilike(name)))
        if not cat:
            ctype = p.get("category_type") or "expense"
            direction = p.get("allowed_direction") or "both"
            from app.models.enums import CATEGORY_TYPES, DIRECTIONS
            if ctype not in CATEGORY_TYPES or direction not in DIRECTIONS:
                raise ReviewError("Invalid category_type or allowed_direction")
            cat = Category(workspace_id=ws, category_name=name, category_type=ctype, allowed_direction=direction,
                           description=p.get("description") or s.reason, is_active=True)
            db.add(cat)
            db.flush()
        if s.suggested_subcategory:
            db.add(Subcategory(category_id=cat.category_id, subcategory_name=s.suggested_subcategory[:100]))
    s.status, s.created_category_id, s.reviewed_by, s.reviewed_at = "approved", cat.category_id, user_id, datetime.now(timezone.utc)
    db.flush()
    return cat


def _suggestion(db, ctx, item, action, p):
    s = db.scalar(select(CategorySuggestion).where(CategorySuggestion.workspace_id == ctx.workspace_id,
                                                   CategorySuggestion.suggestion_id == item.entity_id))
    if not s:
        raise ReviewError("Suggestion not found")
    if action == "reject":
        s.status, s.reviewed_by, s.reviewed_at = "rejected", ctx.user.user_id, datetime.now(timezone.utc)
        return "rejected", {}
    if action == "approve":
        cat = approve_suggestion(db, ctx.workspace_id, s, ctx.user.user_id, p)
        return "approved", {"category_id": str(cat.category_id), "reclassify_needs_review": True}
    raise ReviewError("Use approve or reject")


def _transfer(db, ctx, item, action, p):
    m = db.scalar(select(TransferMatch).where(TransferMatch.workspace_id == ctx.workspace_id, TransferMatch.transfer_id == item.entity_id))
    if not m:
        raise ReviewError("Transfer match not found")
    if action == "approve":
        m.verification_status = "confirmed"
        return "approved", {}
    if action == "reject":
        m.verification_status = "rejected"
        return "rejected", {}
    raise ReviewError("Use approve or reject")


def _missing_info(db, ctx, item, action, p):
    if action == "acknowledge":
        return "approved", {}
    raise ReviewError("Use acknowledge or dismiss")


HANDLERS = {
    "account_verification": _account_verification,
    "extraction_error": _extraction_error,
    "unidentified_account_holder": _unidentified_holder,
    "unverified_account_ownership": _ownership,
    "possible_duplicate_person": _dup_person,
    "potential_duplicate": _potential_dup,
    "low_confidence_classification": _low_conf,
    "category_suggestion": _suggestion,
    "uncertain_transfer": _transfer,
    "missing_information": _missing_info,
}

ACTIONS = {
    "account_verification": ["link_existing", "create_new", "reject"],
    "extraction_error": ["retry", "accept", "acknowledge"],
    "unidentified_account_holder": ["assign_person", "create_person"],
    "unverified_account_ownership": ["approve", "reject"],
    "possible_duplicate_person": ["merge", "keep_separate"],
    "potential_duplicate": ["approve", "reject"],
    "low_confidence_classification": ["approve", "correct"],
    "category_suggestion": ["approve", "reject"],
    "uncertain_transfer": ["approve", "reject"],
    "missing_information": ["acknowledge"],
}
