"""LLM transaction categorisation with server-side validation, history, cache and review routing.

Original transaction amounts are never written here; only transaction_classifications rows
(plus derived channel/counterparty when those were empty) are created.
"""
import logging
import re
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

from rapidfuzz import fuzz
from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session

from app.core.case_scope import current_case
from app.core.crypto import global_hash, redact_for_llm
from app.models import (
    AIModelSetting, Category, CategorySuggestion, ClassificationCache, ManualReviewItem, Subcategory, Transaction,
    TransactionClassification,
)
from app.services.llm.client import LLMError
from app.services.llm.schemas import TxnClassification
from app.services.review_queue import create_review

log = logging.getLogger(__name__)

# Transactions categorised before their subcategory pass and save (see classify_transactions). Must stay <= 50, the
# subcategory_identification input limit, because one category of a round goes to that prompt in a single call.
ROUND_SIZE = 50

NO_CACHE_TYPES = {"transfer"}  # person-to-person counterparties are personal data: never cached


@dataclass
class Taxonomy:
    categories: dict[str, Category]  # lower name -> category
    subs: dict[uuid.UUID, dict[str, Subcategory]]  # category_id -> lower name -> sub
    uncategorized: Category

    def for_prompt(self) -> list[dict]:
        # One flat list; each entry states its allowed_direction. (A per-direction split was measured worse with
        # small models: no subcategories and degenerate same-category batches.)
        return [{"category": c.category_name, "allowed_direction": c.allowed_direction, "description": c.description,
                 "subcategories": [s.subcategory_name for s in self.subs.get(c.category_id, {}).values()]}
                for c in self.categories.values()]


def load_taxonomy(db: Session, ws) -> Taxonomy:
    cats = list(db.scalars(select(Category).where(Category.workspace_id == ws, Category.is_active.is_(True))))
    subs: dict = {}
    for s in db.scalars(select(Subcategory).where(Subcategory.category_id.in_([c.category_id for c in cats]))):
        subs.setdefault(s.category_id, {})[s.subcategory_name.lower()] = s
    by_name = {c.category_name.lower(): c for c in cats}
    unc = by_name.get("uncategorized")
    if unc is None:
        raise RuntimeError("Workspace taxonomy is missing the 'Uncategorized' category")
    return Taxonomy(by_name, subs, unc)


def ai_settings(db: Session, ws) -> AIModelSetting:
    return db.scalar(select(AIModelSetting).where(AIModelSetting.workspace_id == ws))


def cache_key(ws, txn: Transaction) -> str:
    norm = re.sub(r"\d+", " ", txn.description.lower())
    norm = re.sub(r"[^a-z]+", " ", norm)
    norm = " ".join(t for t in norm.split() if len(t) > 1)
    return global_hash("cls", str(ws), txn.transaction_type, norm)


def _direction_error(r: TxnClassification | None, txn: Transaction, tax: "Taxonomy") -> str | None:
    if r is None:
        return None
    cat = tax.categories.get((r.category or "").strip().lower())
    if cat is not None and cat.allowed_direction not in ("both", txn.transaction_type):
        money = "money going OUT of the account" if txn.transaction_type == "debit" else "money coming IN to the account"
        return (f"'{cat.category_name}' is only allowed for {cat.allowed_direction}s, but this transaction is a {txn.transaction_type} "
                f"({money}). Choose a category whose allowed_direction is '{txn.transaction_type}' or 'both'.")
    return None


def _correct_directions(pm, tax: "Taxonomy", batch: list[Transaction], payload: list[dict], by_id: dict) -> dict:
    """One correction round for answers that are impossible for the transaction's direction (e.g. Salary for a
    debit). The model is told exactly what was wrong; its new answer still goes through full validation."""
    retry = []
    for i, txn in enumerate(batch):
        err = _direction_error(by_id.get(f"t{i}"), txn, tax)
        if err:
            retry.append({**payload[i], "previous_answer_error": err})
    if not retry:
        return {}
    try:
        res = pm.run("transaction_categorization", {"taxonomy": tax.for_prompt(), "transactions": retry}, item_count=len(retry))
    except LLMError as exc:
        log.warning("direction correction round failed: %s", exc)
        return {}
    wanted = {t["transaction_id"] for t in retry}
    return {r.transaction_id: r for r in res.data.results if r.transaction_id in wanted}


