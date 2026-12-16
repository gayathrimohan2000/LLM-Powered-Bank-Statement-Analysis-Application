"""All dashboard figures are SQL aggregates over the finalised tables. The LLM never computes totals.

Definitions
  total credits / debits : every credit / debit in scope
  identified income      : credits whose current category type is income/business, excluding internal transfers
  identified expenses    : debits whose current category type is expense/liability/business, excluding internal transfers
  internal transfer      : a leg of a CONFIRMED transfer_match whose other leg's account is also in scope
Joint accounts never double count: person filters use EXISTS on account_holders (no row multiplication).
Overlapping statements never double count: a transaction exists once; statement scope uses transaction_sources.
Currencies are never mixed: money figures are returned per currency, charts for one currency.
"""
import uuid
from dataclasses import dataclass, fields
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, case, distinct, exists, func, literal, or_, select
from sqlalchemy.orm import Session, aliased

from app.models import (
    AccountHolder, Bank, BankAccount, BankStatement, Category, ManualReviewItem, PersonalInformation, Subcategory,
    Transaction, TransactionClassification, TransactionSource, TransferMatch, UploadedFile,
)
from app.models.enums import EXPENSE_TYPES, INCOME_TYPES

T = Transaction
C = TransactionClassification
ZERO = Decimal("0")


@dataclass
class Scope:
    person_id: uuid.UUID | None = None
    bank_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None
    statement_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    subcategory_id: uuid.UUID | None = None
    merchant: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    currency: str | None = None
    direction: str | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    search: str | None = None
    needs_review: bool | None = None
    uncategorized_only: bool = False

    def as_dict(self):
        return {f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) not in (None, False)}


def scope_accounts(ws, s: Scope):
    q = select(BankAccount.account_id).where(BankAccount.workspace_id == ws)
    if s.person_id:
        q = q.where(exists().where(AccountHolder.account_id == BankAccount.account_id, AccountHolder.person_id == s.person_id,
                                   AccountHolder.verification_status != "rejected"))
    if s.bank_id:
        q = q.where(BankAccount.bank_id == s.bank_id)
    if s.account_id:
        q = q.where(BankAccount.account_id == s.account_id)
    if s.statement_id:
        q = q.where(BankAccount.account_id.in_(select(BankStatement.account_id).where(BankStatement.statement_id == s.statement_id)))
    return q


def internal_expr(ws, s: Scope):
    accs = scope_accounts(ws, s)
    leg = aliased(Transaction)
    tm = aliased(TransferMatch)
    as_debit = exists(select(literal(1)).select_from(tm).join(leg, leg.transaction_id == tm.credit_transaction_id).where(
        tm.debit_transaction_id == T.transaction_id, tm.verification_status == "confirmed", leg.account_id.in_(accs)))
    as_credit = exists(select(literal(1)).select_from(tm).join(leg, leg.transaction_id == tm.debit_transaction_id).where(
        tm.credit_transaction_id == T.transaction_id, tm.verification_status == "confirmed", leg.account_id.in_(accs)))
    return or_(as_debit, as_credit)


