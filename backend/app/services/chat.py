"""Question answering: LLM → typed QueryPlan → validated, read-only, parameterised queries → LLM explanation.

The LLM never sees SQL and never produces figures: every number in the answer comes from
`result`, which is computed here, and the raw result is returned to the UI alongside the text.
"""
import re
from datetime import date
from decimal import Decimal

from rapidfuzz import fuzz, process
from sqlalchemy import and_, func, literal_column, select
from sqlalchemy.orm import Session

from app.models import Bank, BankAccount, Category, PersonalInformation, Subcategory
from app.services import analytics
from app.services.analytics import Scope, base_query
from app.services.llm.client import LLMError
from app.services.llm.schemas import QueryPlan
from app.core.case_scope import current_case


def money(v, cur) -> str:
    return f"{cur or ''} {Decimal(v or 0):,.2f}".strip()


def _best(query: str | None, choices: dict, cutoff: int = 70):
    if not query or not choices:
        return None
    m = process.extractOne(query, list(choices.keys()), scorer=fuzz.WRatio, score_cutoff=cutoff)
    return choices[m[0]] if m else None


def known_entities(db: Session, ws) -> dict:
    return {
        "persons": [p for p in db.scalars(select(PersonalInformation.full_name).where(PersonalInformation.workspace_id == ws, PersonalInformation.case_id == current_case(db))) if p],
        "banks": list(db.scalars(select(Bank.bank_name).join(BankAccount, BankAccount.bank_id == Bank.bank_id)
                                 .where(BankAccount.workspace_id == ws, BankAccount.case_id == current_case(db)).distinct())),
        "categories": list(db.scalars(select(Category.category_name).where(Category.workspace_id == ws, Category.is_active.is_(True)))),
    }


def resolve_scope(db: Session, ws, plan: QueryPlan) -> tuple[Scope, list[str], bool]:
    """Returns (scope, notes, unresolved). An entity the user named but that does not exist yields
    unresolved=True: we answer 'not found' instead of silently widening the scope."""
    f = plan.filters
    s, notes, unresolved = Scope(), [], False
    if f.person_name:
        persons = {p.full_name: p.person_id for p in db.scalars(select(PersonalInformation).where(PersonalInformation.workspace_id == ws, PersonalInformation.case_id == current_case(db))) if p.full_name}
        s.person_id = _best(f.person_name, persons)
        if not s.person_id:
            notes.append(f"No person matching '{f.person_name}'"); unresolved = True
    if f.bank_name:
        banks = {b.bank_name: b.bank_id for b in db.scalars(select(Bank).join(BankAccount, BankAccount.bank_id == Bank.bank_id).where(BankAccount.workspace_id == ws, BankAccount.case_id == current_case(db)))}
        s.bank_id = _best(f.bank_name, banks)
        if not s.bank_id:
            notes.append(f"No bank matching '{f.bank_name}'"); unresolved = True
    if f.account_hint:
        digits = re.sub(r"\D", "", f.account_hint)[-4:]
        if digits:
            acc = db.scalar(select(BankAccount.account_id).where(BankAccount.workspace_id == ws, BankAccount.case_id == current_case(db), BankAccount.account_last4.endswith(digits)))
            s.account_id = acc
            if not acc:
                notes.append(f"No account ending {digits}"); unresolved = True
    if f.category:
        cats = {c.category_name: c.category_id for c in db.scalars(select(Category).where(Category.workspace_id == ws))}
        s.category_id = _best(f.category, cats, 75)
        if not s.category_id:
            notes.append(f"No category matching '{f.category}'"); unresolved = True
    if f.subcategory:
        q = select(Subcategory).join(Category, Category.category_id == Subcategory.category_id).where(Category.workspace_id == ws)
        if s.category_id:
            q = q.where(Subcategory.category_id == s.category_id)
        subs = {x.subcategory_name: x.subcategory_id for x in db.scalars(q)}
        s.subcategory_id = _best(f.subcategory, subs, 75)
    s.direction = f.direction
    s.min_amount = Decimal(str(f.min_amount)) if f.min_amount is not None else None
    s.max_amount = Decimal(str(f.max_amount)) if f.max_amount is not None else None
    for attr, v in (("date_from", f.date_from), ("date_to", f.date_to)):
        if v:
            try:
                setattr(s, attr, date.fromisoformat(v))
            except ValueError:
                notes.append(f"Ignored invalid date '{v}'")
    s.search = (f.merchant or f.text_search or None)
    if s.search:
        s.search = s.search[:100]
    return s, notes, unresolved