def _refine_subcategories(pm, tax: "Taxonomy", batch: list[Transaction], payload: list[dict], by_id: dict) -> tuple[dict, str | None]:
    """Second pass (subcategory_identification) for answers whose category is valid but whose subcategory is missing or
    does not belong to it. Only that category's subcategories are offered; the answer must be one of them."""
    groups: dict[uuid.UUID, list[int]] = {}
    for i, txn in enumerate(batch):
        r = by_id.get(f"t{i}")
        cat = tax.categories.get((r.category or "").strip().lower()) if r else None
        subs = tax.subs.get(cat.category_id, {}) if cat else {}
        if (cat is None or cat is tax.uncategorized or not subs or _direction_error(r, txn, tax)
                or (r.subcategory and r.subcategory.strip().lower() in subs)):
            continue
        groups.setdefault(cat.category_id, []).append(i)
    if not groups:
        return {}, None
    refined, tag = {}, None
    for cat_id, idxs in groups.items():
        cat = next(c for c in tax.categories.values() if c.category_id == cat_id)
        subs = tax.subs[cat_id]
        data = {"category": cat.category_name, "category_description": cat.description,
                "subcategories": [x.subcategory_name for x in subs.values()],
                "transactions": [{"transaction_id": payload[i]["transaction_id"], "narration": payload[i]["narration"],
                                  "direction": payload[i]["direction"]} for i in idxs]}
        try:
            run = pm.run("subcategory_identification", data, item_count=len(idxs))
        except LLMError as exc:
            if exc.code == "llm_unavailable":
                raise
            log.warning("subcategory pass failed: %s", exc.code)
            continue
        if not run.called_llm:
            return {}, None
        tag = run.tag
        wanted = {payload[i]["transaction_id"] for i in idxs}
        for choice in run.data.results:
            if choice.transaction_id in wanted and choice.subcategory and choice.subcategory.strip().lower() in subs:
                refined[choice.transaction_id] = subs[choice.subcategory.strip().lower()].subcategory_name
    return refined, tag


# Words that carry no identity on their own: a narration made only of these (plus numbers) is never grouped.
_GENERIC = {"upi", "dr", "cr", "neft", "imps", "rtgs", "nach", "ach", "ecs", "pos", "atm", "wdl", "by", "to", "from", "trf", "transfer",
            "txn", "ref", "no", "payment", "pay", "paid", "the", "and", "for", "of", "in", "on", "at", "inb", "mb", "ib", "net", "banking",
            "debit", "credit", "card", "chq", "cheque", "cash", "deposit", "withdrawal", "fund", "funds", "online", "p2a", "p2m", "bil", "onl"}


def group_key(ws, txn: Transaction) -> str | None:
    """Same normalisation as the cache key; None when the narration has no distinctive word (e.g. 'NEFT CR 123456')."""
    norm = re.sub(r"[^a-z]+", " ", re.sub(r"\d+", " ", txn.description.lower()))
    if not any(len(t) >= 3 and t not in _GENERIC for t in norm.split()):
        return None
    return cache_key(ws, txn)


