"""Person/account relationship suggestions (relationship_identification prompt) and their validation.

The LLM only ever sees temporary refs (h1, p1, a1), names, and facts computed here from encrypted
identifiers (same / different / unknown PAN and DOB). Its answer is validated before use:
  * unknown refs are dropped; the backend maps refs back to real ids (the model never sees ids),
  * matches contradicted by a different PAN or date of birth are rejected,
  * account matches must agree on bank and last 4 digits,
  * 'joint' ownership requires two or more holders or an account type that says joint.
Validated suggestions are advisory: identity itself is still established by the deterministic rules
in ingestion.py; the suggestions set ownership type and are attached to review items for humans.
"""
from __future__ import annotations

import logging
from datetime import date

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import account_last4, fingerprint, is_masked_account, normalize_account_number, normalize_pan
from app.models import AccountHolder, Bank, BankAccount, ManualReviewItem, PersonalInformation
from app.services.llm.client import LLMError
from app.core.case_scope import current_case

log = logging.getLogger(__name__)
NAME_SIMILARITY = 80


def _norm(name: str | None) -> str:
    from app.services.ingestion import normalize_name
    return normalize_name(name) or ""


def _relation(a, b) -> str:
    if a is None or b is None:
        return "unknown"
    return "same" if a == b else "different"


def build_request(db: Session, ws, entities: dict) -> tuple[dict, dict] | None:
    """Returns (prompt input, ref map) or None when there is nothing to decide (single holder, no candidates)."""
    holders = [h for h in entities.get("holders", []) if h.get("full_name") or h.get("pan_number")]
    info = entities.get("account") or {}
    number = normalize_account_number(info.get("account_number"))
    last4 = account_last4(number)
    this_account_id = None
    if number and not is_masked_account(number):
        this_account_id = db.scalar(select(BankAccount.account_id).where(
            BankAccount.workspace_id == ws, BankAccount.case_id == current_case(db), BankAccount.account_fingerprint == fingerprint("account", ws, number)))

    persons = list(db.scalars(select(PersonalInformation).where(PersonalInformation.workspace_id == ws, PersonalInformation.case_id == current_case(db),
                                                                PersonalInformation.normalized_name.is_not(None))))
    cand_persons = []
    for p in persons:
        best = max((fuzz.token_sort_ratio(p.normalized_name, _norm(h.get("full_name"))) for h in holders), default=0)
        if best >= NAME_SIMILARITY:
            cand_persons.append(p)
    cand_persons = cand_persons[:10]

    acc_q = select(BankAccount, Bank.bank_name).join(Bank, Bank.bank_id == BankAccount.bank_id).where(BankAccount.workspace_id == ws, BankAccount.case_id == current_case(db))
    bank_norm = _norm(info.get("bank_name"))
    cand_accounts = [(a, b) for a, b in db.execute(acc_q.limit(200))
                     if (last4 and a.account_last4 == last4) or (bank_norm and fuzz.token_set_ratio(_norm(b), bank_norm) >= 90)][:10]

    if not cand_persons and not cand_accounts and len(holders) <= 1:
        return None

    holder_rows, ref = [], {"holders": {}, "persons": {}, "accounts": {}}
    pan_fp = {}
    dob = {}
    for i, h in enumerate(holders):
        hr = f"h{i + 1}"
        ref["holders"][hr] = i
        pan = normalize_pan(h.get("pan_number"))
        pan_fp[hr] = fingerprint("pan", ws, pan) if pan else None
        dob[hr] = date.fromisoformat(h["date_of_birth"]) if h.get("date_of_birth") else None
        holder_rows.append({"holder_ref": hr, "full_name": (h.get("full_name") or None) and h["full_name"][:255],
                            "has_pan": bool(pan), "has_date_of_birth": bool(dob[hr])})

    held = {}
    if cand_persons:
        for ah, a, b in db.execute(select(AccountHolder, BankAccount, Bank.bank_name)
                                   .join(BankAccount, BankAccount.account_id == AccountHolder.account_id)
                                   .join(Bank, Bank.bank_id == BankAccount.bank_id)
                                   .where(AccountHolder.person_id.in_([p.person_id for p in cand_persons]),
                                          AccountHolder.verification_status != "rejected")):
            held.setdefault(ah.person_id, []).append((a.account_id, f"{b} XX{a.account_last4 or '????'}"))
    person_rows = []
    for j, p in enumerate(cand_persons):
        pr = f"p{j + 1}"
        ref["persons"][pr] = str(p.person_id)
        person_rows.append({
            "person_ref": pr, "full_name": p.full_name,
            "pan_relation": {hr: _relation(pan_fp[hr], p.pan_fingerprint) for hr in pan_fp},
            "dob_relation": {hr: _relation(dob[hr], p.date_of_birth) for hr in dob},
            "holds_this_account": bool(this_account_id and any(aid == this_account_id for aid, _ in held.get(p.person_id, []))),
            "accounts": [label for _, label in held.get(p.person_id, [])][:10]})

    holder_names = {}
    if cand_accounts:
        for ah, p in db.execute(select(AccountHolder, PersonalInformation)
                                .join(PersonalInformation, PersonalInformation.person_id == AccountHolder.person_id)
                                .where(AccountHolder.account_id.in_([a.account_id for a, _ in cand_accounts]))):
            if p.full_name:
                holder_names.setdefault(ah.account_id, []).append(p.full_name)
    account_rows = []
    for k, (a, b) in enumerate(cand_accounts):
        ar = f"a{k + 1}"
        ref["accounts"][ar] = {"account_id": str(a.account_id), "bank": b, "last4": a.account_last4}
        account_rows.append({"account_ref": ar, "bank_name": b, "account_last4": a.account_last4, "account_type": a.account_type,
                             "holder_names": holder_names.get(a.account_id, [])[:5]})
    ref["pan_relation"] = {p["person_ref"]: p["pan_relation"] for p in person_rows}
    ref["dob_relation"] = {p["person_ref"]: p["dob_relation"] for p in person_rows}
    data = {"statement_holders": holder_rows,
            "account": {"bank_name": info.get("bank_name"), "account_last4": last4,
                        "account_number_masked": is_masked_account(number) if number else None, "account_type": info.get("account_type")},
            "candidate_persons": person_rows, "candidate_accounts": account_rows}
    return data, ref


