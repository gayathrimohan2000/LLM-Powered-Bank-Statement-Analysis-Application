"""Own-account transfer identification.

Candidates come from verified facts (shared verified holder, opposite directions, equal amount,
same currency, dates within a window, legs not already matched). The LLM then judges each
candidate from masked narrations and computed evidence. The backend makes the decision:
confirmed only when the LLM agrees with sufficient confidence AND objective evidence supports it;
everything else plausible goes to manual review.
"""
import logging
import re
from decimal import Decimal

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session, aliased

from app.core.case_scope import current_case
from app.core.crypto import redact_for_llm
from app.models import AccountHolder, BankAccount, Transaction, TransferMatch
from app.services.classification import ai_settings
from app.services.llm.client import LLMError
from app.services.review_queue import create_review

log = logging.getLogger(__name__)
TRUSTED = ("verified", "auto_verified")
WINDOW_DAYS = 3


def candidate_pairs(db: Session, ws, limit: int = 500) -> list[dict]:
    # Raw SQL is outside the session case scope: every table is filtered on the case explicitly.
    case = current_case(db)
    sql = text("""
    WITH owners AS (
        SELECT account_id, person_id FROM account_holders
        WHERE workspace_id = :ws AND case_id = :case AND verification_status IN ('verified','auto_verified')
    ), active AS (
        SELECT debit_transaction_id AS tid FROM transfer_matches WHERE case_id = :case AND verification_status <> 'rejected'
        UNION SELECT credit_transaction_id FROM transfer_matches WHERE case_id = :case AND verification_status <> 'rejected'
    )
    SELECT d.transaction_id AS d_id, c.transaction_id AS c_id, d.debit_amount AS amount,
           d.transaction_date AS d_date, c.transaction_date AS c_date, d.description AS d_desc, c.description AS c_desc,
           d.reference_number AS d_ref, c.reference_number AS c_ref,
           da.account_last4 AS d_last4, ca.account_last4 AS c_last4,
           abs(d.transaction_date - c.transaction_date) AS gap
    FROM transactions d
    JOIN transactions c ON c.case_id = d.case_id AND c.transaction_type = 'credit'
         AND c.account_id <> d.account_id AND c.credit_amount = d.debit_amount
         AND coalesce(c.currency,'') = coalesce(d.currency,'')
         AND abs(c.transaction_date - d.transaction_date) <= :window
    JOIN bank_accounts da ON da.account_id = d.account_id
    JOIN bank_accounts ca ON ca.account_id = c.account_id
    WHERE d.workspace_id = :ws AND d.case_id = :case AND d.transaction_type = 'debit' AND d.debit_amount > 0
      AND EXISTS (SELECT 1 FROM owners o1 JOIN owners o2 ON o1.person_id = o2.person_id
                  WHERE o1.account_id = d.account_id AND o2.account_id = c.account_id)
      AND d.transaction_id NOT IN (SELECT tid FROM active) AND c.transaction_id NOT IN (SELECT tid FROM active)
      AND NOT EXISTS (SELECT 1 FROM transfer_matches r WHERE r.debit_transaction_id = d.transaction_id
                      AND r.credit_transaction_id = c.transaction_id)
    ORDER BY gap, d.transaction_date
    LIMIT :limit
    """)
    rows = db.execute(sql, {"ws": ws, "case": case, "window": WINDOW_DAYS, "limit": limit}).mappings().all()
    out = []
    for r in rows:
        ref_match = bool(r["d_ref"] and r["c_ref"] and re.sub(r"\W", "", r["d_ref"]).upper() == re.sub(r"\W", "", r["c_ref"]).upper())
        mentions = bool((r["c_last4"] and r["c_last4"] in r["d_desc"]) or (r["d_last4"] and r["d_last4"] in r["c_desc"]))
        out.append({**dict(r), "ref_match": ref_match, "mentions_other_account": mentions})
    return out


def detect_transfers(db: Session, pm, ws) -> dict:
    settings = ai_settings(db, ws)
    threshold = Decimal(settings.transfer_threshold) if settings else Decimal("0.75")
    cands = candidate_pairs(db, ws)
    used: set = set()
    pairs = []
    for c in cands:  # greedy: each leg at most once, nearest dates first
        if c["d_id"] in used or c["c_id"] in used:
            continue
        used.update({c["d_id"], c["c_id"]})
        pairs.append(c)
    stats = {"candidates": len(pairs), "confirmed": 0, "review": 0, "rejected": 0}
    for start in range(0, len(pairs), 8):
        batch = pairs[start:start + 8]
        payload = [{"pair_id": f"p{i}", "amount": str(p["amount"]), "debit_date": str(p["d_date"]), "credit_date": str(p["c_date"]),
                    "debit_narration": redact_for_llm(p["d_desc"])[:2000], "credit_narration": redact_for_llm(p["c_desc"])[:2000],
                    "evidence": {"same_owner_verified": True, "reference_match": p["ref_match"],
                                 "narration_mentions_other_account": p["mentions_other_account"], "days_apart": int(p["gap"])}}
                   for i, p in enumerate(batch)]
        try:
            res = pm.run("own_account_transfer", {"pairs": payload}, item_count=len(batch))
            judgements = {j.pair_id: j for j in res.data.judgements}
        except LLMError as exc:
            log.warning("transfer judgement failed: %s", exc)
            judgements = {}
        for i, p in enumerate(batch):
            j = judgements.get(f"p{i}")
            strong = p["ref_match"] or p["mentions_other_account"] or p["gap"] <= 1
            if j and j.is_own_account_transfer and Decimal(str(j.confidence)) >= threshold and strong:
                status = "confirmed"
            elif (j and j.is_own_account_transfer) or p["ref_match"] or p["mentions_other_account"]:
                status = "pending_review"
            else:
                stats["rejected"] += 1
                continue
            reason = (f"[{res.tag}] {j.reason}" if j else "LLM judgement unavailable") + \
                f" | evidence: ref_match={p['ref_match']}, mentions_account={p['mentions_other_account']}, days_apart={p['gap']}"
            m = TransferMatch(workspace_id=ws, case_id=current_case(db), debit_transaction_id=p["d_id"], credit_transaction_id=p["c_id"],
                              matching_amount=p["amount"], matching_reason=reason[:2000],
                              confidence_score=Decimal(str(round(j.confidence, 4))) if j else None, verification_status=status)
            db.add(m)
            db.flush()
            if status == "confirmed":
                stats["confirmed"] += 1
            else:
                stats["review"] += 1
                create_review(db, ws, "uncertain_transfer", f"Possible own-account transfer of {p['amount']}",
                              entity_type="transfer", entity_id=m.transfer_id,
                              source_data={"transfer_id": str(m.transfer_id), "debit": {"date": str(p["d_date"]), "description": p["d_desc"], "account_last4": p["d_last4"]},
                                           "credit": {"date": str(p["c_date"]), "description": p["c_desc"], "account_last4": p["c_last4"]},
                                           "amount": str(p["amount"])},
                              ai_result={"is_transfer": j.is_own_account_transfer if j else None,
                                         "confidence": j.confidence if j else None, "reason": reason}, priority=55)
        db.commit()
    return stats