def _apply(db: Session, ws, txn: Transaction, r: TxnClassification, tax: "Taxonomy", threshold: Decimal, res, use_cache: bool,
           stats: dict, same_as: Transaction | None, prompt_version: str) -> None:
    v = validate_result(r, txn, tax, threshold)
    if same_as is not None:
        v.reason = f"{v.reason} (same narration pattern as another transaction in this batch)"[:1000]
    c = _store(db, ws, txn, v, res.model, res.model_version, prompt_version=prompt_version)
    stats["ai"] += 1
    if v.suggestion:
        _record_suggestion(db, ws, v.suggestion[0], v.suggestion[1], txn, v.reason)
    if v.needs_review:
        stats["review"] += 1
        create_review(db, ws, "low_confidence_classification",
                      f"Check category for: {txn.description[:120]}", entity_type="transaction", entity_id=txn.transaction_id,
                      source_data={"transaction_id": str(txn.transaction_id), "description": txn.description,
                                   "direction": txn.transaction_type, "date": txn.transaction_date.isoformat(),
                                   "amount": str(txn.debit_amount or txn.credit_amount)},
                      ai_result={"category": v.category.category_name, "subcategory": v.subcategory.subcategory_name if v.subcategory else None,
                                 "merchant": v.merchant, "confidence": float(v.confidence), "reason": v.reason,
                                 "classification_id": str(c.classification_id)}, priority=70)
    else:
        _close_stale_review(db, ws, txn)
    if not v.needs_review and use_cache and v.category.category_type not in NO_CACHE_TYPES:
        _upsert_cache(db, ws, txn, v.category.category_id, v.subcategory.subcategory_id if v.subcategory else None,
                      v.merchant, v.channel, v.confidence, "ai_validated")


def _close_stale_review(db: Session, ws, txn: Transaction) -> None:
    """A newer AI answer passed validation: an older pending 'check category' item for this transaction is obsolete."""
    db.execute(update(ManualReviewItem).where(
        ManualReviewItem.workspace_id == txn.workspace_id, ManualReviewItem.entity_id == txn.transaction_id,
        ManualReviewItem.review_type == "low_confidence_classification", ManualReviewItem.status == "pending",
    ).values(status="dismissed", resolution={"action": "superseded_by_reclassification"}))


def _grounded(value: str | None, description: str) -> str | None:
    if not value:
        return None
    v = value.strip()
    if not v:
        return None
    d = description.lower()
    if v.lower() in d:
        return v[:255]
    toks = [t for t in re.findall(r"[a-z0-9]+", v.lower()) if len(t) > 2]
    if toks and all(t in d for t in toks):
        return v[:255]
    if toks and fuzz.partial_ratio(v.lower(), d) >= 90:
        return v[:255]
    return None


@dataclass
class Validated:
    category: Category
    subcategory: Subcategory | None
    merchant: str | None
    channel: str | None
    counterparty: str | None
    confidence: Decimal
    reason: str
    needs_review: bool
    status: str
    suggestion: tuple[str, str | None] | None


def validate_result(r: TxnClassification, txn: Transaction, tax: Taxonomy, threshold: Decimal) -> Validated:
    problems: list[str] = []
    cat = tax.categories.get((r.category or "").strip().lower())
    suggestion = None
    if cat is None:
        problems.append(f"unknown category '{r.category}'")
        suggestion = (r.category.strip()[:100], (r.subcategory or "").strip()[:100] or None) if r.category and r.category.strip() else None
        cat = tax.uncategorized
    if r.suggested_category and r.suggested_category.strip().lower() not in tax.categories:
        suggestion = (r.suggested_category.strip()[:100], (r.suggested_subcategory or "").strip()[:100] or None)
    if cat.allowed_direction != "both" and cat.allowed_direction != txn.transaction_type:
        problems.append(f"'{cat.category_name}' is not valid for a {txn.transaction_type}")
        cat = tax.uncategorized
    sub = None
    if r.subcategory and cat is not tax.uncategorized:
        sub = tax.subs.get(cat.category_id, {}).get(r.subcategory.strip().lower())
        if sub is None:
            problems.append(f"subcategory '{r.subcategory}' does not belong to '{cat.category_name}'")
    conf = Decimal(str(round(min(max(r.confidence, 0.0), 1.0), 4)))
    merchant = _grounded(r.merchant, txn.description)
    notes: list[str] = []
    if r.merchant and not merchant:
        # A name the narration does not contain is discarded; the category itself is still judged on its own merits.
        notes.append("merchant name not found in narration, dropped")
    counterparty = _grounded(r.counterparty, txn.description)
    if problems:
        conf = min(conf, Decimal("0.4"))
    needs_review = bool(r.needs_review or problems or conf < threshold or cat is tax.uncategorized)
    reason = (r.reason or "").strip()[:1000] or "No reason given"
    if problems:
        reason = f"{reason} [validation: {'; '.join(problems)}]"
    if notes:
        reason = f"{reason} [{'; '.join(notes)}]"
    return Validated(cat, sub, merchant, r.payment_channel, counterparty, conf, reason, needs_review,
                     "ai_needs_review" if needs_review else "ai_classified", suggestion)