def validate_suggestions(result, ref: dict, entities: dict) -> dict:
    """Converts a RelationshipResult into id-based suggestions the backend may use. Unsafe parts are rejected (and listed)."""
    holders = [h for h in entities.get("holders", []) if h.get("full_name") or h.get("pan_number")]
    info = entities.get("account") or {}
    rejected, out_holders, seen = [], [], set()
    joint_by_type = "joint" in (info.get("account_type") or "").lower()
    for link in result.holder_links:
        if link.holder_ref not in ref["holders"] or link.holder_ref in seen:
            rejected.append(f"unknown or repeated holder_ref {link.holder_ref}")
            continue
        seen.add(link.holder_ref)
        person_id = None
        if link.matched_person_ref:
            if link.matched_person_ref not in ref["persons"]:
                rejected.append(f"invented person_ref {link.matched_person_ref}")
            elif "different" in (ref["pan_relation"][link.matched_person_ref].get(link.holder_ref),
                                 ref["dob_relation"][link.matched_person_ref].get(link.holder_ref)):
                rejected.append(f"{link.holder_ref}->{link.matched_person_ref} contradicted by PAN/date of birth")
            else:
                person_id = ref["persons"][link.matched_person_ref]
        ownership = link.ownership_type
        if len(holders) > 1:
            ownership = "joint"
        elif ownership == "joint" and not joint_by_type:
            rejected.append(f"{link.holder_ref}: joint ownership without a second holder or joint account type")
            ownership = "primary"
        elif ownership == "unknown" and len(holders) == 1:
            ownership = "primary"
        out_holders.append({"holder_index": ref["holders"][link.holder_ref], "ownership_type": ownership,
                            "matched_person_id": person_id, "match_strength": link.match_strength if person_id else "none",
                            "confidence": round(float(link.confidence), 3), "reason": link.reason[:300]})
    account = None
    am = result.account_match
    if am.matched_account_ref:
        cand = ref["accounts"].get(am.matched_account_ref)
        last4 = account_last4(normalize_account_number(info.get("account_number")))
        if not cand:
            rejected.append(f"invented account_ref {am.matched_account_ref}")
        elif not last4 or cand["last4"] != last4 or fuzz.token_set_ratio(_norm(cand["bank"]), _norm(info.get("bank_name"))) < 90:
            rejected.append(f"account {am.matched_account_ref} differs in bank or last 4 digits")
        else:
            account = {"account_id": cand["account_id"], "confidence": round(float(am.confidence), 3), "reason": am.reason[:300]}
    return {"holders": out_holders, "account": account, "rejected": rejected}


