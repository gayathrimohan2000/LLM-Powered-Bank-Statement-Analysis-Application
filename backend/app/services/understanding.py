"""LLM-driven statement understanding with strict source grounding.

The LLM proposes; this module verifies. A value the model returns survives only if it can be
found in the source text (or, for amounts, as an exact number in the cited line). Rejected
values become warnings and NULLs — never guesses.
"""
import hashlib
import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable

from app.core.crypto import is_masked_account, normalize_account_number, normalize_ifsc, normalize_pan
from app.services.extraction.document import Segment
from app.services.llm.client import LLMInvalidResponse, SchemaViolation
from app.services.llm.schemas import StatementMetadata, StatementStructure
from app.services.normalization import (
    MappingError, _direction_word, amount_appears, appears_in, apply_mapping, balance_chain_check, choose_date_format, column_index,
    norm_text, parse_amount, parse_date, signed_balance,
)

log = logging.getLogger(__name__)

CURRENCY_SYMBOLS = {"₹": "INR", "rs.": "INR", "inr": "INR", "$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR", "£": "GBP",
                    "gbp": "GBP", "aed": "AED", "sgd": "SGD"}
STOP = {"bank", "of", "the", "ltd", "limited", "co", "and", "&", "india", "pvt"}


@dataclass
class SegmentResult:
    index: int
    label: str
    mode: str
    status: str = "extracted"  # extracted | needs_review | failed | not_transactions
    structure: dict | None = None
    entities: dict = field(default_factory=dict)
    statement_info: dict = field(default_factory=dict)
    transactions: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failure: str | None = None
    llm_calls: int = 0
    provenance: dict = field(default_factory=dict)  # prompt_id -> "prompt_id@version" actually used

    def track(self, run) -> None:
        if run.called_llm:
            self.llm_calls += 1
            self.provenance[run.prompt_id] = run.tag
            self.provenance["model"], self.provenance["model_version"] = run.model, run.model_version


def _trim(cells: list[str], limit: int = 60) -> list[str]:
    cells = list(cells)
    while cells and not cells[-1]:
        cells.pop()
    return [c[:limit] for c in cells]


def _row_payload(rows, limit_cells: int = 60):
    return [{"row": r.row_number, "cells": _trim(r.cells, limit_cells)} for r in rows]


def validate_structure(st: StatementStructure, numbered: dict[int, str]) -> tuple[dict, list[str]]:
    """Grounds the structure answer: the header row must exist; headings must appear in it."""
    warns = []
    out = st.model_dump()
    if st.header_row_number is not None and st.header_row_number not in numbered:
        warns.append(f"Ignored header row {st.header_row_number}: not in the document")
        out["header_row_number"] = None
    header_text = norm_text(numbered.get(out["header_row_number"], "")) if out["header_row_number"] is not None else ""
    out["column_headers"] = [h for h in st.column_headers if h.strip() and norm_text(h) in header_text]
    if st.currency and not _detect_currency(st.currency, "\n".join(numbered.values())):
        out["currency"] = None
    return out, warns


# ------------------------------------------------------------------ metadata grounding

def _tokens_grounded(value: str, source: str, ratio: float = 0.8) -> bool:
    toks = [t for t in re.findall(r"[a-z0-9]+", value.lower()) if len(t) > 1]
    if not toks:
        return False
    src = norm_text(source)
    return sum(1 for t in toks if t in src) / len(toks) >= ratio


def _bank_grounded(name: str, source: str) -> bool:
    toks = [t for t in re.findall(r"[a-z]+", name.lower()) if t not in STOP]
    src = norm_text(source)
    if toks and all(t in src for t in toks):
        return True
    acronym = "".join(w[0] for w in re.findall(r"[A-Za-z]+", name) if w.lower() not in {"of", "the", "and"}).lower()
    return len(acronym) >= 3 and re.search(rf"\b{re.escape(acronym)}\b", src) is not None


def _detect_currency(candidate: str | None, source: str) -> str | None:
    src = source.lower()
    if candidate and re.fullmatch(r"[A-Za-z]{3}", candidate.strip()):
        c = candidate.strip().upper()
        if c.lower() in src or any(v == c and k in src for k, v in CURRENCY_SYMBOLS.items()):
            return c
    return None