def base_query(ws, s: Scope, extra_cols=()):
    """Scoped transactions joined with their current classification."""
    amount = func.coalesce(T.debit_amount, T.credit_amount)
    internal = internal_expr(ws, s).label("is_internal")
    q = (select(T.transaction_id, T.account_id, T.statement_id, T.transaction_date, T.description, T.debit_amount, T.credit_amount,
                T.balance, T.currency, T.reference_number, T.payment_channel, T.counterparty_name, T.transaction_type,
                amount.label("amount"), C.category_id, Category.category_name, Category.category_type, C.subcategory_id,
                Subcategory.subcategory_name, C.merchant_name, C.confidence_score, C.needs_review, C.manually_verified,
                C.classification_status, internal, *extra_cols)
         .select_from(T)
         .outerjoin(C, and_(C.transaction_id == T.transaction_id, C.is_current.is_(True)))
         .outerjoin(Category, Category.category_id == C.category_id)
         .outerjoin(Subcategory, Subcategory.subcategory_id == C.subcategory_id)
         .where(T.workspace_id == ws, T.account_id.in_(scope_accounts(ws, s))))
    if s.statement_id:
        q = q.where(exists().where(TransactionSource.transaction_id == T.transaction_id, TransactionSource.statement_id == s.statement_id))
    if s.category_id:
        q = q.where(C.category_id == s.category_id)
    if s.subcategory_id:
        q = q.where(C.subcategory_id == s.subcategory_id)
    if s.merchant:
        q = q.where(or_(C.merchant_name.ilike(s.merchant), T.counterparty_name.ilike(s.merchant)))
    if s.date_from:
        q = q.where(T.transaction_date >= s.date_from)
    if s.date_to:
        q = q.where(T.transaction_date <= s.date_to)
    if s.currency:
        q = q.where(T.currency == s.currency) if s.currency != "N/A" else q.where(T.currency.is_(None))
    if s.direction in ("debit", "credit"):
        q = q.where(T.transaction_type == s.direction)
    if s.min_amount is not None:
        q = q.where(amount >= s.min_amount)
    if s.max_amount is not None:
        q = q.where(amount <= s.max_amount)
    if s.search:
        like = f"%{s.search.replace('%', '').replace('_', ' ')}%"
        q = q.where(or_(T.description.ilike(like), T.reference_number.ilike(like), C.merchant_name.ilike(like)))
    if s.needs_review is not None:
        q = q.where(C.needs_review.is_(s.needs_review))
    if s.uncategorized_only:
        q = q.where(C.classification_id.is_(None))
    return q


def _flags(b):
    income = and_(b.c.transaction_type == "credit", b.c.is_internal.is_(False), b.c.category_type.in_(INCOME_TYPES))
    expense = and_(b.c.transaction_type == "debit", b.c.is_internal.is_(False), b.c.category_type.in_(EXPENSE_TYPES))
    return income, expense


def _money_cols(b):
    income, expense = _flags(b)
    return (
        func.coalesce(func.sum(b.c.credit_amount), 0).label("total_credits"),
        func.coalesce(func.sum(b.c.debit_amount), 0).label("total_debits"),
        func.coalesce(func.sum(case((income, b.c.credit_amount), else_=0)), 0).label("income"),
        func.coalesce(func.sum(case((expense, b.c.debit_amount), else_=0)), 0).label("expenses"),
        func.coalesce(func.sum(case((b.c.is_internal, b.c.amount), else_=0)), 0).label("internal_transfer_amount"),
        func.count().label("transactions"),
    )


def primary_currency(db: Session, ws, s: Scope) -> str | None:
    b = base_query(ws, Scope(**{**s.__dict__, "currency": None})).subquery()
    row = db.execute(select(b.c.currency, func.count()).group_by(b.c.currency).order_by(func.count().desc()).limit(1)).first()
    return (row[0] or "N/A") if row else None


def _f(v) -> float:
    return float(v or 0)


def overview(db: Session, ws, s: Scope) -> dict:
    b = base_query(ws, s).subquery()
    per_currency = []
    for r in db.execute(select(b.c.currency, *_money_cols(b)).group_by(b.c.currency).order_by(func.count().desc())).mappings():
        per_currency.append({"currency": r["currency"] or "N/A", "total_credits": _f(r["total_credits"]), "total_debits": _f(r["total_debits"]),
                             "income": _f(r["income"]), "expenses": _f(r["expenses"]),
                             "net_cash_flow": _f(r["income"]) - _f(r["expenses"]),
                             "net_flow_all": _f(r["total_credits"]) - _f(r["total_debits"]),
                             "internal_transfer_amount": _f(r["internal_transfer_amount"]), "transactions": r["transactions"]})
    accs = scope_accounts(ws, s)
    counts = db.execute(select(
        select(func.count(distinct(BankStatement.file_id))).where(BankStatement.account_id.in_(accs)).scalar_subquery().label("files_with_statements"),
        select(func.count()).select_from(UploadedFile).where(UploadedFile.workspace_id == ws).scalar_subquery().label("uploaded_files"),
        select(func.count()).select_from(BankStatement).where(BankStatement.account_id.in_(accs)).scalar_subquery().label("statements"),
        select(func.count(distinct(AccountHolder.person_id))).where(AccountHolder.account_id.in_(accs), AccountHolder.verification_status != "rejected").scalar_subquery().label("individuals"),
        select(func.count()).select_from(accs.subquery()).scalar_subquery().label("bank_accounts"),
    )).mappings().one()
    agg = db.execute(select(
        func.count().label("transactions"),
        func.count(b.c.category_id).label("categorized"),
        func.count().filter(b.c.needs_review.is_(True)).label("needs_review"),
        func.count().filter(b.c.is_internal.is_(True)).label("internal_legs"),
    )).mappings().one()
    confirmed = db.scalar(select(func.count()).select_from(TransferMatch).where(
        TransferMatch.workspace_id == ws, TransferMatch.verification_status == "confirmed",
        TransferMatch.debit_transaction_id.in_(select(b.c.transaction_id))))
    pending_reviews = db.scalar(select(func.count()).select_from(ManualReviewItem).where(
        ManualReviewItem.workspace_id == ws, ManualReviewItem.status == "pending"))
    return {
        "uploaded_files": counts["uploaded_files"], "statements": counts["statements"], "individuals": counts["individuals"],
        "bank_accounts": counts["bank_accounts"], "transactions": agg["transactions"], "ai_categorized": agg["categorized"],
        "classification_needs_review": agg["needs_review"], "confirmed_transfers": confirmed or 0,
        "pending_reviews": pending_reviews or 0, "money": per_currency,
    }