# ------------------------------------------------------------------ plan repair
# Small local models often return plausible-looking but wrong plans (an invented bank filter, a date range
# around "today" when the statements are from another year, "compare" for a simple total). The plan is
# therefore checked against the question text and the data: every filter must be traceable to words in the
# question, dates are only kept when the question mentions a period, and relative periods are anchored on
# the latest transaction date. Each correction is reported to the user as a note.

_TIME_WORDS = re.compile(r"(?i)\b(19|20)\d{2}\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b|"
                         r"\b(last|this|past|previous|recent|current|latest|week|weeks|month|months|year|years|quarter|today|"
                         r"yesterday|since|between|till|until|ytd|fy)\b")
_DEBIT_WORDS = re.compile(r"(?i)\b(spend|spent|spending|paid|pay|payments?|expenses?|bought|purchases?|withdraw\w*|debits?|outgoing|cost)\b")
_CREDIT_WORDS = re.compile(r"(?i)\b(received|receive|income|earned|earn|earnings|salary|credited|credits?|deposits?|incoming|refunds?)\b")
_STOP = {"and", "the", "bank", "of", "india", "ltd", "limited", "other", "others", "misc", "miscellaneous", "uncategorized"}
_DIM_WORDS = {"bank": "bank", "banks": "bank", "account": "account", "accounts": "account", "person": "person", "people": "person",
              "persons": "person", "member": "person", "category": "category", "categories": "category", "subcategory": "subcategory",
              "merchant": "merchant", "merchants": "merchant", "month": "month", "months": "month", "monthly": "month",
              "channel": "payment_channel", "channels": "payment_channel", "mode": "payment_channel"}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _mentioned(value: str | None, question: str) -> bool:
    """True when the value can be traced to the question (a distinctive word of it appears, or a close fuzzy match)."""
    if not value:
        return False
    q = question.lower()
    toks = [t for t in re.findall(r"[a-z0-9]+", value.lower()) if len(t) >= 3 and t not in _STOP]
    if any(t in _words(q) or (len(t) >= 5 and t[:-1] in q) for t in toks):
        return True
    return fuzz.partial_ratio(value.lower(), q) >= 90


def _detect(names: list[str], question: str) -> str | None:
    """The known name whose distinctive words occur in the question (most matching words wins)."""
    qw = _words(question)
    best, score = None, 0
    for n in names:
        toks = [t for t in re.findall(r"[a-z0-9]+", n.lower()) if len(t) >= 3 and t not in _STOP]
        hits = sum(1 for t in toks if t in qw or (t.endswith("s") and t[:-1] in qw) or (t + "s") in qw)
        if hits > score:
            best, score = n, hits
    return best


def _month_bounds(d: date) -> tuple[date, date]:
    start = d.replace(day=1)
    nxt = (start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1))
    return start, date.fromordinal(nxt.toordinal() - 1)


def data_period(db: Session, ws) -> tuple[date | None, date | None]:
    from app.models import Transaction
    return db.execute(select(func.min(Transaction.transaction_date), func.max(Transaction.transaction_date))
                      .where(Transaction.workspace_id == ws, Transaction.case_id == current_case(db))).one()