def _store(db: Session, ws, txn: Transaction, v: Validated, model: str, model_version: str | None, status: str | None = None,
           prompt_version: str = "cache") -> TransactionClassification:
    db.execute(update(TransactionClassification).where(TransactionClassification.transaction_id == txn.transaction_id,
                                                       TransactionClassification.is_current.is_(True)).values(is_current=False))
    c = TransactionClassification(workspace_id=ws, case_id=txn.case_id, transaction_id=txn.transaction_id, category_id=v.category.category_id,
                                  subcategory_id=v.subcategory.subcategory_id if v.subcategory else None,
                                  merchant_name=v.merchant, confidence_score=v.confidence, classification_reason=v.reason,
                                  model_name=model, model_version=model_version, prompt_version=prompt_version[:120],
                                  classification_status=status or v.status, needs_review=v.needs_review,
                                  manually_verified=False, is_current=True)
    db.add(c)
    if v.channel and not txn.payment_channel:
        txn.payment_channel = v.channel
    if v.counterparty and not txn.counterparty_name:
        txn.counterparty_name = v.counterparty
    db.flush()
    return c


def _record_suggestion(db: Session, ws, name: str, sub: str | None, txn: Transaction, reason: str) -> None:
    existing = db.scalar(select(CategorySuggestion).where(
        CategorySuggestion.workspace_id == ws, CategorySuggestion.case_id == txn.case_id, CategorySuggestion.status == "pending",
        CategorySuggestion.suggested_category.ilike(name)))
    if existing:
        existing.occurrences += 1
        return
    s = CategorySuggestion(workspace_id=ws, case_id=txn.case_id, suggested_category=name, suggested_subcategory=sub, reason=reason[:1000],
                           example_transaction_id=txn.transaction_id, status="pending")
    db.add(s)
    db.flush()
    create_review(db, ws, "category_suggestion", f"New category suggested: {name}" + (f" / {sub}" if sub else ""),
                  entity_type="category_suggestion", entity_id=s.suggestion_id,
                  source_data={"example_description": txn.description, "transaction_id": str(txn.transaction_id)},
                  ai_result={"suggested_category": name, "suggested_subcategory": sub, "reason": reason}, priority=60)


def _txn_payload(i: int, txn: Transaction) -> dict:
    amount = txn.debit_amount if txn.transaction_type == "debit" else txn.credit_amount
    return {"transaction_id": f"t{i}", "narration": redact_for_llm(txn.description)[:2000], "direction": txn.transaction_type,
            "amount": str(amount), "currency": txn.currency}


def pending_transactions(db: Session, ws, statement_id=None, transaction_ids=None, include_ai: bool = False) -> list[Transaction]:
    q = select(Transaction).where(Transaction.workspace_id == ws, Transaction.case_id == current_case(db))
    if statement_id:
        q = q.where(Transaction.statement_id == statement_id)
    if transaction_ids:
        q = q.where(Transaction.transaction_id.in_(transaction_ids))
    manual = exists().where(TransactionClassification.transaction_id == Transaction.transaction_id,
                            TransactionClassification.is_current.is_(True), TransactionClassification.manually_verified.is_(True))
    q = q.where(~manual)  # never overwrite manually verified records
    if not include_ai:
        q = q.where(~exists().where(TransactionClassification.transaction_id == Transaction.transaction_id,
                                    TransactionClassification.is_current.is_(True)))
    return list(db.scalars(q.order_by(Transaction.transaction_date, Transaction.source_order)))