def charts(db: Session, ws, s: Scope, currency: str | None) -> dict:
    cur = currency or primary_currency(db, ws, s)
    if cur is None:
        return {"currency": None, "empty": True}
    sc = Scope(**{**s.__dict__, "currency": cur})
    b = base_query(ws, sc).subquery()
    income, expense = _flags(b)
    month = func.to_char(b.c.transaction_date, "YYYY-MM")

    def rows(q):
        return [dict(r) for r in db.execute(q).mappings()]

    monthly = rows(select(month.label("month"), *_money_cols(b)).group_by(month).order_by(month))
    exp_amt = func.sum(case((expense, b.c.debit_amount), else_=0))
    category = rows(select(func.coalesce(b.c.category_name, "Not yet categorised").label("category"), b.c.category_id,
                           exp_amt.label("amount"), func.count().label("count"))
                    .where(expense).group_by(b.c.category_name, b.c.category_id).order_by(exp_amt.desc()))
    subcategory = rows(select(b.c.category_name.label("category"), func.coalesce(b.c.subcategory_name, "(none)").label("subcategory"),
                              exp_amt.label("amount"), func.count().label("count"))
                       .where(expense).group_by(b.c.category_name, b.c.subcategory_name).order_by(exp_amt.desc()).limit(15))
    daily = rows(select(b.c.transaction_date.label("date"), func.coalesce(func.sum(b.c.credit_amount), 0).label("credits"),
                        func.coalesce(func.sum(b.c.debit_amount), 0).label("debits"), func.count().label("count"))
                 .group_by(b.c.transaction_date).order_by(b.c.transaction_date))
    bank = rows(select(Bank.bank_id, Bank.bank_name.label("bank"), func.coalesce(func.sum(b.c.credit_amount), 0).label("credits"),
                       func.coalesce(func.sum(b.c.debit_amount), 0).label("debits"), func.count().label("count"))
                .select_from(b).join(BankAccount, BankAccount.account_id == b.c.account_id).join(Bank, Bank.bank_id == BankAccount.bank_id)
                .group_by(Bank.bank_id, Bank.bank_name).order_by(func.count().desc()))
    account = rows(select(b.c.account_id, Bank.bank_name.label("bank"), BankAccount.account_last4.label("last4"),
                          func.coalesce(func.sum(b.c.credit_amount), 0).label("credits"),
                          func.coalesce(func.sum(b.c.debit_amount), 0).label("debits"),
                          func.coalesce(func.sum(case((income, b.c.credit_amount), else_=0)), 0).label("income"),
                          func.coalesce(func.sum(case((expense, b.c.debit_amount), else_=0)), 0).label("expenses"),
                          func.count().label("count"))
                   .select_from(b).join(BankAccount, BankAccount.account_id == b.c.account_id).join(Bank, Bank.bank_id == BankAccount.bank_id)
                   .group_by(b.c.account_id, Bank.bank_name, BankAccount.account_last4))
    merchant = func.coalesce(b.c.merchant_name, b.c.counterparty_name)
    merchants = rows(select(merchant.label("merchant"), func.sum(b.c.debit_amount).label("amount"), func.count().label("count"))
                     .where(b.c.transaction_type == "debit", merchant.is_not(None), b.c.is_internal.is_(False))
                     .group_by(merchant).order_by(func.sum(b.c.debit_amount).desc()).limit(10))
    channels = rows(select(func.coalesce(b.c.payment_channel, "Unknown").label("channel"), func.count().label("count"),
                           func.coalesce(func.sum(b.c.amount), 0).label("amount")).group_by(b.c.payment_channel).order_by(func.count().desc()))
    cash_flag = and_(b.c.transaction_type == "debit", or_(b.c.category_name == "Cash Withdrawal", b.c.payment_channel == "ATM"))
    cash = rows(select(month.label("month"), func.coalesce(func.sum(b.c.debit_amount), 0).label("amount"), func.count().label("count"))
                .where(cash_flag).group_by(month).order_by(month))
    coverage = db.execute(select(
        func.count().filter(b.c.category_id.is_(None)).label("not_categorised"),
        func.count().filter(b.c.manually_verified.is_(True)).label("manually_verified"),
        func.count().filter(and_(b.c.needs_review.is_(True), b.c.manually_verified.is_(False))).label("needs_review"),
        func.count().filter(and_(b.c.category_id.is_not(None), b.c.needs_review.is_(False), b.c.manually_verified.is_(False))).label("ai_confident"),
    )).mappings().one()
    return {"currency": cur, "empty": not monthly, "monthly": monthly, "category": category, "subcategory": subcategory,
            "daily": daily[-366:], "bank": bank, "account": account, "merchants": merchants, "channels": channels,
            "cash": cash, "coverage": dict(coverage)}


