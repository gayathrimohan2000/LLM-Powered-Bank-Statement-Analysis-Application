"""Deterministic value parsing and application of the LLM's column mapping.

Nothing here invents values: a cell that cannot be parsed yields None and an error entry.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from rapidfuzz import fuzz

from app.services.extraction.document import Row, Segment

EMPTY = {"", "-", "--", "nan", "none", "null", "n/a", "na", "nil"}

# ------------------------------------------------------------------ amounts

_DR = re.compile(r"(?:\s|^|\d)(dr|debit|d)\.?\s*$", re.I)
_CR = re.compile(r"(?:\s|^|\d)(cr|credit|c)\.?\s*$", re.I)
_EURO = re.compile(r"^\d{1,3}(\.\d{3})+,\d{1,2}$")


@dataclass
class ParsedAmount:
    value: Decimal
    negative: bool
    indicator: str | None  # 'dr' | 'cr' | None


def parse_amount(raw) -> ParsedAmount | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if s.lower() in EMPTY:
        return None
    indicator = None
    if _DR.search(s):
        indicator = "dr"
        s = _DR.sub(lambda m: m.group(0)[: m.start(1) - m.start(0)], s)
    elif _CR.search(s):
        indicator = "cr"
        s = _CR.sub(lambda m: m.group(0)[: m.start(1) - m.start(0)], s)
    s = s.strip()
    negative = s.startswith("-") or s.endswith("-") or (s.startswith("(") and s.endswith(")")) or s.startswith("−")
    core = re.sub(r"[^\d.,]", "", s)
    if not core or not re.search(r"\d", core):
        return None
    if _EURO.match(core):
        core = core.replace(".", "").replace(",", ".")
    else:
        core = core.replace(",", "")
    if core.count(".") > 1:
        return None
    try:
        value = Decimal(core)
    except InvalidOperation:
        return None
    return ParsedAmount(value=value, negative=negative, indicator=indicator)


def signed_balance(raw) -> Decimal | None:
    p = parse_amount(raw)
    if p is None:
        return None
    return -p.value if (p.negative or p.indicator == "dr") else p.value


# ------------------------------------------------------------------ dates

COMMON_FORMATS = [
    "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y", "%d %b %Y", "%d-%b-%Y", "%d-%b-%y",
    "%d %b %y", "%d %B %Y", "%d-%B-%Y", "%d%b%Y", "%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%b %d, %Y", "%B %d, %Y",
    "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y",
]
_HINT_TOKENS = [("YYYY", "%Y"), ("MMMM", "%B"), ("MMM", "%b"), ("Mon", "%b"), ("YY", "%y"), ("MM", "%m"), ("DD", "%d"),
                ("dd", "%d"), ("yyyy", "%Y"), ("yy", "%y"), ("mm", "%m")]


# Models often describe a format by example ("DD-Mar-YYYY", "DD MMM YYYY"); a literal month name must become a month
# directive, otherwise strptime matches it as fixed text and silently defaults every date to January.
_MONTH_WORDS = re.compile(r"\b(?:(january|february|march|april|may|june|july|august|september|october|november|december)"
                          r"|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b", re.I)


def _complete_format(fmt: str) -> bool:
    """A usable date format reads a day, a month and a year; anything less would invent the missing part."""
    return "%d" in fmt and any(m in fmt for m in ("%m", "%b", "%B")) and any(y in fmt for y in ("%Y", "%y"))


def hint_to_strptime(hint: str | None) -> str | None:
    if not hint:
        return None
    if "%" in hint:
        return hint if _complete_format(hint) else None
    out = _MONTH_WORDS.sub(lambda m: "%B" if m.group(1) else "%b", hint)
    for token, repl in _HINT_TOKENS:
        out = out.replace(token, repl)
    return out if "%" in out and _complete_format(out) else None


def _clean_date(s: str) -> str:
    s = s.strip().replace("  ", " ")
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s)
    if re.match(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", s):
        s = s[:10]
    return s


def _try(s: str, fmt: str) -> date | None:
    try:
        d = datetime.strptime(s, fmt).date()
    except ValueError:
        return None
    return d if 1990 <= d.year <= 2100 else None


def choose_date_format(values: list[str], hint: str | None) -> str | None:
    """Pick the format that parses the most values; the hint wins ties (resolves DD/MM vs MM/DD)."""
    vals = [_clean_date(v) for v in values if v and v.strip().lower() not in EMPTY][:300]
    if not vals:
        return hint_to_strptime(hint)
    candidates = []
    h = hint_to_strptime(hint)
    if h:
        candidates.append(h)
    candidates += [f for f in COMMON_FORMATS if f != h]
    best, best_score = None, 0
    for fmt in candidates:
        score = sum(1 for v in vals if _try(v, fmt))
        if score > best_score:
            best, best_score = fmt, score
    return best


def parse_date(raw, fmt: str | None = None) -> date | None:
    if raw is None:
        return None
    s = _clean_date(str(raw))
    if not s or s.lower() in EMPTY:
        return None
    if fmt:
        d = _try(s, fmt)
        if d:
            return d
    if re.fullmatch(r"\d{5}(\.0+)?", s):  # Excel serial date
        n = int(float(s))
        if 30000 <= n <= 60000:
            return date(1899, 12, 30) + timedelta(days=n)
    for f in COMMON_FORMATS:
        d = _try(s, f)
        if d:
            return d
    return None


# ------------------------------------------------------------------ text grounding

def norm_text(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def norm_digits(s: str | None) -> str:
    return re.sub(r"[^0-9a-z]", "", (s or "").lower())


def appears_in(value: str | None, source: str, *, compact: bool = False) -> bool:
    """True if the LLM-provided value is literally present in the source text."""
    if not value:
        return False
    if compact:
        return norm_digits(value) != "" and norm_digits(value) in norm_digits(source)
    return norm_text(value) in norm_text(source)


def amount_appears(value: str | None, source: str) -> bool:
    if not value:
        return False
    p = parse_amount(value)
    if p is None:
        return False
    src = source.replace(",", "")
    for m in re.finditer(r"\d+(?:\.\d+)?", src):
        try:
            if Decimal(m.group(0)) == p.value:
                return True
        except InvalidOperation:
            continue
    return False


# ------------------------------------------------------------------ mapping application

def _norm_header(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


@dataclass
class MappingResult:
    transactions: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    header: list[str] = field(default_factory=list)


class MappingError(Exception):
    pass


def resolve_header(rows: list[Row], header_row_number: int | None, wanted: list[str]) -> int:
    """Return the index (in rows) of the header row."""
    wanted_n = [_norm_header(w) for w in wanted if w]
    if header_row_number is not None:
        for i, r in enumerate(rows):
            if r.row_number == header_row_number:
                hn = {_norm_header(c) for c in r.cells}
                if not wanted_n or any(w in hn for w in wanted_n):
                    return i
    best_i, best = -1, 0
    for i, r in enumerate(rows[:80]):
        hn = [_norm_header(c) for c in r.cells]
        score = sum(1 for w in wanted_n if w in hn or any(fuzz.ratio(w, h) >= 85 for h in hn if h))
        if score > best:
            best_i, best = i, score
    if best_i < 0:
        raise MappingError("Header row named by the model was not found in the document")
    return best_i


def column_index(header: list[str], name: str | None) -> int | None:
    if not name:
        return None
    target = _norm_header(name)
    hn = [_norm_header(h) for h in header]
    if target in hn:
        return hn.index(target)
    scored = [(fuzz.ratio(target, h), i) for i, h in enumerate(hn) if h]
    if scored:
        score, idx = max(scored)
        if score >= 85:
            return idx
    return None


DEBIT_WORDS = ("dr", "debit", "withdraw", "wdl", "out", "paid")
CREDIT_WORDS = ("cr", "credit", "deposit", "dep", "in", "received")


def _direction_word(s: str) -> str | None:
    t = norm_text(s).strip(". ")
    if not t:
        return None
    if t in DEBIT_WORDS or t.startswith(("debit", "withdraw")):
        return "debit"
    if t in CREDIT_WORDS or t.startswith(("credit", "deposit")):
        return "credit"
    return None


def apply_mapping(segment: Segment, mapping: dict, default_currency: str | None) -> MappingResult:
    rows = segment.rows
    res = MappingResult()
    wanted = [mapping.get("date_column"), *(mapping.get("description_columns") or []), mapping.get("debit_column"),
              mapping.get("credit_column"), mapping.get("amount_column"), mapping.get("balance_column")]
    hidx = 0 if segment.header_known else resolve_header(rows, mapping.get("header_row_number"), [w for w in wanted if w])
    header = rows[hidx].cells
    res.header = header
    idx = {k: column_index(header, mapping.get(k)) for k in (
        "date_column", "value_date_column", "debit_column", "credit_column", "amount_column", "direction_column",
        "balance_column", "reference_column", "currency_column")}
    desc_idx = [i for i in (column_index(header, c) for c in (mapping.get("description_columns") or [])) if i is not None]
    if idx["date_column"] is None:
        raise MappingError(f"Date column '{mapping.get('date_column')}' not found in header {header}")
    if not desc_idx:
        raise MappingError("No description/narration column could be resolved")
    if idx["amount_column"] is None and idx["debit_column"] is None and idx["credit_column"] is None:
        raise MappingError("No amount, debit or credit column could be resolved")

    data_rows = rows[hidx + 1:]
    def cell(r: Row, i: int | None) -> str:
        return r.cells[i] if i is not None and i < len(r.cells) else ""

    fmt = choose_date_format([cell(r, idx["date_column"]) for r in data_rows], mapping.get("date_format"))
    header_norm = [_norm_header(h) for h in header]
    convention = mapping.get("amount_sign_convention")
    order = 0
    for r in data_rows:
        if [_norm_header(c) for c in r.cells[: len(header_norm)]] == header_norm:
            continue  # header repeated on a new page
        raw_date = cell(r, idx["date_column"])
        desc = " ".join(cell(r, i) for i in desc_idx if cell(r, i)).strip()
        debit_raw, credit_raw = cell(r, idx["debit_column"]), cell(r, idx["credit_column"])
        amount_raw = cell(r, idx["amount_column"])
        has_amount = any(parse_amount(x) is not None for x in (debit_raw, credit_raw, amount_raw))
        tdate = parse_date(raw_date, fmt)
        original = {(header[i] if i < len(header) and header[i] else f"col_{i}"): v for i, v in enumerate(r.cells) if v}

        if tdate is None:
            if not raw_date.strip() and not has_amount and desc and res.transactions:
                prev = res.transactions[-1]
                if r.page_number == prev["page_number"] or r.page_number is None:
                    prev["description"] = f"{prev['description']} {desc}".strip()
                    prev["original_record"].setdefault("_continuation", []).append(desc)
                    continue
            if has_amount and raw_date.strip():
                res.errors.append({"row_number": r.row_number, "page_number": r.page_number, "error": f"Invalid date '{raw_date}'",
                                   "record": original})
            elif has_amount:
                res.errors.append({"row_number": r.row_number, "page_number": r.page_number, "error": "Amount without a date",
                                   "record": original})
            else:
                res.skipped.append({"row_number": r.row_number, "reason": "not a transaction row", "record": original})
            continue

        debit = credit = None
        direction = None
        dsrc = "explicit"
        if idx["amount_column"] is not None and parse_amount(amount_raw) is not None and not (
                parse_amount(debit_raw) or parse_amount(credit_raw)):
            p = parse_amount(amount_raw)
            if idx["direction_column"] is not None:
                direction = _direction_word(cell(r, idx["direction_column"]))
            if direction is None and p.indicator:
                direction = "debit" if p.indicator == "dr" else "credit"
            if direction is None:
                dsrc = "sign"
                if convention == "positive_is_debit":
                    direction = "credit" if p.negative else "debit"
                else:
                    direction = "debit" if p.negative else "credit"
            if direction == "debit":
                debit = p.value
            else:
                credit = p.value
        else:
            pd_, pc_ = parse_amount(debit_raw), parse_amount(credit_raw)
            if pd_ and pc_ and pd_.value != 0 and pc_.value != 0:
                res.errors.append({"row_number": r.row_number, "page_number": r.page_number,
                                   "error": "Both debit and credit populated", "record": original})
                continue
            if pd_ and pd_.value != 0:
                debit, direction = pd_.value, "debit"
            elif pc_ and pc_.value != 0:
                credit, direction = pc_.value, "credit"
            elif pd_:
                debit, direction = Decimal("0"), "debit"
            elif pc_:
                credit, direction = Decimal("0"), "credit"
        if direction is None:
            res.skipped.append({"row_number": r.row_number, "reason": "no amount", "record": original})
            continue
        if not desc:
            res.errors.append({"row_number": r.row_number, "page_number": r.page_number, "error": "Missing description",
                               "record": original})
            continue
        cur = cell(r, idx["currency_column"]).upper().strip()
        vdate = parse_date(cell(r, idx["value_date_column"]), fmt) if idx["value_date_column"] is not None else None
        bal = signed_balance(cell(r, idx["balance_column"])) if idx["balance_column"] is not None else None
        order += 1
        res.transactions.append({
            "row_number": r.row_number,
            "page_number": r.page_number,
            "source_order": order,
            "transaction_date": tdate.isoformat(),
            "value_date": vdate.isoformat() if vdate else None,
            "description": desc[:2000],
            "debit": str(debit) if debit is not None else None,
            "credit": str(credit) if credit is not None else None,
            "balance": str(bal) if bal is not None else None,
            "currency": cur if re.fullmatch(r"[A-Z]{3}", cur) else default_currency,
            "reference": cell(r, idx["reference_column"]) or None,
            "direction_source": dsrc,
            "original_record": original,
        })
    return res


# ------------------------------------------------------------------ consistency checks

def _amt(t: dict) -> Decimal:
    return Decimal(t["credit"]) if t["credit"] is not None else -Decimal(t["debit"])


def balance_chain_check(txns: list[dict]) -> list[str]:
    """Verify running balances. Where a row's direction was *inferred* (text mode / sign) and the
    balance arithmetic proves the opposite direction exactly, swap direction (amount unchanged)."""
    warnings: list[str] = []
    with_bal = [t for t in txns if t.get("balance") is not None]
    if len(with_bal) < 2:
        return warnings
    # statement may be newest-first
    descending = txns[0]["transaction_date"] > txns[-1]["transaction_date"]
    seq = list(reversed(txns)) if descending else txns
    mismatches = 0
    fixed = 0
    for prev, cur in zip(seq, seq[1:]):
        if prev.get("balance") is None or cur.get("balance") is None:
            continue
        delta = Decimal(cur["balance"]) - Decimal(prev["balance"])
        amt = _amt(cur)
        if abs(delta - amt) <= Decimal("0.01"):
            continue
        if abs(delta + amt) <= Decimal("0.01") and cur.get("direction_source") in ("inferred", "sign"):
            if cur["credit"] is not None:
                cur["debit"], cur["credit"] = cur["credit"], None
            else:
                cur["credit"], cur["debit"] = cur["debit"], None
            cur["direction_corrected"] = True
            fixed += 1
            continue
        mismatches += 1
    if fixed:
        warnings.append(f"{fixed} transaction direction(s) corrected from running-balance arithmetic")
    if mismatches:
        warnings.append(f"{mismatches} running-balance discontinuities (missing rows or extraction errors?)")
    return warnings


def reconcile(opening: Decimal | None, closing: Decimal | None, txns: list[dict]) -> str:
    if opening is None or closing is None or not txns:
        return "unknown"
    total = opening + sum((_amt(t) for t in txns), Decimal("0"))
    return "balanced" if abs(total - closing) <= Decimal("0.05") else "mismatch"