def classify_transactions(db: Session, pm, ws, txns: list[Transaction], *, progress: Callable[[int, int, int], None] = lambda *a: None,
                          cancelled: Callable[[], bool] = lambda: False) -> dict:
    """Returns counts. Commits after each batch so progress survives failures."""
    tax = load_taxonomy(db, ws)
    settings = ai_settings(db, ws)
    threshold = Decimal(settings.review_threshold) if settings else Decimal("0.7")
    batch_size = settings.batch_size if settings else 10
    use_cache = settings.enable_cache if settings else True
    stats = {"total": len(txns), "cache": 0, "ai": 0, "review": 0, "failed": 0}
    remaining: list[Transaction] = []

    for txn in txns:
        if use_cache:
            entry = db.scalar(select(ClassificationCache).where(ClassificationCache.case_id == txn.case_id,
                                                                ClassificationCache.cache_key == cache_key(ws, txn)))
            cat = db.get(Category, entry.category_id) if entry else None
            if entry and cat and cat.is_active and (cat.allowed_direction in ("both", txn.transaction_type)):
                sub = db.get(Subcategory, entry.subcategory_id) if entry.subcategory_id else None
                v = Validated(cat, sub, _grounded(entry.merchant_name, txn.description), entry.payment_channel, None,
                              Decimal(entry.confidence_score), f"Reused validated classification of an identical narration pattern ({entry.source}).",
                              False, "cache_reused", None)
                _store(db, ws, txn, v, pm.model, None, status="cache_reused", prompt_version="cache")
                entry.hit_count += 1
                stats["cache"] += 1
                continue
        remaining.append(txn)
    db.commit()
    progress(stats["cache"], stats["total"], 0)

    done = stats["cache"]
    # Identical narration patterns within this run are sent to the model once; the answer is then validated
    # separately for every member (direction, grounding of the merchant in *that* narration, threshold).
    groups: dict[str, list[Transaction]] = {}
    for txn in remaining:
        groups.setdefault(group_key(ws, txn) or f"single:{txn.transaction_id}", []).append(txn)
    leaders = [members[0] for members in groups.values()]
    members_of = {id(members[0]): members for members in groups.values()}
    stats["grouped"] = len(remaining) - len(leaders)
    # Speed: the local model keeps only the most recent prompt prefix cached. Running the categorisation batches of a
    # round back to back lets each reuse the cached taxonomy prefix (seconds instead of ~1.5 min on CPU); the
    # subcategory pass then runs once per category for the whole round instead of once per category per batch.
    # Results are stored and committed per round, so an interruption loses at most one round.
    for rstart in range(0, len(leaders), ROUND_SIZE):
        round_leaders = leaders[rstart:rstart + ROUND_SIZE]
        answered: list[tuple[Transaction, dict, TxnClassification | None, object]] = []  # (leader, payload, result, run)
        for start in range(0, len(round_leaders), batch_size):
            if cancelled():
                raise InterruptedError("cancelled")
            batch = round_leaders[start:start + batch_size]
            batch_members = sum(len(members_of[id(t)]) for t in batch)
            payload = [_txn_payload(i, t) for i, t in enumerate(batch)]
            try:
                res = pm.run("transaction_categorization", {"taxonomy": tax.for_prompt(), "transactions": payload}, item_count=len(batch))
            except LLMError as exc:
                log.error("classification batch failed: %s", exc)
                stats["failed"] += batch_members
                done += batch_members
                progress(done, stats["total"], stats["failed"])
                if exc.code == "llm_unavailable":
                    raise
                continue
            by_id = {r.transaction_id: r for r in res.data.results}
            by_id.update(_correct_directions(pm, tax, batch, payload, by_id))
            answered.extend((leader, payload[i], by_id.get(f"t{i}"), res) for i, leader in enumerate(batch))
            done += batch_members
            progress(done, stats["total"], stats["failed"])
        if not answered:
            continue
        # Re-number the round's answers t0..tN so one subcategory call can cover a category across all its batches.
        r_batch = [leader for leader, _p, _r, _run in answered]
        r_payload = [{**p, "transaction_id": f"t{j}"} for j, (_l, p, _r, _run) in enumerate(answered)]
        r_by_id = {f"t{j}": r.model_copy(update={"transaction_id": f"t{j}"}) for j, (_l, _p, r, _run) in enumerate(answered) if r}
        refined, sub_tag = _refine_subcategories(pm, tax, r_batch, r_payload, r_by_id)
        for j, (leader, _p, _r, res) in enumerate(answered):
            r = r_by_id.get(f"t{j}")
            version = res.tag
            if r is None:  # model skipped it → Uncategorized + review
                r = TxnClassification(transaction_id=f"t{j}", category="Uncategorized", merchant=None, confidence=0.0,
                                      reason="Model returned no result for this transaction", needs_review=True)
            elif f"t{j}" in refined:
                r = r.model_copy(update={"subcategory": refined[f"t{j}"]})
                version = f"{res.tag}+{sub_tag}"
            for txn in members_of[id(leader)]:
                _apply(db, ws, txn, r, tax, threshold, res, use_cache, stats, same_as=None if txn is leader else leader,
                       prompt_version=version)
        db.commit()
    return stats


