"""AI insights: facts are computed with SQL; the LLM only writes the narrative around them."""
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services import analytics
from app.services.analytics import Scope, base_query
from app.services.chat import money
from app.services.llm import prompts
from app.services.llm.client import LLMError
from app.services.llm.schemas import InsightNarrative


def compute_facts(db: Session, ws, s: Scope) -> dict:
    ov = analytics.overview(db, ws, s)
    cur = analytics.primary_currency(db, ws, s)
    if cur is None:
        return {"empty": True}
    ch = analytics.charts(db, ws, s, cur)
    sc = Scope(**{**s.__dict__, "currency": cur})
    b = base_query(ws, sc).subquery()
    m = ch["monthly"]
    mom = None
    if len(m) >= 2:
        prev, last = Decimal(m[-2]["expenses"]), Decimal(m[-1]["expenses"])
        mom = {"previous_month": m[-2]["month"], "last_month": m[-1]["month"], "previous_expenses": money(prev, cur),
               "last_expenses": money(last, cur),
               "change_pct": f"{((last - prev) / prev * 100):.1f}%" if prev else "n/a"}
    largest = [{"date": str(r["transaction_date"]), "description": r["description"][:100], "amount": money(r["amount"], cur),
                "category": r["category_name"]} for r in db.execute(
        select(b).where(b.c.transaction_type == "debit").order_by(b.c.amount.desc()).limit(5)).mappings()]
    merchant = func.coalesce(b.c.merchant_name, b.c.counterparty_name)
    recurring = [{"merchant": r["merchant"], "months": r["months"], "total": money(r["total"], cur)} for r in db.execute(
        select(merchant.label("merchant"), func.count(func.distinct(func.to_char(b.c.transaction_date, "YYYY-MM"))).label("months"),
               func.sum(b.c.amount).label("total"))
        .where(b.c.transaction_type == "debit", merchant.is_not(None)).group_by(merchant)
        .having(func.count(func.distinct(func.to_char(b.c.transaction_date, "YYYY-MM"))) >= 3)
        .order_by(func.sum(b.c.amount).desc()).limit(8)).mappings()]
    money_row = next((x for x in ov["money"] if x["currency"] == cur), None) or {}
    cash_total = sum(Decimal(x["amount"]) for x in ch["cash"])
    exp = Decimal(str(money_row.get("expenses", 0)))
    return {
        "currency": cur,
        "transactions": money_row.get("transactions"),
        "identified_income": money(money_row.get("income"), cur),
        "identified_expenses": money(money_row.get("expenses"), cur),
        "net_cash_flow": money(money_row.get("net_cash_flow"), cur),
        "savings_rate": f"{(Decimal(str(money_row.get('net_cash_flow', 0))) / Decimal(str(money_row['income'])) * 100):.1f}%"
        if money_row.get("income") else "n/a",
        "top_expense_categories": [{"category": c["category"], "amount": money(c["amount"], cur),
                                    "share": f"{(Decimal(c['amount']) / exp * 100):.1f}%" if exp else "n/a"} for c in ch["category"][:5]],
        "month_over_month": mom,
        "largest_debits": largest,
        "recurring_payments": recurring,
        "cash_withdrawals": money(cash_total, cur),
        "uncategorised_or_review": ov["classification_needs_review"],
        "confirmed_own_transfers": ov["confirmed_transfers"],
        "other_currencies": [x["currency"] for x in ov["money"] if x["currency"] != cur],
    }


def generate(db: Session, llm, ws, s: Scope) -> dict:
    facts = compute_facts(db, ws, s)
    if facts.get("empty"):
        return {"facts": facts, "narrative": None, "error": None}
    try:
        res = llm.structured(prompts.INSIGHTS_SYSTEM, prompts.insights_user(facts), InsightNarrative)
        return {"facts": facts, "narrative": res.data.model_dump(), "model": res.model, "error": None}
    except LLMError as exc:
        return {"facts": facts, "narrative": None, "error": f"AI narrative unavailable ({exc.code}); facts are shown."}
