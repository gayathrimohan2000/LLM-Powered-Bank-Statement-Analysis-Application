"""Finalisation of a staged segment: entity resolution + persistence in ONE database transaction.

All matching happens inside ONE case (staging.case_id): people, accounts and transactions of other cases are
never consulted, so the same customer, PAN, account or statement can exist independently in several cases.

Identity rules (never based on LLM opinion alone):
  * account  — keyed HMAC fingerprint of the full, unmasked account number (unique per case).
               Masked / missing numbers never auto-match → account_verification review.
  * person   — PAN fingerprint, or same normalised name already holding this account,
               or same normalised name + same date of birth. Name-only similarity → separate
               profile + possible_duplicate_person review.
  * txn      — fingerprint with in-statement occurrence index; then date+amount+direction
               confirmed by balance/reference; then narration similarity (weak → review).
"""
import json
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from rapidfuzz import fuzz
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.case_scope import CaseScopeViolation, current_case, set_case_scope
from app.core.crypto import (
    account_last4, decrypt, encrypt, fingerprint, global_hash, is_masked_account, mask, mask_pan,
    normalize_account_number, normalize_pan,
)
from app.models import (
    AccountHolder, Bank, BankAccount, BankStatement, ExtractionStaging, PersonalInformation, Transaction,
    TransactionSource, UploadedFile,
)
from app.services.normalization import reconcile
from app.services.relationships import ownership_for, person_opinions
from app.services.review_queue import create_review

TITLES = re.compile(r"\b(mr|mrs|ms|miss|dr|shri|smt|kumari|m/s|prof)\b\.?", re.I)


class NeedsReview(Exception):
    def __init__(self, review_type: str, title: str, source_data: dict | None = None):
        super().__init__(title)
        self.review_type, self.title, self.source_data = review_type, title, source_data or {}


@dataclass
class FinalizeOutcome:
    statement: BankStatement
    account: BankAccount
    persons: list[PersonalInformation] = field(default_factory=list)
    new_transactions: int = 0
    duplicate_transactions: int = 0
    new_person_ids: list[uuid.UUID] = field(default_factory=list)
    duplicate_review_id: uuid.UUID | None = None