def validate_metadata(meta: StatementMetadata, source: str, mapping_currency: str | None) -> tuple[dict, dict, list[str]]:
    warns: list[str] = []

    def keep(label: str, value, ok: bool):
        if value in (None, ""):
            return None
        if not ok:
            warns.append(f"Ignored {label}: value not found in the document")
            return None
        return value

    holders = []
    for h in meta.holders:
        name = keep("holder name", h.full_name, bool(h.full_name) and _tokens_grounded(h.full_name, source, 1.0))
        pan_raw = normalize_pan(h.pan_number)
        pan = keep("PAN", pan_raw, bool(pan_raw) and appears_in(pan_raw, source, compact=True))
        if h.pan_number and not pan_raw:
            warns.append("Ignored PAN: invalid format")
        dob_d = parse_date(h.date_of_birth) if h.date_of_birth else None
        dob = keep("date of birth", dob_d.isoformat() if dob_d else None, bool(dob_d) and appears_in(h.date_of_birth, source))
        email = keep("email", h.email, bool(h.email) and "@" in (h.email or "") and appears_in(h.email, source))
        mobile = keep("mobile", h.mobile_number, bool(h.mobile_number) and len(re.sub(r"\D", "", h.mobile_number or "")) >= 8
                      and appears_in(h.mobile_number, source, compact=True))
        address = keep("address", h.address, bool(h.address) and _tokens_grounded(h.address, source, 0.8))
        if name or pan:
            holders.append({"full_name": name, "pan_number": pan, "date_of_birth": dob, "email": email,
                            "mobile_number": (mobile or "")[:30] or None, "address": address})

    a = meta.account
    acct_raw = normalize_account_number(a.account_number)
    acct = keep("account number", acct_raw, bool(acct_raw) and appears_in(a.account_number, source, compact=True))
    ifsc_raw = normalize_ifsc(a.ifsc_code)
    account = {
        "bank_name": keep("bank name", a.bank_name, bool(a.bank_name) and _bank_grounded(a.bank_name, source)),
        "account_number": acct,
        "account_masked": is_masked_account(acct) if acct else None,
        "account_type": keep("account type", a.account_type, bool(a.account_type) and _tokens_grounded(a.account_type, source, 1.0)),
        "customer_id": keep("customer id", a.customer_id, bool(a.customer_id) and appears_in(a.customer_id, source, compact=True)),
        "branch_name": keep("branch", a.branch_name, bool(a.branch_name) and _tokens_grounded(a.branch_name, source, 0.8)),
        "ifsc_code": keep("IFSC", ifsc_raw, bool(ifsc_raw) and appears_in(ifsc_raw, source, compact=True)),
        "currency": _detect_currency(a.currency, source) or _detect_currency(mapping_currency, source),
    }
    s = meta.statement
    def gdate(label, v):
        d = parse_date(v) if v else None
        return keep(label, d.isoformat() if d else None, bool(d) and appears_in(v, source))
    def gamount(label, v):
        b = signed_balance(v) if v else None
        return keep(label, str(b) if b is not None else None, b is not None and amount_appears(v, source))
    statement = {
        "start_date": gdate("period start", s.period_start),
        "end_date": gdate("period end", s.period_end),
        "statement_date": gdate("statement date", s.statement_date),
        "opening_balance": gamount("opening balance", s.opening_balance),
        "closing_balance": gamount("closing balance", s.closing_balance),
    }
    return {"holders": holders, "account": account}, statement, warns


# ------------------------------------------------------------------ table mode

_MAPPED_COLUMNS = ("date_column", "value_date_column", "debit_column", "credit_column", "amount_column", "direction_column",
                   "balance_column", "reference_column", "currency_column")


def _column_values(header: list[str], data_rows: list[list[str]], name: str | None) -> list[str] | None:
    i = column_index(header, name) if name else None
    if i is None:
        return None
    return [r[i] for r in data_rows if i < len(r) and r[i].strip()]


def _is_indicator(values: list[str] | None) -> bool:
    return bool(values) and all(_direction_word(v) for v in values)


def _is_amounts(values: list[str] | None) -> bool:
    return bool(values) and all(parse_amount(v) is not None and parse_date(v) is None for v in values)