def repair_plan(db: Session, ws, question: str, plan: QueryPlan) -> tuple[QueryPlan, list[str]]:
    q = question.lower()
    qw = _words(q)
    notes: list[str] = []
    f = plan.filters
    known = known_entities(db, ws)
    subcats = list(db.scalars(select(Subcategory.subcategory_name).join(Category, Category.category_id == Subcategory.category_id)
                              .where(Category.workspace_id == ws, Category.is_active.is_(True))))

    # 1. entity filters must come from the question
    for attr in ("person_name", "bank_name", "category", "subcategory", "merchant", "text_search"):
        v = getattr(f, attr)
        if v and not _mentioned(v, question):
            setattr(f, attr, None)
    if f.account_hint and not re.search(re.escape(re.sub(r"\D", "", f.account_hint)[-4:] or "@@"), q):
        f.account_hint = None
    if f.min_amount is not None and not re.search(r"\d", q):
        f.min_amount = None
    if f.max_amount is not None and not re.search(r"\d", q):
        f.max_amount = None
    # ...and names the model missed are filled in from the known lists
    f.person_name = f.person_name or _detect(known["persons"], question)
    f.bank_name = f.bank_name or _detect(known["banks"], question)
    if not f.category and not f.subcategory:
        f.category = _detect(known["categories"], question)
        if not f.category:
            f.subcategory = _detect(subcats, question)

    # 2. direction from the wording
    debit_kw, credit_kw = bool(_DEBIT_WORDS.search(q)), bool(_CREDIT_WORDS.search(q))
    if debit_kw != credit_kw:
        f.direction = "debit" if debit_kw else "credit"
    elif f.direction and not (debit_kw or credit_kw):
        f.direction = None

    # 3. intent and grouping from the wording
    dim = None
    m = re.search(r"(?:by|per|each|across|between|wise|for every)\s+(\w+)|(\w+)[- ]wise", q)
    if m:
        dim = _DIM_WORDS.get(m.group(1) or m.group(2))
    top = re.search(r"\btop\s*(\d+)?", q)
    if top and ("merchant" in q or "payee" in q or "shop" in q or "vendor" in q):
        plan.intent = "top_merchants"
    elif re.search(r"\b(unusual|anomal\w*|suspicious|odd|strange|outlier\w*)\b", q):
        plan.intent = "unusual_spending"
    elif dim:
        plan.intent = "compare" if re.search(r"\bcompare|comparison|versus|vs\b", q) else "breakdown"
        plan.group_by = dim if dim in ("category", "subcategory", "merchant", "month", "account", "bank", "person", "payment_channel") else None
        plan.compare_by = dim if dim in ("account", "bank", "person", "category", "month") else None
        if plan.intent == "compare" and plan.compare_by is None:
            plan.intent = "breakdown"
        if plan.compare_by == "bank" or plan.group_by == "bank":
            f.bank_name = None if not _mentioned(f.bank_name, question.replace("bank", "")) else f.bank_name
    elif re.search(r"\b(monthly|month by month|every month|each month|per month)\b", q):
        plan.intent = "monthly_summary"
    elif re.search(r"\bhow many\b|\bnumber of\b|\bcount\b", q):
        plan.intent = "count"
    elif re.search(r"\bhow much\b|\btotal\b|\bsum\b", q):
        plan.intent = "total"
    elif re.search(r"\b(list|show|which|what|find|display)\b.*\b(transactions?|payments?|entries|debits|credits)\b", q):
        plan.intent = "list_transactions"
    elif plan.intent == "compare" and not plan.compare_by:
        plan.intent, plan.group_by = "breakdown", plan.group_by or "category"
    if top and top.group(1):
        plan.limit = min(int(top.group(1)), 200)

    # 4. dates: only when the question names a period; relative periods are anchored on the latest data
    first, last = data_period(db, ws)
    if not _TIME_WORDS.search(q):
        f.date_from = f.date_to = None
    elif last:
        anchor = last
        if re.search(r"\b(last|previous|past)\s+month\b", q) or re.search(r"\bthis\s+month\b|\blatest\s+month\b", q):
            ref = anchor if re.search(r"\bthis|latest\b", q) else anchor
            a, b = _month_bounds(ref)
            f.date_from, f.date_to = a.isoformat(), b.isoformat()
            notes.append(f"'{'this' if 'this' in q else 'last'} month' read as {a:%B %Y}, the latest month in your statements")
        elif re.search(r"\b(this|last|past)\s+year\b", q):
            f.date_from, f.date_to = date(anchor.year, 1, 1).isoformat(), anchor.isoformat()
            notes.append(f"'{re.search(r'(this|last|past) year', q).group(0)}' read as {anchor.year}, the latest year in your statements")
        for attr in ("date_from", "date_to"):
            v = getattr(f, attr)
            if v:
                try:
                    date.fromisoformat(v)
                except ValueError:
                    setattr(f, attr, None)
    if first and (f.date_from or f.date_to):
        lo, hi = f.date_from or first.isoformat(), f.date_to or last.isoformat()
        if hi < first.isoformat() or lo > last.isoformat():
            notes.append(f"Your statements cover {first:%d %b %Y} – {last:%d %b %Y}; the requested period has no data")
    plan.filters = f
    applied = {k: v for k, v in f.model_dump().items() if v not in (None, "")}
    if applied:
        notes.append("Filters used: " + ", ".join(f"{k.replace('_', ' ')} = {v}" for k, v in applied.items()))
    return plan, notes


GROUP_COLS = {"category": "category_name", "subcategory": "subcategory_name", "payment_channel": "payment_channel"}