def normalize_name(name: str | None) -> str | None:
    if not name:
        return None
    n = TITLES.sub(" ", name.lower())
    n = re.sub(r"[^a-z\s]", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n or None


def normalize_bank_name(name: str) -> str:
    n = re.sub(r"[^a-z0-9\s]", " ", name.lower())
    toks = [t for t in n.split() if t not in {"ltd", "limited", "the", "co", "pvt"}]
    return " ".join(toks)


def lock_case(db: Session, case_id) -> None:
    """Serialise finalisation per case so concurrent files of one case cannot create duplicate entities
    (different cases never share entities, so they finalise in parallel)."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"finalize:{case_id}"})


def staging_entities(staging: ExtractionStaging) -> dict:
    raw = decrypt(staging.entities_encrypted)
    return json.loads(raw) if raw else {"holders": [], "account": {}}


def set_staging_entities(staging: ExtractionStaging, entities: dict) -> None:
    staging.entities_encrypted = encrypt(json.dumps(entities))


# ------------------------------------------------------------------ banks / accounts

def get_or_create_bank(db: Session, name: str, ifsc: str | None) -> Bank:
    norm = normalize_bank_name(name)
    bank = db.scalar(select(Bank).where(Bank.normalized_name == norm))
    code = ifsc[:4] if ifsc else None
    if not bank and code:
        bank = db.scalar(select(Bank).where(Bank.bank_code == code))
    if bank:
        if code and not bank.bank_code:
            bank.bank_code = code
        return bank
    bank = Bank(bank_name=name.strip()[:255], normalized_name=norm, bank_code=code)
    db.add(bank)
    db.flush()
    return bank


def _account_candidates(db: Session, ws, bank_id, last4) -> list[dict]:
    q = select(BankAccount, Bank.bank_name).join(Bank, Bank.bank_id == BankAccount.bank_id).where(
        BankAccount.workspace_id == ws, BankAccount.case_id == current_case(db))
    if last4:
        q = q.where(BankAccount.account_last4 == last4)
    if bank_id:
        q = q.where(BankAccount.bank_id == bank_id)
    return [{"account_id": str(a.account_id), "bank_name": b, "account_number_masked": mask(decrypt(a.account_number)) or f"XXXX{a.account_last4 or ''}",
             "account_type": a.account_type, "verification_status": a.verification_status} for a, b in db.execute(q.limit(20))]


def _fill(obj, values: dict) -> None:
    for k, v in values.items():
        if v not in (None, "") and getattr(obj, k) in (None, ""):
            setattr(obj, k, v)


def resolve_account(db: Session, ws, info: dict, resolution: dict | None) -> tuple[BankAccount, bool]:
    case = current_case(db)
    resolution = resolution or {}
    if resolution.get("action") == "link_existing":
        acc = db.scalar(select(BankAccount).where(BankAccount.workspace_id == ws, BankAccount.case_id == case,
                                                  BankAccount.account_id == uuid.UUID(str(resolution["account_id"]))))
        if not acc:
            raise ValueError("Selected account does not exist in this case")
        return acc, False

    bank_name = resolution.get("bank_name") or info.get("bank_name")
    number = normalize_account_number(resolution.get("account_number") or info.get("account_number"))
    masked = is_masked_account(number)
    last4 = account_last4(number)
    extra = {"account_type": info.get("account_type"), "customer_id": info.get("customer_id"),
             "branch_name": (info.get("branch_name") or "")[:255] or None, "ifsc_code": info.get("ifsc_code"),
             "currency": info.get("currency")}
    if not bank_name:
        raise NeedsReview("account_verification", "Bank could not be identified for this statement",
                          {"reason": "bank_missing", "account_number_masked": mask(number), "candidates": _account_candidates(db, ws, None, last4)})
    bank = get_or_create_bank(db, bank_name, info.get("ifsc_code"))

    if number and not masked:
        fp = fingerprint("account", ws, number)
        acc = db.scalar(select(BankAccount).where(BankAccount.workspace_id == ws, BankAccount.case_id == case,
                                                  BankAccount.account_fingerprint == fp))
        if acc:
            _fill(acc, extra)
            return acc, False
        acc = BankAccount(workspace_id=ws, case_id=case, bank_id=bank.bank_id, account_number=encrypt(number), account_fingerprint=fp,
                          account_last4=last4, is_masked=False, verification_status="auto_verified", **extra)
        db.add(acc)
        db.flush()
        return acc, True

    if resolution.get("action") == "create_new":
        acc = BankAccount(workspace_id=ws, case_id=case, bank_id=bank.bank_id, account_number=encrypt(number) if number else None,
                          account_fingerprint=None, account_last4=last4, is_masked=True, verification_status="verified", **extra)
        db.add(acc)
        db.flush()
        return acc, True
    reason = "account_number_masked" if number else "account_number_missing"
    raise NeedsReview("account_verification",
                      f"{bank.bank_name}: account number {'is masked' if number else 'is missing'} — confirm the account",
                      {"reason": reason, "bank_name": bank.bank_name, "account_number_masked": mask(number),
                       "candidates": _account_candidates(db, ws, bank.bank_id, last4)})


# ------------------------------------------------------------------ persons

def resolve_person(db: Session, ws, holder: dict, account: BankAccount) -> tuple[PersonalInformation, bool, str]:
    """Returns (person, created, match_reason). Only people of the account's case are candidates."""
    case = account.case_id
    pan = normalize_pan(holder.get("pan_number"))
    norm = normalize_name(holder.get("full_name"))
    dob = date.fromisoformat(holder["date_of_birth"]) if holder.get("date_of_birth") else None
    fill = {"full_name": holder.get("full_name"), "normalized_name": norm, "date_of_birth": dob,
            "address": holder.get("address"), "email": holder.get("email"), "mobile_number": holder.get("mobile_number")}
    if pan:
        pfp = fingerprint("pan", ws, pan)
        p = db.scalar(select(PersonalInformation).where(PersonalInformation.workspace_id == ws, PersonalInformation.case_id == case,
                                                        PersonalInformation.pan_fingerprint == pfp))
        if p:
            if p.verification_status != "verified":
                _fill(p, fill)
            return p, False, "pan"
    if norm:
        p = db.scalar(select(PersonalInformation).join(AccountHolder, AccountHolder.person_id == PersonalInformation.person_id).where(
            PersonalInformation.workspace_id == ws, PersonalInformation.case_id == case, AccountHolder.account_id == account.account_id,
            PersonalInformation.normalized_name == norm, AccountHolder.verification_status != "rejected"))
        if p and not (pan and p.pan_fingerprint and p.pan_fingerprint != fingerprint("pan", ws, pan)):
            if pan and not p.pan_fingerprint:
                p.pan_number, p.pan_fingerprint = encrypt(pan), fingerprint("pan", ws, pan)
            if p.verification_status != "verified":
                _fill(p, fill)
            return p, False, "same_account_same_name"
        if dob:
            p = db.scalar(select(PersonalInformation).where(PersonalInformation.workspace_id == ws, PersonalInformation.case_id == case,
                                                            PersonalInformation.normalized_name == norm,
                                                            PersonalInformation.date_of_birth == dob))
            if p and not (pan and p.pan_fingerprint and p.pan_fingerprint != fingerprint("pan", ws, pan)):
                if p.verification_status != "verified":
                    _fill(p, fill)
                return p, False, "name_and_dob"
    p = PersonalInformation(workspace_id=ws, case_id=case, pan_number=encrypt(pan), pan_fingerprint=fingerprint("pan", ws, pan) if pan else None,
                            verification_status="auto_verified" if pan else "pending_review", **fill)
    db.add(p)
    db.flush()
    return p, True, "new"


def similar_people(db: Session, ws, person: PersonalInformation, threshold: int = 88) -> list[PersonalInformation]:
    if not person.normalized_name:
        return []
    others = db.scalars(select(PersonalInformation).where(PersonalInformation.workspace_id == ws,
                                                          PersonalInformation.case_id == person.case_id,
                                                          PersonalInformation.person_id != person.person_id,
                                                          PersonalInformation.normalized_name.is_not(None)))
    return [o for o in others if fuzz.token_sort_ratio(o.normalized_name, person.normalized_name) >= threshold]


def link_holder(db: Session, ws, person: PersonalInformation, account: BankAccount, ownership: str, status: str) -> AccountHolder:
    if person.case_id != account.case_id:
        raise CaseScopeViolation("A person can only hold an account of the same case")
    h = db.scalar(select(AccountHolder).where(AccountHolder.person_id == person.person_id, AccountHolder.account_id == account.account_id))
    if h:
        if h.ownership_type != ownership and ownership == "joint":
            h.ownership_type = "joint"
        return h
    h = AccountHolder(workspace_id=ws, case_id=account.case_id, person_id=person.person_id, account_id=account.account_id, ownership_type=ownership,
                      verification_status=status)
    db.add(h)
    db.flush()
    return h


# ------------------------------------------------------------------ transactions

def _norm_desc(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _norm_ref(s: str | None) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", s or "").upper()


def canonical(t: dict) -> str:
    amount = t["debit"] if t["debit"] is not None else t["credit"]
    ttype = "debit" if t["debit"] is not None else "credit"
    bal = str(Decimal(t["balance"]).normalize()) if t.get("balance") else ""
    return "|".join([t["transaction_date"], ttype, str(Decimal(amount).normalize()), bal, _norm_ref(t.get("reference")),
                     _norm_desc(t["description"])])


def ingest_transactions(db: Session, ws, account: BankAccount, statement: BankStatement, staged: list[dict]) -> tuple[int, int, list[dict]]:
    if not staged:
        return 0, 0, []
    occ: dict[str, int] = defaultdict(int)
    fps = []
    for t in staged:
        base = canonical(t)
        occ[base] += 1
        fps.append(global_hash("txn", str(account.account_id), base, str(occ[base])))

    dmin = min(t["transaction_date"] for t in staged)
    dmax = max(t["transaction_date"] for t in staged)
    existing = list(db.scalars(select(Transaction).where(
        Transaction.account_id == account.account_id,
        Transaction.transaction_date >= date.fromisoformat(dmin), Transaction.transaction_date <= date.fromisoformat(dmax))))
    by_fp = {e.transaction_fingerprint: e for e in existing}
    all_fps = set(db.scalars(select(Transaction.transaction_fingerprint).where(Transaction.account_id == account.account_id)))
    by_key: dict[tuple, list[Transaction]] = defaultdict(list)
    for e in existing:
        amt = e.debit_amount if e.transaction_type == "debit" else e.credit_amount
        by_key[(e.transaction_date.isoformat(), e.transaction_type, Decimal(amt).normalize())].append(e)

    used: set = set()
    new = dup = 0
    weak: list[dict] = []
    for t, fp in zip(staged, fps):
        ttype = "debit" if t["debit"] is not None else "credit"
        amount = Decimal(t["debit"] if ttype == "debit" else t["credit"])
        bal = Decimal(t["balance"]) if t.get("balance") else None
        ref = _norm_ref(t.get("reference"))
        match, mtype = None, None
        e = by_fp.get(fp)
        if e is not None and e.transaction_id not in used:
            match, mtype = e, "overlap_exact"
        else:
            cands = [c for c in by_key.get((t["transaction_date"], ttype, amount.normalize()), []) if c.transaction_id not in used]
            strong = [c for c in cands if (bal is not None and c.balance is not None and c.balance == bal)
                      or (ref and c.reference_number and _norm_ref(c.reference_number) == ref)]
            if strong:
                match, mtype = strong[0], "overlap_strong"
            else:
                compatible = [c for c in cands
                              if not (bal is not None and c.balance is not None)
                              and not (ref and c.reference_number and _norm_ref(c.reference_number) != ref)]
                scored = sorted(((fuzz.token_set_ratio(_norm_desc(c.description), _norm_desc(t["description"])), c) for c in compatible),
                                key=lambda x: -x[0])
                if scored and scored[0][0] >= 90:
                    match, mtype = scored[0][1], "overlap_strong"
                elif scored and scored[0][0] >= 60:
                    match, mtype = scored[0][1], "overlap_weak"
        record = {"raw": t["original_record"], "normalized": {k: t.get(k) for k in (
            "transaction_date", "value_date", "description", "debit", "credit", "balance", "currency", "reference")}}
        if match is not None:
            used.add(match.transaction_id)
            if not db.scalar(select(TransactionSource.source_id).where(TransactionSource.transaction_id == match.transaction_id,
                                                                       TransactionSource.statement_id == statement.statement_id)):
                db.add(TransactionSource(case_id=account.case_id, transaction_id=match.transaction_id, statement_id=statement.statement_id,
                                         source_row_number=t.get("row_number"), source_page_number=t.get("page_number"),
                                         match_type=mtype, original_record=record))
            dup += 1
            if mtype == "overlap_weak":
                weak.append({"transaction_id": str(match.transaction_id), "existing_description": match.description,
                             "new_description": t["description"], "date": t["transaction_date"], "amount": str(amount),
                             "direction": ttype, "row_number": t.get("row_number"),
                             "narration_similarity": int(fuzz.token_set_ratio(_norm_desc(match.description), _norm_desc(t["description"])))})
            continue
        while fp in all_fps:  # pathological collision: keep both records
            fp = global_hash("txn-collision", fp)
        all_fps.add(fp)
        txn = Transaction(workspace_id=ws, case_id=account.case_id, account_id=account.account_id, statement_id=statement.statement_id,
                          transaction_date=date.fromisoformat(t["transaction_date"]),
                          value_date=date.fromisoformat(t["value_date"]) if t.get("value_date") else None,
                          description=t["description"], debit_amount=amount if ttype == "debit" else None,
                          credit_amount=amount if ttype == "credit" else None, balance=bal,
                          currency=t.get("currency") or account.currency, reference_number=(t.get("reference") or None) and t["reference"][:255],
                          transaction_type=ttype, transaction_fingerprint=fp, source_order=t.get("source_order"))
        db.add(txn)
        db.flush()
        db.add(TransactionSource(case_id=account.case_id, transaction_id=txn.transaction_id, statement_id=statement.statement_id,
                                 source_row_number=t.get("row_number"), source_page_number=t.get("page_number"),
                                 match_type="original", original_record=record))
        new += 1
    db.flush()
    return new, dup, weak


# ------------------------------------------------------------------ finalisation

def finalize_segment(db: Session, staging: ExtractionStaging, resolution: dict | None = None) -> FinalizeOutcome:
    ws = staging.workspace_id
    scope = current_case(db, required=False)
    if scope is None:
        set_case_scope(db, staging.case_id)
    elif scope != staging.case_id:
        raise CaseScopeViolation("Statement staged in another case than the one being processed")
    lock_case(db, staging.case_id)
    existing = db.scalar(select(BankStatement).where(BankStatement.file_id == staging.file_id,
                                                     BankStatement.segment_index == staging.segment_index))
    if existing:  # idempotent re-run
        staging.status, staging.statement_id = "finalized", existing.statement_id
        acc = db.get(BankAccount, existing.account_id)
        return FinalizeOutcome(statement=existing, account=acc)

    entities = staging_entities(staging)
    info = dict(entities.get("account") or {})
    account, account_created = resolve_account(db, ws, info, resolution)
    si = staging.statement_info or {}
    txns = staging.transactions or []
    currency = info.get("currency") or account.currency
    if account.currency and info.get("currency") and account.currency != info.get("currency"):
        currency = info["currency"]

    statement = BankStatement(
        workspace_id=ws, case_id=staging.case_id, account_id=account.account_id, file_id=staging.file_id, segment_index=staging.segment_index,
        segment_label=staging.segment_label,
        statement_date=date.fromisoformat(si["statement_date"]) if si.get("statement_date") else None,
        start_date=date.fromisoformat(si["start_date"]) if si.get("start_date") else None,
        end_date=date.fromisoformat(si["end_date"]) if si.get("end_date") else None,
        currency=currency,
        opening_balance=Decimal(si["opening_balance"]) if si.get("opening_balance") else None,
        closing_balance=Decimal(si["closing_balance"]) if si.get("closing_balance") else None,
        total_transactions=len(txns), processing_status="finalized",
        reconciliation_status=reconcile(Decimal(si["opening_balance"]) if si.get("opening_balance") else None,
                                        Decimal(si["closing_balance"]) if si.get("closing_balance") else None, txns),
    )
    if statement.start_date and statement.end_date and statement.end_date < statement.start_date:
        statement.start_date, statement.end_date = statement.end_date, statement.start_date
    db.add(statement)
    db.flush()
    outcome = FinalizeOutcome(statement=statement, account=account)

    # ---- people
    holders = [h for h in entities.get("holders", []) if h.get("full_name") or h.get("pan_number")]
    suggestions = staging.relationship_suggestions if isinstance(staging.relationship_suggestions, dict) else None
    prior_holders = list(db.scalars(select(AccountHolder).where(AccountHolder.account_id == account.account_id,
                                                                AccountHolder.verification_status != "rejected")))
    for i, h in enumerate(holders):
        person, created, reason = resolve_person(db, ws, h, account)
        ownership = ownership_for(i, holders, info, suggestions)
        is_new_link = not any(ph.person_id == person.person_id for ph in prior_holders)
        trusted = not account.is_masked or account.verification_status == "verified"
        status = "auto_verified" if trusted and (account_created or not prior_holders) else "pending_review"
        link = link_holder(db, ws, person, account, ownership, status if is_new_link else "auto_verified")
        outcome.persons.append(person)
        if created:
            outcome.new_person_ids.append(person.person_id)
            # Two different PANs prove two different people: only ask about candidates that could be the same.
            similar = [o for o in similar_people(db, ws, person) if not (person.pan_fingerprint and o.pan_fingerprint)]
            if similar:
                create_review(db, ws, "possible_duplicate_person",
                              f"'{person.full_name}' resembles {len(similar)} existing profile(s)",
                              entity_type="person", entity_id=person.person_id, file_id=staging.file_id,
                              source_data={"new_person_id": str(person.person_id), "new_name": person.full_name,
                                           "new_pan_masked": mask_pan(h.get("pan_number")),
                                           "new_account": f"XXXX{account.account_last4 or ''}",
                                           "candidates": [{"person_id": str(o.person_id), "name": o.full_name,
                                                           "same_dob": bool(person.date_of_birth and person.date_of_birth == o.date_of_birth),
                                                           "both_have_pan": bool(person.pan_fingerprint and o.pan_fingerprint),
                                                           "pan_masked": mask_pan(decrypt(o.pan_number))} for o in similar]},
                              ai_result=_opinions(similar, i, suggestions), priority=40)
        if is_new_link and link.verification_status == "pending_review":
            create_review(db, ws, "unverified_account_ownership",
                          f"Confirm '{person.full_name}' as holder of account XXXX{account.account_last4 or ''}",
                          entity_type="account_holder", entity_id=link.holder_id, file_id=staging.file_id,
                          source_data={"person_id": str(person.person_id), "person_name": person.full_name,
                                       "account_id": str(account.account_id), "account_last4": account.account_last4,
                                       "existing_holders": [str(ph.person_id) for ph in prior_holders],
                                       "match_reason": reason}, priority=30)
    if not holders and not prior_holders:
        create_review(db, ws, "unidentified_account_holder",
                      f"Account holder not identified for account XXXX{account.account_last4 or ''}",
                      entity_type="account", entity_id=account.account_id, file_id=staging.file_id,
                      source_data={"account_id": str(account.account_id), "statement_id": str(statement.statement_id)}, priority=30)

    # ---- transactions
    new, dup, weak = ingest_transactions(db, ws, account, statement, txns)
    statement.new_transactions, statement.duplicate_transactions = new, dup
    if txns and new == 0:
        statement.processing_status = "duplicate"
    outcome.new_transactions, outcome.duplicate_transactions = new, dup
    if weak:
        outcome.duplicate_review_id = create_review(db, ws, "potential_duplicate",
                      f"{len(weak)} transaction(s) matched an earlier statement only by date/amount and similar narration",
                      entity_type="statement", entity_id=statement.statement_id, file_id=staging.file_id,
                      source_data={"statement_id": str(statement.statement_id), "matches": weak[:200]}, priority=45).review_id
    if statement.reconciliation_status == "mismatch":
        create_review(db, ws, "extraction_error",
                      "Opening balance + transactions does not equal closing balance",
                      entity_type="statement", entity_id=statement.statement_id, file_id=staging.file_id,
                      source_data={"statement_id": str(statement.statement_id), "opening_balance": si.get("opening_balance"),
                                   "closing_balance": si.get("closing_balance"), "transactions": len(txns)}, priority=35)

    if not account.currency and currency:
        account.currency = currency
    staging.status, staging.statement_id = "finalized", statement.statement_id
    db.flush()
    return outcome


def _opinions(similar: list, index: int, suggestions: dict | None) -> dict | None:
    ops = person_opinions([str(o.person_id) for o in similar], index, suggestions)
    return {"opinions": ops} if ops else None


def file_status_rollup(db: Session, file: UploadedFile) -> None:
    statuses = list(db.scalars(select(ExtractionStaging.status).where(ExtractionStaging.file_id == file.file_id)))
    if not statuses:
        return
    if all(s == "finalized" for s in statuses):
        n = db.scalar(select(func.count()).select_from(BankStatement).where(BankStatement.file_id == file.file_id,
                                                                            BankStatement.processing_status != "duplicate"))
        if n == 0:
            file.processing_status, file.status_message = "duplicate", "All transactions already exist from earlier statements"
    elif any(s == "needs_review" for s in statuses):
        file.processing_status = "needs_review"