def repair_mapping(m: dict, header: list[str], data_rows: list[list[str]]) -> tuple[dict, list[str]]:
    """Corrects the few role mix-ups small models make, only where the table's own data proves the right reading. Nothing is
    chosen that the model did not name: the same columns get the roles their values show. Whatever is still wrong after
    this is reported by mapping_problems and sent back to the model; the running-balance checks verify the final result."""
    m, notes = dict(m), []
    vals = {k: _column_values(header, data_rows, m.get(k)) for k in ("debit_column", "credit_column", "amount_column", "direction_column")}
    # 1. A column of Dr/Cr words named as an amount column is the direction indicator.
    for key in ("debit_column", "credit_column", "amount_column"):
        if _is_indicator(vals[key]) and (not m.get("direction_column") or column_index(header, m["direction_column"]) == column_index(header, m[key])):
            notes.append(f"'{m[key]}' holds Dr/Cr words: used as the direction column, not as {key}")
            m["direction_column"], vals["direction_column"], m[key], vals[key] = m[key], vals[key], None, None
    # 2. With a real Dr/Cr column, the single column of amounts the model named is the amount column.
    if _is_indicator(vals["direction_column"]) and not m.get("amount_column"):
        named = [k for k in ("debit_column", "credit_column") if _is_amounts(vals[k])]
        if len(named) == 1 and not any(m.get(k) for k in ("debit_column", "credit_column") if k not in named):
            notes.append(f"'{m[named[0]]}' with Dr/Cr column '{m['direction_column']}': used as the amount column")
            m["amount_column"], m[named[0]] = m[named[0]], None
            m["amount_sign_convention"] = "indicator_column"
    # 3. A lone debit or credit column holding both negative and positive amounts is one signed amount column.
    if not m.get("amount_column") and not _is_indicator(vals["direction_column"]):
        for key, other in (("debit_column", "credit_column"), ("credit_column", "debit_column")):
            amounts = [parse_amount(v) for v in (vals[key] or [])]
            if (m.get(key) and not m.get(other) and amounts and all(amounts)
                    and any(a.negative for a in amounts) and any(not a.negative and a.value != 0 for a in amounts)):
                notes.append(f"'{m[key]}' holds signed amounts: used as the amount column")
                m["amount_column"], m[key] = m[key], None
                if m.get("amount_sign_convention") not in ("negative_is_debit", "positive_is_debit"):
                    m["amount_sign_convention"] = "negative_is_debit"  # rows are re-checked against the running balance
                break
    # 4. Only one of debit/credit named, but dated rows leave it empty: if exactly one unnamed column holds an amount on
    #    precisely those rows (and nowhere else), it is the other side of a debit/credit pair.
    if not m.get("amount_column") and not _is_indicator(vals["direction_column"]):
        for key, other in (("debit_column", "credit_column"), ("credit_column", "debit_column")):
            if not m.get(key) or m.get(other):
                continue
            gaps = _uncovered_rows(m, header, data_rows, key)
            if not gaps:
                continue
            mapped = {column_index(header, m.get(k)) for k in _MAPPED_COLUMNS if m.get(k)}
            mapped |= {column_index(header, c) for c in (m.get("description_columns") or [])}
            fits = []
            for i, h in enumerate(header):
                if not h.strip() or i in mapped:
                    continue
                filled = {n for n, r in enumerate(data_rows) if i < len(r) and r[i].strip()}
                if filled == set(gaps) and all(parse_amount(data_rows[n][i]) is not None and parse_date(data_rows[n][i]) is None
                                               for n in filled):
                    fits.append(h)
            if len(fits) == 1:
                notes.append(f"'{fits[0]}' holds the amounts of exactly the rows '{m[key]}' leaves empty: used as {other}")
                m[other] = fits[0]
                m["amount_sign_convention"] = "separate_columns"
            break
    return m, notes


def _uncovered_rows(m: dict, header: list[str], data_rows: list[list[str]], key: str) -> list[int]:
    """Indexes of data rows that have a valid date but nothing in the `key` money column."""
    d, a = column_index(header, m.get("date_column")), column_index(header, m.get(key))
    if d is None or a is None:
        return []
    return [n for n, r in enumerate(data_rows)
            if d < len(r) and parse_date(r[d]) is not None and not (a < len(r) and parse_amount(r[a]) is not None)
            and any(parse_amount(c) is not None and parse_date(c) is None
                    for j, c in enumerate(r) if j not in (d, a, column_index(header, m.get("balance_column"))) and c.strip())]