def _upsert_cache(db: Session, ws, txn: Transaction, category_id, subcategory_id, merchant, channel, confidence, source: str) -> None:
    key = cache_key(ws, txn)
    # The cache is per case: what one case's data taught is never reused for another case.
    entry = db.scalar(select(ClassificationCache).where(ClassificationCache.case_id == txn.case_id, ClassificationCache.cache_key == key))
    if entry:
        if entry.source == "manual" and source != "manual":
            return
        entry.category_id, entry.subcategory_id, entry.merchant_name = category_id, subcategory_id, merchant
        entry.payment_channel, entry.confidence_score, entry.source = channel, confidence, source
        return
    db.add(ClassificationCache(workspace_id=ws, case_id=txn.case_id, cache_key=key, transaction_type=txn.transaction_type, category_id=category_id,
                               subcategory_id=subcategory_id, merchant_name=merchant, payment_channel=channel,
                               confidence_score=confidence, source=source))
    db.flush()


def manual_classify(db: Session, ws, txn: Transaction, category_id, subcategory_id, merchant: str | None, user_id, note: str | None = None) -> TransactionClassification:
    cat = db.scalar(select(Category).where(Category.workspace_id == ws, Category.category_id == category_id))
    if not cat:
        raise ValueError("Category not found")
    if cat.allowed_direction not in ("both", txn.transaction_type):
        raise ValueError(f"Category '{cat.category_name}' does not allow {txn.transaction_type} transactions")
    sub = None
    if subcategory_id:
        sub = db.scalar(select(Subcategory).where(Subcategory.subcategory_id == subcategory_id, Subcategory.category_id == cat.category_id))
        if not sub:
            raise ValueError("Subcategory does not belong to the selected category")
    db.execute(update(TransactionClassification).where(TransactionClassification.transaction_id == txn.transaction_id,
                                                       TransactionClassification.is_current.is_(True)).values(is_current=False))
    c = TransactionClassification(workspace_id=ws, case_id=txn.case_id, transaction_id=txn.transaction_id, category_id=cat.category_id,
                                  subcategory_id=sub.subcategory_id if sub else None, merchant_name=(merchant or None) and merchant[:255],
                                  confidence_score=Decimal("1"), classification_reason=note or "Manually verified by reviewer",
                                  model_name="manual", prompt_version="manual", classification_status="manual",
                                  needs_review=False, manually_verified=True, is_current=True, classified_by=user_id)
    db.add(c)
    db.flush()
    if cat.category_type not in NO_CACHE_TYPES:
        _upsert_cache(db, ws, txn, cat.category_id, c.subcategory_id, c.merchant_name, txn.payment_channel, Decimal("1"), "manual")
    return c


def approve_current(db: Session, ws, txn: Transaction, user_id) -> TransactionClassification | None:
    c = db.scalar(select(TransactionClassification).where(TransactionClassification.transaction_id == txn.transaction_id,
                                                          TransactionClassification.is_current.is_(True)))
    if not c:
        return None
    c.needs_review, c.manually_verified, c.classified_by = False, True, user_id
    cat = db.get(Category, c.category_id)
    if cat and cat.category_type not in NO_CACHE_TYPES:
        _upsert_cache(db, ws, txn, c.category_id, c.subcategory_id, c.merchant_name, txn.payment_channel, Decimal("1"), "manual")
    return c