def category_dashboard(db: Session, ws, s: Scope, currency: str | None) -> dict:
    cur = currency or primary_currency(db, ws, s)
    if cur is None:
        return {"currency": None, "categories": []}
    b = base_query(ws, Scope(**{**s.__dict__, "currency": cur})).subquery()
    _, expense = _flags(b)
    total_exp = db.scalar(select(func.coalesce(func.sum(case((expense, b.c.debit_amount), else_=0)), 0))) or ZERO
    cats = [dict(r) for r in db.execute(
        select(b.c.category_id, b.c.category_name, b.c.category_type,
               func.coalesce(func.sum(b.c.debit_amount), 0).label("debit_total"),
               func.coalesce(func.sum(b.c.credit_amount), 0).label("credit_total"),
               func.coalesce(func.sum(case((expense, b.c.debit_amount), else_=0)), 0).label("expense_total"),
               func.count().label("count"), func.avg(b.c.confidence_score).label("avg_confidence"),
               func.count().filter(and_(b.c.needs_review.is_(True), b.c.manually_verified.is_(False))).label("pending_review"))
        .where(b.c.category_id.is_not(None)).group_by(b.c.category_id, b.c.category_name, b.c.category_type)
        .order_by(func.coalesce(func.sum(b.c.debit_amount), 0).desc())).mappings()]
    subs = {}
    for r in db.execute(select(b.c.category_id, b.c.subcategory_id, func.coalesce(b.c.subcategory_name, "(none)").label("subcategory"),
                               func.coalesce(func.sum(b.c.amount), 0).label("amount"), func.count().label("count"))
                        .where(b.c.category_id.is_not(None)).group_by(b.c.category_id, b.c.subcategory_id, b.c.subcategory_name)).mappings():
        subs.setdefault(r["category_id"], []).append(dict(r))
    month = func.to_char(b.c.transaction_date, "YYYY-MM")
    trend = {}
    for r in db.execute(select(b.c.category_id, month.label("month"), func.coalesce(func.sum(b.c.amount), 0).label("amount"))
                        .where(b.c.category_id.is_not(None)).group_by(b.c.category_id, month).order_by(month)).mappings():
        trend.setdefault(r["category_id"], []).append({"month": r["month"], "amount": r["amount"]})
    merchant = func.coalesce(b.c.merchant_name, b.c.counterparty_name)
    top = {}
    for r in db.execute(select(b.c.category_id, merchant.label("merchant"), func.sum(b.c.amount).label("amount"), func.count().label("count"))
                        .where(b.c.category_id.is_not(None), merchant.is_not(None)).group_by(b.c.category_id, merchant)
                        .order_by(func.sum(b.c.amount).desc())).mappings():
        lst = top.setdefault(r["category_id"], [])
        if len(lst) < 5:
            lst.append({"merchant": r["merchant"], "amount": r["amount"], "count": r["count"]})
    for c in cats:
        c["pct_of_expenses"] = float(c["expense_total"] / total_exp * 100) if total_exp else 0.0
        c["subcategories"] = sorted(subs.get(c["category_id"], []), key=lambda x: -x["amount"])
        c["monthly"] = trend.get(c["category_id"], [])
        c["top_merchants"] = top.get(c["category_id"], [])
    return {"currency": cur, "total_expenses": total_exp, "categories": cats}