def execute_plan(db: Session, ws, plan: QueryPlan, s: Scope) -> dict:
    b = base_query(ws, s).subquery()
    limit = min(plan.limit or 20, 200)
    intent = plan.intent
    if intent in ("total", "count"):
        rows = db.execute(select(b.c.currency, func.count().label("count"),
                                 func.coalesce(func.sum(b.c.debit_amount), 0).label("debits"),
                                 func.coalesce(func.sum(b.c.credit_amount), 0).label("credits"))
                          .group_by(b.c.currency)).mappings().all()
        return {"kind": "totals", "columns": ["currency", "count", "debits", "credits"],
                "rows": [{"currency": r["currency"] or "N/A", "count": r["count"], "debits": money(r["debits"], r["currency"]),
                          "credits": money(r["credits"], r["currency"])} for r in rows]}
    if intent == "list_transactions" or intent == "unusual_spending":
        q = select(b)
        if intent == "unusual_spending":
            stats = select(b.c.category_id, func.avg(b.c.amount).label("mu"), func.stddev_samp(b.c.amount).label("sd"),
                           func.count().label("n")).where(b.c.transaction_type == "debit").group_by(b.c.category_id).subquery()
            q = (select(b, ((b.c.amount - stats.c.mu) / func.nullif(stats.c.sd, 0)).label("z"))
                 .join(stats, stats.c.category_id.is_not_distinct_from(b.c.category_id))
                 .where(b.c.transaction_type == "debit", stats.c.n >= 5, b.c.amount > stats.c.mu + 2.5 * stats.c.sd))
            q = q.order_by(literal_column("z").desc())
        else:
            order = {"amount_desc": b.c.amount.desc(), "amount_asc": b.c.amount.asc(), "date_asc": b.c.transaction_date.asc()}
            q = q.order_by(order.get(plan.sort or "date_desc", b.c.transaction_date.desc()))
        rows = db.execute(q.limit(limit)).mappings().all()
        total = db.scalar(select(func.count()).select_from(b))
        return {"kind": "transactions", "total_matching": total if intent == "list_transactions" else len(rows),
                "columns": ["date", "description", "direction", "amount", "category", "reference", "transaction_id"],
                "rows": [{"date": str(r["transaction_date"]), "description": r["description"][:160], "direction": r["transaction_type"],
                          "amount": money(r["amount"], r["currency"]), "category": r["category_name"] or "Not categorised",
                          "reference": r["reference_number"], "transaction_id": str(r["transaction_id"])} for r in rows]}
    if intent == "monthly_summary":
        data = analytics.charts(db, ws, s, None)
        return {"kind": "monthly", "currency": data.get("currency"), "columns": ["month", "income", "expenses", "credits", "debits"],
                "rows": [{"month": m["month"], "income": money(m["income"], data["currency"]), "expenses": money(m["expenses"], data["currency"]),
                          "credits": money(m["total_credits"], data["currency"]), "debits": money(m["total_debits"], data["currency"])}
                         for m in data.get("monthly", [])]}
    if intent == "top_merchants":
        merchant = func.coalesce(b.c.merchant_name, b.c.counterparty_name)
        rows = db.execute(select(merchant.label("merchant"), b.c.currency, func.sum(b.c.amount).label("amount"), func.count().label("count"))
                          .where(merchant.is_not(None), b.c.transaction_type == (s.direction or "debit"))
                          .group_by(merchant, b.c.currency).order_by(func.sum(b.c.amount).desc()).limit(min(limit, 20))).mappings().all()
        return {"kind": "group", "columns": ["merchant", "amount", "count"],
                "rows": [{"merchant": r["merchant"], "amount": money(r["amount"], r["currency"]), "count": r["count"]} for r in rows]}
    # breakdown / compare
    dim = plan.compare_by if intent == "compare" else (plan.group_by or "category")
    if dim in ("account", "bank", "person"):
        from app.models import AccountHolder
        if dim == "person":
            label = PersonalInformation.full_name
            q = (select(label.label("group"), b.c.currency, *_sums(b)).select_from(b)
                 .join(AccountHolder, and_(AccountHolder.account_id == b.c.account_id, AccountHolder.verification_status != "rejected"))
                 .join(PersonalInformation, PersonalInformation.person_id == AccountHolder.person_id))
        else:
            label = Bank.bank_name if dim == "bank" else func.concat(Bank.bank_name, " XXXX", BankAccount.account_last4)
            q = (select(label.label("group"), b.c.currency, *_sums(b)).select_from(b)
                 .join(BankAccount, BankAccount.account_id == b.c.account_id).join(Bank, Bank.bank_id == BankAccount.bank_id))
        q = q.group_by(label, b.c.currency)
    elif dim == "month":
        label = func.to_char(b.c.transaction_date, "YYYY-MM")
        q = select(label.label("group"), b.c.currency, *_sums(b)).group_by(label, b.c.currency).order_by(label)
    elif dim == "merchant":
        label = func.coalesce(b.c.merchant_name, b.c.counterparty_name, "(unknown)")
        q = select(label.label("group"), b.c.currency, *_sums(b)).group_by(label, b.c.currency)
    else:
        col = getattr(b.c, GROUP_COLS.get(dim, "category_name"))
        label = func.coalesce(col, "(none)")
        q = select(label.label("group"), b.c.currency, *_sums(b)).group_by(label, b.c.currency)
    if dim != "month":
        q = q.order_by(literal_column("debits").desc())
    rows = db.execute(q.limit(50)).mappings().all()
    return {"kind": "group", "group_by": dim, "columns": ["group", "debits", "credits", "count"],
            "rows": [{"group": r["group"], "debits": money(r["debits"], r["currency"]), "credits": money(r["credits"], r["currency"]),
                      "count": r["count"]} for r in rows]}