def suggest(db: Session, pm, ws, entities: dict, *, purpose: str = "pre_finalize") -> dict | None:
    req = build_request(db, ws, entities)
    if req is None:
        return None
    data, ref = req
    try:
        run = pm.run("relationship_identification", data, purpose=purpose)
    except LLMError as exc:
        if exc.code == "llm_unavailable":
            raise
        log.warning("relationship identification failed: %s", exc.code)
        return {"error": exc.code}
    if not run.called_llm:
        return None
    out = validate_suggestions(run.data, ref, entities)
    out["prompt"] = run.tag
    return out


def ownership_for(index: int, holders: list[dict], info: dict, suggestions: dict | None) -> str:
    """Deterministic default (joint when 2+ holders), refined by a validated suggestion."""
    if len(holders) > 1:
        return "joint"
    for h in (suggestions or {}).get("holders", []):
        if h["holder_index"] == index and h["ownership_type"] == "joint":
            return "joint"
    return "primary"


def person_opinions(candidate_ids: list[str], index: int, suggestions: dict | None) -> dict | None:
    """Opinion per candidate person for a possible-duplicate-person review (same shape the reviewer UI already shows)."""
    link = next((h for h in (suggestions or {}).get("holders", []) if h["holder_index"] == index), None)
    if link is None:
        return None
    out = {}
    for cid in candidate_ids:
        if link["matched_person_id"] == cid:
            out[cid] = {"verdict": "likely_same", "reason": link["reason"], "confidence": link["confidence"],
                        "strength": link["match_strength"], "prompt": suggestions.get("prompt")}
        elif link["confidence"] >= 0.7:
            out[cid] = {"verdict": "likely_different", "reason": link["reason"], "confidence": link["confidence"],
                        "prompt": suggestions.get("prompt")}
        else:
            out[cid] = {"verdict": "unclear", "reason": link["reason"], "confidence": link["confidence"], "prompt": suggestions.get("prompt")}
    return out


def enrich_person_reviews(db: Session, pm, ws) -> None:
    """Adds an AI opinion to open possible-duplicate-person reviews that have none (never merges anything)."""
    items = list(db.scalars(select(ManualReviewItem).where(ManualReviewItem.workspace_id == ws, ManualReviewItem.case_id == current_case(db), ManualReviewItem.status == "pending",
                                                           ManualReviewItem.review_type == "possible_duplicate_person",
                                                           ManualReviewItem.ai_result.is_(None))))
    for item in items:
        sd = item.source_data or {}
        new = db.get(PersonalInformation, item.entity_id) if item.entity_id else None
        cands = [db.get(PersonalInformation, c["person_id"]) for c in sd.get("candidates", [])]
        cands = [c for c in cands if c is not None and c.workspace_id == ws]
        if not new or not cands:
            continue
        holder = {"holder_ref": "h1", "full_name": new.full_name, "has_pan": bool(new.pan_fingerprint), "has_date_of_birth": bool(new.date_of_birth)}
        rows = [{"person_ref": f"p{j + 1}", "full_name": c.full_name,
                 "pan_relation": {"h1": _relation(new.pan_fingerprint, c.pan_fingerprint)},
                 "dob_relation": {"h1": _relation(new.date_of_birth, c.date_of_birth)}, "holds_this_account": False, "accounts": []}
                for j, c in enumerate(cands)]
        ref = {"holders": {"h1": 0}, "persons": {r["person_ref"]: str(c.person_id) for r, c in zip(rows, cands)}, "accounts": {},
               "pan_relation": {r["person_ref"]: r["pan_relation"] for r in rows}, "dob_relation": {r["person_ref"]: r["dob_relation"] for r in rows}}
        data = {"statement_holders": [holder], "account": {}, "candidate_persons": rows, "candidate_accounts": []}
        try:
            run = pm.run("relationship_identification", data, purpose="review_enrichment")
        except LLMError as exc:
            if exc.code == "llm_unavailable":
                raise
            item.ai_result = {"opinions": {str(c.person_id): {"verdict": "unclear", "reason": f"AI unavailable ({exc.code})"} for c in cands}}
            continue
        sugg = validate_suggestions(run.data, ref, {"holders": [{"full_name": new.full_name}], "account": {}})
        sugg["prompt"] = run.tag
        item.ai_result = {"opinions": person_opinions([str(c.person_id) for c in cands], 0, sugg) or {}, "rejected": sugg["rejected"]}
    db.commit()