def scope_options(db: Session, ws) -> dict:
    persons = [{"id": str(p.person_id), "label": p.full_name or "Unnamed person"} for p in db.scalars(
        select(PersonalInformation).where(PersonalInformation.workspace_id == ws).order_by(PersonalInformation.full_name))]
    banks = [{"id": str(bid), "label": name} for bid, name in db.execute(
        select(distinct(Bank.bank_id), Bank.bank_name).join(BankAccount, BankAccount.bank_id == Bank.bank_id)
        .where(BankAccount.workspace_id == ws).order_by(Bank.bank_name))]
    accounts = [{"id": str(a.account_id), "label": f"{bn} XXXX{a.account_last4 or '????'}", "bank_id": str(a.bank_id)}
                for a, bn in db.execute(select(BankAccount, Bank.bank_name).join(Bank, Bank.bank_id == BankAccount.bank_id)
                                        .where(BankAccount.workspace_id == ws).order_by(Bank.bank_name))]
    statements = [{"id": str(st.statement_id), "label": f"{fname} ({st.start_date} → {st.end_date})", "account_id": str(st.account_id)}
                  for st, fname in db.execute(select(BankStatement, UploadedFile.file_name)
                                              .join(UploadedFile, UploadedFile.file_id == BankStatement.file_id)
                                              .where(BankStatement.workspace_id == ws).order_by(BankStatement.start_date.desc()))]
    categories = [{"id": str(c.category_id), "label": c.category_name} for c in db.scalars(
        select(Category).where(Category.workspace_id == ws).order_by(Category.category_name))]
    currencies = [c or "N/A" for c in db.scalars(select(distinct(T.currency)).where(T.workspace_id == ws))]
    return {"persons": persons, "banks": banks, "accounts": accounts, "statements": statements, "categories": categories,
            "currencies": currencies}


def account_profiles(db: Session, ws, s: Scope) -> list[dict]:
    """Per-account details for the accounts in scope (person/bank/account filters): bank, masked number, holders,
    statement coverage, and the opening/closing balances exactly as printed on the earliest/latest statement."""
    from app.api.routes.entities import account_out  # reuse the one masking/holder formatter

    out = []
    for a in db.scalars(select(BankAccount).where(BankAccount.account_id.in_(scope_accounts(ws, s))).order_by(BankAccount.created_at)):
        info = account_out(db, a).model_dump(mode="json")
        sts = list(db.scalars(select(BankStatement).where(BankStatement.account_id == a.account_id)
                              .order_by(BankStatement.start_date.asc().nulls_last(), BankStatement.created_at)))
        first = next((x for x in sts if x.opening_balance is not None), None)
        last = next((x for x in reversed(sts) if x.closing_balance is not None), None)
        agg = db.execute(select(func.min(T.transaction_date), func.max(T.transaction_date),
                                func.coalesce(func.sum(T.credit_amount), ZERO), func.coalesce(func.sum(T.debit_amount), ZERO))
                         .where(T.account_id == a.account_id)).one()
        info.update({
            "period_from": agg[0].isoformat() if agg[0] else None, "period_to": agg[1].isoformat() if agg[1] else None,
            "total_credits": str(agg[2]), "total_debits": str(agg[3]),
            "opening_balance": str(first.opening_balance) if first else None, "opening_date": (first.start_date.isoformat() if first and first.start_date else None),
            "closing_balance": str(last.closing_balance) if last else None, "closing_date": (last.end_date.isoformat() if last and last.end_date else None),
            "currency": a.currency or next((x.currency for x in sts if x.currency), None) or db.scalar(
                select(T.currency).where(T.account_id == a.account_id, T.currency.is_not(None)).group_by(T.currency)
                .order_by(func.count().desc()).limit(1)),
        })
        out.append(info)
    return out