def _sums(b):
    return (func.coalesce(func.sum(b.c.debit_amount), 0).label("debits"), func.coalesce(func.sum(b.c.credit_amount), 0).label("credits"),
            func.count().label("count"))


def _fallback_text(result: dict, notes: list[str]) -> str:
    """Plain summary built only from the result rows (used when the model's text is missing or contradicts the data)."""
    rows = result.get("rows") or []
    if not rows:
        return "No matching transactions were found." + (" " + notes[0] if notes else "")
    kind = result.get("kind")
    if kind == "totals":
        return " ".join(f"{r['count']} transaction(s) in {r['currency']}: debits {r['debits']}, credits {r['credits']}." for r in rows)
    if kind == "transactions":
        return f"Found {result.get('total_matching', len(rows))} matching transaction(s); they are listed below."
    if kind == "monthly":
        return f"Monthly summary for {len(rows)} month(s) is shown below."
    first_col = result["columns"][0]
    top = ", ".join(f"{r[first_col]} ({r.get('debits') or r.get('amount')})" for r in rows[:3])
    return f"{len(rows)} group(s) found. Largest: {top}. Full figures are in the table below."


_NO_RESULT = re.compile(r"(?i)\bno (matching )?(transactions?|results?|data|records?)\b.*\b(found|available|match)|\bnothing (was )?found")


def _consistent(answer: str, result: dict) -> bool:
    has_rows = bool(result.get("rows"))
    return not (has_rows and _NO_RESULT.search(answer))


def ask(db: Session, pm, ws, question: str) -> dict:
    question = question.strip()[:1000]
    try:
        first, last = data_period(db, ws)
        plan = pm.run("question_planning", {
            "question": question, "today": date.today().isoformat(),
            "data_period": {"first": first, "last": last} if first and last else None,
            "known_entities": known_entities(db, ws)}).data
    except LLMError as exc:
        return {"answer": f"The local AI model is unavailable ({exc.code}). Use the dashboards or try again later.",
                "plan": None, "result": None, "key_points": [], "notes": []}
    if plan.intent == "unsupported":
        return {"answer": "I can only answer questions about the uploaded bank statement data.", "plan": plan.model_dump(),
                "result": None, "key_points": [], "notes": []}
    plan, repair_notes = repair_plan(db, ws, question, plan)
    scope, notes, unresolved = resolve_scope(db, ws, plan)
    notes = repair_notes + notes
    result = {"kind": "none", "columns": [], "rows": []} if unresolved else execute_plan(db, ws, plan, scope)
    explained = None
    try:
        explained = pm.run("answer_explanation", {"question": question, "plan": plan.model_dump(),
                                                  "result": {**result, "rows": result["rows"][:30], "notes": notes}}).data
    except LLMError:
        pass
    if explained and not _consistent(explained.answer, result):
        explained = None  # the model's wording contradicts the data: show the data-derived summary instead
    return {"answer": explained.answer if explained else _fallback_text(result, notes),
            "key_points": explained.key_points if explained else [], "plan": plan.model_dump(), "result": result, "notes": notes,
            "scope": {k: str(v) for k, v in scope.as_dict().items()}}
