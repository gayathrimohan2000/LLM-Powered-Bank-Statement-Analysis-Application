"""TEST-ONLY deterministic stand-in for the local LLM.

It implements the same `structured()` contract as OllamaClient so the full pipeline (parsers,
grounding validators, entity resolution, dedupe, classification validation, analytics) can be
tested reproducibly without a model. Its heuristics are NOT used by the application.
Behaviours can be overridden per test (e.g. to emit hallucinations or invalid output).
"""
import json
import re
from typing import Callable

from app.services.llm.client import LLMInvalidResponse, LLMResult
from app.services.llm.schemas import (
    ClassificationBatch, ColumnMapping, Explanation, InsightNarrative, PersonMatchJudgement, QueryPlan, StatementMetadata,
    TransferBatch, TxnChunkResult,
)

CATEGORY_HINTS = [
    ("salary|payroll", "Salary", "Monthly Salary"), ("school|college|tuition", "Education", "School Fees"),
    ("dmart|bigbasket|reliance fresh|supermart", "Grocery", "Supermarket"), ("swiggy|zomato|starbucks", "Food & Dining", "Food Delivery"),
    ("atm", "Cash Withdrawal", "ATM"), ("cash deposit", "Cash Deposit", "Branch Deposit"),
    ("bescom|electricity|jio|recharge", "Utilities", "Electricity"), ("own a/c|from sbi a/c|self", "Personal Transfers", "Self Transfer"),
    ("emi|home loan", "Loan & EMI", "Home Loan"), ("netflix", "Entertainment", "Streaming Subscriptions"),
    ("uber|petrol|fuel", "Transportation", "Cab & Ride Hailing"), ("sms alert|charges", "Bank Charges", "Service Charges"),
    ("apollo hosp", "Healthcare", "Hospital"), ("pharmacy", "Healthcare", "Pharmacy"), ("amazon|flipkart order od", "Shopping", "Online Shopping"),
    ("refund", "Refunds", "Purchase Refund"), ("zerodha|sip|interest paid", "Investments", "Mutual Funds & SIP"),
    ("lic of india|premium", "Insurance", "Life Insurance"), ("income tax|challan", "Government & Tax", "Income Tax"),
    ("rent", "Housing & Rent", "Rent"), ("irctc|delta air|makemytrip", "Travel", "Train"), ("donation|foundation|akshaya patra", "Donations", "Charity"),
]