def mapping_problems(m: dict, header: list[str], data_rows: list[list[str]], *, need_amount: bool = True) -> list[str]:
    """Checks a column-mapping answer against the actual table. The model only names columns; these checks verify that
    the named columns exist and that the data in them behaves as the named role requires. Each message tells the model
    precisely what to correct."""
    problems: list[str] = []
    headings = [h for h in header if h.strip()]
    idx = {}
    for key in _MAPPED_COLUMNS:
        name = m.get(key)
        if name:
            idx[key] = column_index(header, name)
            if idx[key] is None:
                problems.append(f"{key} '{name}' is not one of the column headings {headings}; use an exact heading or null")
    for name in m.get("description_columns") or []:
        if column_index(header, name) is None:
            problems.append(f"description column '{name}' is not one of the column headings {headings}")
    money = [k for k in ("amount_column", "debit_column", "credit_column") if idx.get(k) is not None]
    if need_amount and not money:
        problems.append("no amount_column, debit_column or credit_column is a real heading; every transaction table has one")
    if (idx.get("debit_column") is not None and idx.get("debit_column") == idx.get("credit_column")):
        problems.append("debit_column and credit_column name the same column; a single amount column is amount_column")
    if idx.get("direction_column") is not None and idx.get("direction_column") in {idx.get(k) for k in money}:
        problems.append("direction_column must be the Dr/Cr indicator column, not one of the amount columns")
    elif idx.get("direction_column") is not None and idx.get("amount_column") is None:
        problems.append(f"direction_column '{m.get('direction_column')}' says whether each amount is a debit or a credit, so the "
                        "amounts are in one column: give that column as amount_column (with amount_sign_convention "
                        "'indicator_column') and set debit_column and credit_column to null")

    def amounts(i):
        return [a for a in (parse_amount(r[i]) if i < len(r) else None for r in data_rows) if a is not None]
    for key in money:
        vals = amounts(idx[key])
        if data_rows and not vals:
            problems.append(f"{key} '{m.get(key)}' holds no amounts in the data rows")
    for key in money:  # a column of Dr/Cr words is the direction indicator, never an amount column
        words = [_direction_word(r[idx[key]]) for r in data_rows if idx[key] < len(r) and r[idx[key]].strip()]
        if words and all(words):
            problems.append(f"{key} '{m.get(key)}' holds debit/credit indicator words, not amounts: it is direction_column")
    for key, other in (("debit_column", "credit_column"), ("credit_column", "debit_column")):
        if idx.get(key) is not None and idx.get(other) is None and idx.get("amount_column") is None and idx.get("direction_column") is None:
            gaps = _uncovered_rows(m, header, data_rows, key)
            if gaps:
                problems.append(f"{len(gaps)} dated row(s) have nothing in {key} '{m.get(key)}' but hold an amount in another "
                                f"column: those amounts would be lost; name that column as {other}")
        if idx.get(key) is not None and idx.get(other) is None and idx.get("amount_column") is None:
            vals = amounts(idx[key])
            if any(a.negative for a in vals) and any(not a.negative and a.value != 0 for a in vals):
                problems.append(f"{key} '{m.get(key)}' holds both negative and positive amounts, so it is one signed amount "
                                f"column: give it as amount_column with amount_sign_convention, and set {key} to null")
    if problems:  # facts from the data rows, so the correction does not depend on guessing from heading names
        numeric = [h for i, h in enumerate(header) if h.strip() and data_rows
                   and sum(1 for r in data_rows if i < len(r) and parse_amount(r[i]) is not None and parse_date(r[i]) is None)
                   >= max(1, len(data_rows) // 2)]
        indicator = [h for i, h in enumerate(header) if h.strip() and data_rows
                     and all(_direction_word(r[i]) for r in data_rows if i < len(r) and r[i].strip())
                     and any(i < len(r) and r[i].strip() for r in data_rows)]
        problems.append(f"columns whose values are numbers: {numeric}; columns whose values are debit/credit words: {indicator}")
    return problems


def header_signature(cells: list[str]) -> str | None:
    """Identity of a column-heading row: the normalised heading texts in order. None for rows too sparse to be a header."""
    norm = [norm_text(c) for c in cells]
    while norm and not norm[-1]:
        norm.pop()
    if sum(1 for c in norm if c) < 3:
        return None
    return hashlib.sha256("\x1f".join(norm).encode()).hexdigest()


# A remembered layout must fit the new file at least this well, else the AI reads the layout afresh.
REUSE_MAX_ERROR_RATE = 0.05


def _reuse_layout(seg: SegmentResult, segment: Segment, known_layouts: dict[str, dict]) -> list[str] | None:
    """Speed path: a statement whose column headings are identical to those of an earlier, successfully finalised
    statement in this workspace (e.g. next month's file from the same bank) reuses that column mapping instead of two
    LLM calls. The mapping still goes through the same deterministic parsing and validation; it is accepted only when
    it parses the new rows cleanly, otherwise nothing is kept and the caller asks the LLM as usual. A remembered
    currency is kept only if it also appears in this document."""
    candidates = segment.rows[:1] if segment.header_known else segment.rows[:25]
    for header_row in candidates:
        cached = known_layouts.get(header_signature(header_row.cells) or "")
        if not cached:
            continue
        sample_text = "\n".join(" | ".join(r.cells) for r in segment.rows[:25] + segment.rows[-8:]) + "\n" + "\n".join(segment.context_lines)
        structure = dict(cached["structure"]) if cached.get("structure") else None
        if structure:
            structure["header_row_number"] = header_row.row_number
            structure["currency"] = _detect_currency(structure.get("currency"), sample_text)
        mapping = {k: v for k, v in cached.items() if k not in ("structure", "header_signature", "layout_reused")}
        mapping["header_row_number"] = header_row.row_number
        mapping["currency"] = _detect_currency(mapping.get("currency"), sample_text)
        trial = SegmentResult(index=seg.index, label=seg.label, mode=seg.mode)
        context = _apply_table_mapping(trial, segment, mapping, structure, header_row)
        rows_seen = len(trial.transactions) + len(trial.errors)
        if trial.status != "extracted" or not trial.transactions or len(trial.errors) > REUSE_MAX_ERROR_RATE * rows_seen:
            log.info("remembered layout did not fit %s (%s rows parsed, %s errors); asking the model", segment.label,
                     len(trial.transactions), len(trial.errors))
            continue
        seg.structure, seg.transactions, seg.skipped, seg.errors = trial.structure, trial.transactions, trial.skipped, trial.errors
        seg.structure["layout_reused"] = True
        seg.warnings.append("Column layout reused from an earlier statement with identical column headings (no AI call needed)")
        return context
    return None


def _apply_table_mapping(seg: SegmentResult, segment: Segment, mapping: dict, structure: dict | None, header_row) -> list[str]:
    """Deterministic part of table mode: apply a column mapping to every row and collect the metadata context."""
    rows = segment.rows
    if structure and not mapping.get("currency"):
        mapping["currency"] = structure.get("currency")
    seg.structure = {**mapping, "structure": structure, "header_signature": header_signature(header_row.cells)}
    if not mapping.get("date_column"):
        seg.status = "not_transactions" if not mapping.get("is_transaction_table") else "failed"
        seg.failure = "The model did not identify a transaction date column"
        return []
    try:
        mr = apply_mapping(segment, mapping, None)
    except MappingError as exc:
        seg.status, seg.failure = "failed", f"Column mapping could not be applied: {exc}"
        return []
    seg.transactions, seg.skipped, seg.errors = mr.transactions, mr.skipped, mr.errors
    if not mr.transactions:
        seg.status = "not_transactions" if not mapping.get("is_transaction_table") else "failed"
        seg.failure = "No transaction rows could be parsed with the detected structure"
        return []
    # Context for metadata: rows before the first and after the last transaction row (+ any parser context).
    first = min(t["row_number"] for t in mr.transactions)
    last = max(t["row_number"] for t in mr.transactions)
    pre = [" | ".join(c for c in r.cells if c) for r in rows if r.row_number < first and not segment.header_known][:40]
    post = [" | ".join(c for c in r.cells if c) for r in rows if r.row_number > last][:15]
    # Some exports repeat account details in columns on every row (Account No, Customer Name, Bank, IFSC…) and have no
    # preamble at all: show the first transaction row as "heading: value" so those details are visible too.
    first_row = next((r for r in rows if r.row_number == first), None)
    labelled = []
    if first_row is not None:
        labelled = ["First transaction row: " + " | ".join(f"{h}: {c}" for h, c in zip(header_row.cells, first_row.cells) if h and c)]
    return segment.context_lines + pre + post + labelled


def _understand_table(pm, seg: SegmentResult, segment: Segment, known_layouts: dict[str, dict] | None = None) -> list[str]:
    rows = segment.rows
    if known_layouts:
        reused = _reuse_layout(seg, segment, known_layouts)
        if reused is not None:
            return reused
    if segment.header_known:  # JSON/XML: the parser built the header row itself, no layout question to ask
        header_row, structure = rows[0], None
        samples = rows[1:12]
    else:
        head = rows[:25]
        tail = rows[-8:] if len(rows) > len(head) else []
        st = pm.run("statement_structure", {"segment_label": segment.label[:300], "extraction_mode": "table",
                                            "first_rows": _row_payload(head), "last_rows": _row_payload(tail)})
        seg.track(st)
        structure, warns = validate_structure(st.data, {r.row_number: " | ".join(r.cells) for r in head + tail})
        seg.warnings.extend(warns)
        header_row = next((r for r in rows if r.row_number == structure["header_row_number"]), None)
        if header_row is None and structure["column_headers"]:  # header number wrong but headings named: find that row
            wanted = {norm_text(h) for h in structure["column_headers"]}
            header_row = max(head, key=lambda r: sum(1 for c in r.cells if norm_text(c) in wanted), default=None)
        if header_row is None:
            seg.structure = {"structure": structure}
            seg.status = "not_transactions" if not structure["is_bank_statement"] else "failed"
            seg.failure = "The model did not identify the column-heading row"
            return []
        samples = [r for r in rows if r.row_number > header_row.row_number][:5]
    check_rows = [r.cells for r in rows if r.row_number > header_row.row_number][:40]
    need_amount = bool(structure and structure.get("is_bank_statement"))

    misfits: list[str] = []

    def check(answer: dict) -> None:
        problems = mapping_problems(repair_mapping(answer, header_row.cells, check_rows)[0], header_row.cells, check_rows,
                                    need_amount=need_amount)
        if problems:
            misfits[:] = problems
            raise SchemaViolation("The column mapping does not fit the table: " + "; ".join(problems))
    try:
        cm = pm.run("column_mapping", {
            "segment_label": segment.label[:300], "header_cells": _trim(header_row.cells, 300) or [""],
            "sample_rows": [_trim(r.cells) for r in samples],
            "layout_hint": {k: structure[k] for k in ("amount_layout", "date_format", "currency")} if structure else None},
            check=check)
    except LLMInvalidResponse:
        if not misfits:
            raise  # broken output, not a wrong reading: handled like any other unusable model answer
        seg.structure = {"structure": structure}
        seg.status, seg.failure = "failed", "The model's column mapping did not fit the table after retries: " + "; ".join(misfits)[:400]
        return []
    seg.track(cm)
    m, repairs = repair_mapping(cm.data.model_dump(), header_row.cells, check_rows)
    seg.warnings.extend(f"Column roles corrected from the data: {n}" for n in repairs)
    # JSON/XML skip the structure step: a record list is a transaction table only if it has a date and an amount
    # column (e.g. a <Holders> list is not), decided deterministically from the mapping.
    has_txn_columns = bool(m.get("date_column") and (m.get("amount_column") or m.get("debit_column") or m.get("credit_column")))
    mapping = {**m, "header_row_number": header_row.row_number,
               "is_transaction_table": structure["is_bank_statement"] if structure else has_txn_columns}
    return _apply_table_mapping(seg, segment, mapping, structure, header_row)


# ------------------------------------------------------------------ text mode

# Money as printed on statement lines: grouping commas, exactly two decimals, optional sign / Dr-Cr marker.
_MONEY = re.compile(r"(?<![\w.,])(-?\d{1,3}(?:,\d{2,3})+\.\d{2}|-?\d+\.\d{2})(?:\s?(Dr|Cr|DR|CR)\b)?(?![\w.])")


def _money_tokens(line: str) -> list[tuple[str, int, int]]:
    """(token as written, start, end) for every money value on the line, left to right."""
    return [(m.group(0), m.start(), m.end()) for m in _MONEY.finditer(line)]


def _opening_balance(lines) -> Decimal | None:
    for ln in lines[:80]:
        if re.search(r"(?i)opening\s+bal", ln.text):
            toks = _money_tokens(ln.text)
            if toks:
                pa = parse_amount(toks[-1][0])
                return -pa.value if pa and (pa.negative or pa.indicator == "dr") else (pa.value if pa else None)
    return None


def _column_ends(lines) -> dict[str, int] | None:
    """Right edge of the withdrawal/deposit headings in a fixed-width layout (amounts are right-aligned under them)."""
    for ln in lines[:80]:
        dm = re.search(r"(?i)withdrawals?|debits?\b|dr\b", ln.text)
        cm = re.search(r"(?i)deposits?|credits?\b|cr\b", ln.text)
        if dm and cm and dm.start() != cm.start() and re.search(r"(?i)balance", ln.text):
            return {"debit": dm.end(), "credit": cm.end()}
    return None


def _derive_from_line(line: str, prev_balance: Decimal | None, columns: dict | None, model_direction: str | None):
    """Amount, balance and direction read deterministically from the source line. The direction is proven by the
    balance movement when possible (returned as 'explicit'), else taken from the column position or the model ('inferred')."""
    toks = _money_tokens(line)
    if not toks:
        return None
    amt_tok, bal_tok = (toks[-2], toks[-1]) if len(toks) >= 2 else (toks[-1], None)
    pa = parse_amount(amt_tok[0])
    if not pa or pa.value == 0:
        return None
    amount = pa.value
    balance = signed_balance(bal_tok[0]) if bal_tok else None
    direction, source = None, "inferred"
    if pa.negative or pa.indicator == "dr":
        direction = "debit"
    elif pa.indicator == "cr":
        direction = "credit"
    if direction is None and balance is not None and prev_balance is not None:
        if prev_balance - amount == balance:
            direction, source = "debit", "explicit"
        elif prev_balance + amount == balance:
            direction, source = "credit", "explicit"
    if direction is None and columns:
        dist = {k: abs(amt_tok[2] - end) for k, end in columns.items()}
        best = min(dist, key=dist.get)
        if dist[best] <= 8 and dist[best] < max(dist.values()):
            direction = best
    if direction is None:
        direction = model_direction
    return {"amount": amount, "balance": balance, "direction": direction, "source": source}

def _text_layout(pm, seg: SegmentResult, segment: Segment) -> tuple[list[str], dict | None]:
    """Column headings + amount layout for a text segment from statement_structure; keyword scan as fallback."""
    lines = segment.lines
    fallback = [ln.text[:500] for ln in lines[:60]
                if re.search(r"(?i)date|narration|particular|description|debit|credit|balance|withdraw|deposit", ln.text)][:3]
    first, last = lines[:60], lines[-15:] if len(lines) > 60 else []
    try:
        st = pm.run("statement_structure", {"segment_label": segment.label[:300], "extraction_mode": "text",
                                            "first_lines": [{"line": ln.line_number, "text": ln.text[:1000]} for ln in first],
                                            "last_lines": [{"line": ln.line_number, "text": ln.text[:1000]} for ln in last]})
    except LLMInvalidResponse as exc:
        seg.warnings.append(f"Layout detection failed ({exc.code}); used keyword scan for column headings")
        return fallback, None
    seg.track(st)
    structure, warns = validate_structure(st.data, {ln.line_number: ln.text for ln in first + last})
    seg.warnings.extend(warns)
    seg.structure = {"structure": structure}
    if structure["header_row_number"] is None:
        return fallback, None
    heading = next(ln.text for ln in lines if ln.line_number == structure["header_row_number"])
    return [heading[:500]], {"amount_layout": structure["amount_layout"], "date_format": structure["date_format"]}


def _understand_text(pm, seg: SegmentResult, segment: Segment, chunk_size: int,
                     progress: Callable[[str], None], cancelled: Callable[[], bool]) -> list[str]:
    lines = segment.lines
    by_no = {ln.line_number: ln for ln in lines}
    heading_hint, layout = _text_layout(pm, seg, segment)
    raw: dict[int, dict] = {}
    chunks = [lines[i:i + chunk_size] for i in range(0, len(lines), chunk_size)]
    for ci, chunk in enumerate(chunks, start=1):
        if cancelled():
            raise InterruptedError("cancelled")
        progress(f"Extracting transactions from text chunk {ci}/{len(chunks)}")
        payload = [{"line": ln.line_number, "page": ln.page_number, "text": ln.text[:1000]} for ln in chunk]
        res = pm.run("transaction_extraction", {"column_headings": heading_hint, "layout": layout, "lines": payload},
                     item_count=len(chunk))
        seg.track(res)
        lo, hi = chunk[0].line_number, chunk[-1].line_number
        for t in res.data.transactions:
            if not (lo <= t.line_number <= hi) or t.line_number in raw:
                continue
            raw[t.line_number] = t.model_dump()

    fmt = choose_date_format([t["date"] for t in raw.values()], None)
    order = 0
    prev_balance = _opening_balance(lines)
    columns = _column_ends(lines)
    for ln_no in sorted(raw):
        t = raw[ln_no]
        src_lines = [by_no[n].text for n in range(ln_no, ln_no + 4) if n in by_no]
        src = " ".join(src_lines)
        first_line = by_no[ln_no].text if ln_no in by_no else ""
        problems = []
        d = parse_date(t["date"], fmt)
        if not d or not appears_in(t["date"], first_line):
            problems.append(f"date '{t['date']}' not found on line {ln_no}")
        debit = credit = None
        dsrc = "explicit"
        for key in ("debit", "credit", "amount", "balance"):
            if t.get(key) and not amount_appears(t[key], src):
                problems.append(f"{key} '{t[key]}' not found in source")
        if not problems:
            pd_, pc_ = parse_amount(t.get("debit")), parse_amount(t.get("credit"))
            if pd_ and pd_.value != 0:
                debit = pd_.value
            elif pc_ and pc_.value != 0:
                credit = pc_.value
            elif parse_amount(t.get("amount")) and (t.get("direction") or parse_amount(t["amount"]).indicator
                                                    or parse_amount(t["amount"]).negative):
                pa = parse_amount(t["amount"])
                direction = t.get("direction") or ("debit" if pa.negative or pa.indicator == "dr" else "credit")
                dsrc = "inferred"
                if direction == "debit":
                    debit = pa.value
                else:
                    credit = pa.value
            else:
                # The model located the transaction but did not give a usable amount/direction (common with small
                # models on fixed-width text): read the numbers from the source line itself.
                derived = _derive_from_line(first_line, prev_balance, columns, t.get("direction"))
                if not derived:
                    problems.append("no amount")
                elif derived["direction"] is None:
                    problems.append("direction could not be determined")
                else:
                    dsrc = derived["source"]
                    debit, credit = (derived["amount"], None) if derived["direction"] == "debit" else (None, derived["amount"])
                    if derived["balance"] is not None and not t.get("balance"):
                        t["balance"] = str(derived["balance"])
        if problems:
            seg.errors.append({"row_number": ln_no, "page_number": by_no[ln_no].page_number if ln_no in by_no else None,
                               "error": "; ".join(problems), "record": {"line": first_line}})
            continue
        desc = (t.get("description") or "").strip()
        if not desc or not _tokens_grounded(desc, src, 0.7):
            seg.warnings.append(f"Line {ln_no}: narration replaced with source text (model narration not found verbatim)")
            desc = re.sub(r"\s{2,}", " ", first_line).strip()
        order += 1
        bal = signed_balance(t.get("balance")) if t.get("balance") else None
        if bal is not None:
            prev_balance = bal
        elif prev_balance is not None:
            prev_balance = prev_balance - debit if debit is not None else prev_balance + credit
        vd = parse_date(t.get("value_date"), fmt) if t.get("value_date") and appears_in(t["value_date"], src) else None
        seg.transactions.append({
            "row_number": ln_no, "page_number": by_no[ln_no].page_number if ln_no in by_no else None, "source_order": order,
            "transaction_date": d.isoformat(), "value_date": vd.isoformat() if vd else None, "description": desc[:2000],
            "debit": str(debit) if debit is not None else None, "credit": str(credit) if credit is not None else None,
            "balance": str(bal) if bal is not None else None, "currency": None,
            "reference": t.get("reference") if t.get("reference") and appears_in(t["reference"], src, compact=True) else None,
            "direction_source": dsrc, "original_record": {"lines": src_lines[:3]},
        })
    if not seg.transactions:
        seg.status, seg.failure = "failed", "No transactions could be extracted from the text"
    return segment.context_lines or [ln.text for ln in lines[:60]] + [ln.text for ln in lines[-15:]]


# ------------------------------------------------------------------ entry point

def direction_contradictions(txns: list[dict]) -> list:
    """Rows whose running balance moved by exactly their amount in the *opposite* direction to the one read. That is
    proof the debit/credit reading is wrong (missing rows cannot produce it). balance_chain_check has already corrected
    rows whose direction was only inferred; what remains here came from the column mapping and is not guessed at."""
    seq = [t for t in txns if t.get("balance") is not None]
    if len(seq) < 2:
        return []
    if seq[0]["transaction_date"] > seq[-1]["transaction_date"]:
        seq = list(reversed(seq))
    out = []
    for prev, cur in zip(seq, seq[1:]):
        amt = Decimal(cur["credit"]) if cur["credit"] is not None else -Decimal(cur["debit"])
        delta = Decimal(cur["balance"]) - Decimal(prev["balance"])
        if amt != 0 and abs(delta + amt) <= Decimal("0.01") and abs(delta - amt) > Decimal("0.01"):
            out.append(cur.get("row_number"))
    return out


def check_printed_balances(stmt: dict, txns: list[dict]) -> list[str]:
    """When every row carries a running balance and the chain is consistent, the rows themselves fix the statement's
    opening balance (first balance minus its own movement) and closing balance (last balance). A model-read opening or
    closing balance that contradicts them was read from the wrong place (e.g. the first row's balance taken as closing):
    it is dropped rather than stored. Nothing is computed into its place: only values printed on the statement are kept."""
    seq = [t for t in txns if t.get("balance") is not None]
    if len(seq) != len(txns) or len(seq) < 2:
        return []
    if seq[0]["transaction_date"] > seq[-1]["transaction_date"]:
        seq = list(reversed(seq))
    signed = lambda t: Decimal(t["credit"]) if t["credit"] is not None else -Decimal(t["debit"])  # noqa: E731
    implied = {"opening_balance": Decimal(seq[0]["balance"]) - signed(seq[0]), "closing_balance": Decimal(seq[-1]["balance"])}
    warns = []
    for key, value in implied.items():
        if stmt.get(key) is not None and abs(Decimal(stmt[key]) - value) > Decimal("0.01"):
            warns.append(f"Ignored {key.replace('_', ' ')} {stmt[key]}: the running balances in the rows show {value}")
            stmt[key] = None
    return warns


def understand_segment(pm, segment: Segment, file_name: str, *, chunk_size: int = 40,
                       progress: Callable[[str], None] = lambda m: None,
                       cancelled: Callable[[], bool] = lambda: False,
                       known_layouts: dict[str, dict] | None = None) -> SegmentResult:
    seg = SegmentResult(index=segment.index, label=segment.label, mode=segment.mode)
    progress(f"Understanding structure of {segment.label}")
    if segment.mode == "table":
        context = _understand_table(pm, seg, segment, known_layouts)
    else:
        context = _understand_text(pm, seg, segment, chunk_size, progress, cancelled)
    if seg.status in ("failed", "not_transactions"):
        return seg

    progress(f"Extracting personal and account details from {segment.label}")
    context = [c[:300] for c in context if c.strip()][:120]
    doc = {"file_name": file_name[:255], "document_lines": context[:150]}
    personal = pm.run("personal_information", doc)
    seg.track(personal)
    progress(f"Extracting bank account details from {segment.label}")
    account = pm.run("bank_account", {**doc, "detected_currency": ((seg.structure or {}).get("currency") or None)})
    seg.track(account)
    meta = StatementMetadata(holders=personal.data.holders, account=account.data.account, statement=account.data.statement)
    source = "\n".join(context) + "\n" + file_name
    entities, stmt, warns = validate_metadata(meta, source, (seg.structure or {}).get("currency"))
    seg.entities, seg.statement_info = entities, stmt
    seg.warnings.extend(warns)

    currency = entities["account"].get("currency")
    for t in seg.transactions:
        t["currency"] = t.get("currency") or currency
    chain_warnings = balance_chain_check(seg.transactions)
    seg.warnings.extend(chain_warnings)
    contradicted = direction_contradictions(seg.transactions)
    if not any("discontinuit" in w for w in chain_warnings):
        seg.warnings.extend(check_printed_balances(stmt, seg.transactions))

    dates = sorted(t["transaction_date"] for t in seg.transactions)
    stmt["start_date"] = stmt["start_date"] or dates[0]
    stmt["end_date"] = stmt["end_date"] or dates[-1]
    total_rows = len(seg.transactions) + len(seg.errors)
    if seg.errors and len(seg.errors) / total_rows > 0.2:
        seg.status = "needs_review"
        seg.failure = f"{len(seg.errors)} of {total_rows} transaction rows could not be validated"
    elif contradicted:
        seg.status = "needs_review"
        seg.failure = (f"The running balance shows the opposite direction for {len(contradicted)} transaction(s) "
                       f"(rows {', '.join(str(r) for r in contradicted[:10])}): debits and credits were probably read from the wrong columns")
    elif any("discontinuit" in w for w in chain_warnings) and (
            unread := seg.errors + [s for s in seg.skipped if s.get("reason") == "no amount"]):
        # Dated rows that were not read, plus a broken running balance: those rows are very likely real transactions
        # (e.g. a deposit column the mapping missed), so the statement is incomplete and must not be finalised as whole.
        seg.status = "needs_review"
        seg.failure = (f"{len(unread)} dated row(s) could not be read (rows "
                       f"{', '.join(str(e.get('row_number')) for e in unread[:10])}) and the running balance has gaps: "
                       f"the statement is probably missing transactions")
    return seg


def decimal_or_none(v) -> Decimal | None:
    return Decimal(v) if v not in (None, "") else None
