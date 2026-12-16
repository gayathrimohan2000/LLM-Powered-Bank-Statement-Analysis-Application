"""AI judgement of ambiguous overlaps (duplicate_identification prompt).

Deterministic detection in ingestion.py inserts exact and balance/reference-proven overlaps once and
flags 'weak' overlaps (same date, amount and direction; only similar narration) on a potential_duplicate
review. This module asks the LLM, per weak pair, whether both rows are the same real transaction and
attaches the validated judgements to that review. It never changes stored transactions or amounts.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.crypto import redact_for_llm
from app.models import ManualReviewItem
from app.services.llm.client import LLMError

log = logging.getLogger(__name__)
BATCH = 10


def judge_review(db: Session, pm, review_id) -> dict | None:
    item = db.get(ManualReviewItem, review_id)
    if item is None or item.review_type != "potential_duplicate" or item.status != "pending":
        return None
    matches = (item.source_data or {}).get("matches") or []
    if not matches:
        return None
    judgements: dict[str, dict] = {}
    rejected: list[str] = []
    tag = None
    for start in range(0, len(matches), BATCH):
        batch = matches[start:start + BATCH]
        refs = {f"d{start + i + 1}": m for i, m in enumerate(batch)}
        data = {"pairs": [{"pair_ref": r, "date": m["date"], "amount": m["amount"], "direction": m.get("direction") or "debit",
                           "existing_narration": redact_for_llm(m["existing_description"])[:500],
                           "new_narration": redact_for_llm(m["new_description"])[:500],
                           "narration_similarity": max(0, min(100, int(m.get("narration_similarity") or 0)))}
                          for r, m in refs.items()]}
        try:
            run = pm.run("duplicate_identification", data, item_count=len(batch))
        except LLMError as exc:
            if exc.code == "llm_unavailable":
                raise
            log.warning("duplicate judgement failed: %s", exc.code)
            continue
        if not run.called_llm:
            return None
        tag = run.tag
        for j in run.data.judgements:
            m = refs.get(j.pair_ref)
            if m is None:
                rejected.append(f"unknown pair_ref {j.pair_ref}")
                continue
            judgements[f"{m['transaction_id']}:{m.get('row_number')}"] = {
                "transaction_id": m["transaction_id"], "row_number": m.get("row_number"),
                "is_same_transaction": j.is_same_transaction, "confidence": round(float(j.confidence), 3), "reason": j.reason[:300]}
    if not judgements:
        return None
    different = sum(1 for j in judgements.values() if not j["is_same_transaction"])
    item.ai_result = {"judgements": list(judgements.values()), "same": len(judgements) - different, "different": different,
                      "rejected": rejected, "prompt": tag}
    if different:
        item.priority = min(item.priority, 30)  # a likely-distinct transaction was folded into an existing one: check first
    db.commit()
    return item.ai_result