class FakeLLM:
    def __init__(self, cfg=None):
        self.cfg = cfg
        self.calls: list[str] = []
        self.overrides: dict[type, Callable] = {}

    model = "fake-llm"

    def list_models(self):
        return [{"name": "fake-llm", "size": 1024 * 1024 * 100, "digest": "abc123def456", "details": {"parameter_size": "0B"}}]

    def running(self):
        return [{"name": "fake-llm", "size": 1024 * 1024 * 100}]

    def structured(self, system: str, user: str, schema):
        self.calls.append(schema.__name__)
        data_text = user[user.find("<data>") + 6:user.rfind("</data>")] if "<data>" in user else ""
        fn = self.overrides.get(schema) or getattr(self, f"_{schema.__name__}")
        out = fn(user, data_text)
        if isinstance(out, Exception):
            raise out
        return LLMResult(data=out if isinstance(out, schema) else schema.model_validate(out), model="fake-llm",
                         model_version="test", duration_ms=1, attempts=1)

    # ------------------------------------------------------------ structure
    def _ColumnMapping(self, user, data):
        blocks = re.findall(r"<data>\n(.*?)\n</data>", user, re.S)
        rows = json.loads(blocks[0])
        header = None
        for r in rows:
            cells = [c for c in r["cells"]]
            if sum(1 for c in cells if c) >= 3 and any(re.search(r"date", c, re.I) for c in cells):
                header = r
                break
        if header is None:
            return ColumnMapping(is_transaction_table=False)
        h = header["cells"]

        def find(pattern, exclude=None):
            for c in h:
                if c and re.search(pattern, c, re.I) and not (exclude and re.search(exclude, c, re.I)):
                    return c
            return None
        date_col = find(r"txn date|post|^date$|txndate|postdate|posting") or find(r"date", r"value")
        amount = find(r"^amount|^amt$|amount \(")
        debit, credit = find(r"withdraw|debit"), find(r"deposit|credit")
        direction = find(r"drcr|^type$")
        return ColumnMapping(
            is_transaction_table=True, header_row_number=header["row"], date_column=date_col,
            value_date_column=find(r"value date"), description_columns=[c for c in [find(r"narration|description|particulars|details|remarks")] if c],
            debit_column=None if amount else debit, credit_column=None if amount else credit, amount_column=amount,
            direction_column=direction, amount_sign_convention=("indicator_column" if direction else "negative_is_debit") if amount else "separate_columns",
            balance_column=find(r"balance|^bal$|runningbalance"), reference_column=find(r"ref|chq"),
            currency="USD" if any("USD" in c for c in h) else None)

    # ------------------------------------------------------------ metadata
    def _StatementMetadata(self, user, data):
        lines = json.loads(data)
        text = "\n".join(lines)

        def grab(pattern):
            m = re.search(pattern, text, re.I | re.M)
            return m.group(1).strip() if m else None
        holders = []
        for m in re.finditer(r"(?:Holder\[\d\]\.Name|Holder\.Name): (.+)", text):
            pan = re.search(rf"{re.escape(m.group(0).split('.Name')[0])}\.PAN: (\w+)", text)
            holders.append({"full_name": m.group(1).strip(), "pan_number": pan.group(1) if pan else None})
        if not holders:
            name = grab(r"(?:Account Name|Customer Name|Account Holder|^Name|customer\.name)\s*[:|,]?\s*\|?\s*(?:Mr\. )?([A-Za-z][A-Za-z .]+?)(?:\s{2,}|\s*$|\s+Customer ID)")
            if name:
                holders.append({"full_name": name, "pan_number": grab(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b"),
                                "date_of_birth": grab(r"Date of Birth\s*\|?\s*([\d-]+)"), "email": grab(r"([\w.]+@[\w.]+)")})
        bank = grab(r"\bbank: (.+)") or grab(r"^([^:|\n]*?(?:Bank|BANK)[^|:\n]*?)(?:\s+-|\s*$|\s*\|)") or grab(r"(Citibank N\.A\.)")
        return StatementMetadata(
            holders=holders,
            account={"bank_name": bank, "account_number": grab(r"(?:Account No|A/c No|Account Number|account\.number|Account\.Number|number)\s*[:|]?\s*\|?\s*([0-9X]{6,})"),
                     "ifsc_code": grab(r"\b([A-Z]{4}0[A-Z0-9]{6})\b"), "currency": grab(r"\b(INR|USD)\b"),
                     "account_type": grab(r"(?:Account Type|account\.type|Account\.Type)\s*[:|]?\s*\|?\s*([A-Za-z ]+?)(?:\s{2,}|\s*$|\s*\|)")},
            statement={"opening_balance": grab(r"Opening ?Balance\s*[:|]?\s*\|?\s*([\d,]+\.?\d*)"),
                       "closing_balance": grab(r"Closing ?Balance\s*[:|]?\s*\|?\s*([\d,]+\.?\d*)")})

    # ------------------------------------------------------------ text mode
    def _TxnChunkResult(self, user, data):
        lines = json.loads(re.findall(r"<data>\n(.*?)\n</data>", user, re.S)[-1])
        out, prev_bal = [], None
        for ln in lines:
            t = ln["text"]
            m = re.match(r"^(\d{2} [A-Za-z]{3} \d{4}|\d{2}/\d{2}/\d{4})\s+(.*)$", t)
            amounts = re.findall(r"\d[\d,]*\.\d{2}", t)
            if not m or len(amounts) < 2:
                bal = re.search(r"Opening Balance:\s*([\d,]+\.\d{2})", t)
                if bal:
                    prev_bal = float(bal.group(1).replace(",", ""))
                continue
            desc = m.group(2)[: m.group(2).find(amounts[0])].strip()
            amt, bal = amounts[-2], amounts[-1]
            b = float(bal.replace(",", ""))
            direction = None if prev_bal is None else ("credit" if b > prev_bal else "debit")
            prev_bal = b
            out.append({"line_number": ln["line"], "date": m.group(1), "description": desc, "amount": amt, "direction": direction, "balance": bal})
        return TxnChunkResult(transactions=out)

    # ------------------------------------------------------------ classification
    def _ClassificationBatch(self, user, data):
        txns = json.loads(data)
        results = []
        for t in txns:
            n = t["narration"].lower()
            cat, sub = "Uncategorized", None
            for pat, c, s in CATEGORY_HINTS:
                if re.search(pat, n):
                    cat, sub = c, s
                    break
            merchant = None
            for word in ("DMART", "SWIGGY", "NETFLIX", "UBER", "AMAZON", "APOLLO", "ZOMATO"):
                if word.lower() in n:
                    merchant = word
            results.append({"transaction_id": t["transaction_id"], "category": cat, "subcategory": sub, "merchant": merchant,
                            "payment_channel": "UPI" if "upi" in n else ("ATM" if "atm" in n else None),
                            "confidence": 0.3 if cat == "Uncategorized" else 0.9, "reason": f"Narration indicates {cat}",
                            "needs_review": cat == "Uncategorized"})
        return ClassificationBatch(results=results)

    def _TransferBatch(self, user, data):
        pairs = json.loads(data)
        return TransferBatch(judgements=[{"pair_id": p["pair_id"], "is_own_account_transfer": "ravi kumar" in (p["debit_narration"] + p["credit_narration"]).lower(),
                                          "confidence": 0.9, "reason": "Same holder name on both legs"} for p in pairs])

    def _PersonMatchJudgement(self, user, data):
        return PersonMatchJudgement(verdict="unclear", reason="Only names available")

    def _QueryPlan(self, user, data):
        q = re.search(r'QUESTION: "(.*)"', user).group(1).lower()
        filters = {}
        if "ravi" in q:
            filters["person_name"] = "Ravi Kumar"
        for cat in ("education", "grocery", "salary"):
            if cat in q:
                filters["category"] = cat.title()
        if "spend" in q or "spent" in q:
            filters["direction"] = "debit"
        m = re.search(r"above (?:₹|rs\.? ?)?([\d,]+)", q)
        if m:
            filters["min_amount"] = float(m.group(1).replace(",", ""))
            return QueryPlan(intent="list_transactions", filters=filters)
        if "show" in q:
            return QueryPlan(intent="list_transactions", filters=filters)
        if "which category" in q:
            return QueryPlan(intent="breakdown", group_by="category", filters={"direction": "debit"})
        if "poem" in q:
            return QueryPlan(intent="unsupported")
        return QueryPlan(intent="total", filters=filters)

    def _Explanation(self, user, data):
        return Explanation(answer="Explained from RESULT only.", key_points=[])

    def _InsightNarrative(self, user, data):
        return InsightNarrative(headline="Spending summary", insights=[{"title": "Top category", "detail": "See facts", "severity": "info"}])


def invalid_output(*_):
    return LLMInvalidResponse("LLM returned invalid output after 3 attempts")
