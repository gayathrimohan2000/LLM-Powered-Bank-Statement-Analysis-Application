"""Format-specific readers. They read the original data faithfully and never interpret it:
interpretation (which row is the header, which column is the debit…) is the LLM's job.
"""
import csv
import io
import json
import logging
import math
from typing import Any

from app.core.config import get_settings
from app.services.extraction.document import ExtractedDocument, ExtractionError, Line, Row, Segment

log = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {"csv", "xls", "xlsx", "json", "xml", "pdf", "txt"}
MAX_CELL = 500


# --------------------------------------------------------------------------- detection

def _decode_text(data: bytes) -> str:
    if b"\x00" in data[:4096]:
        raise ExtractionError("invalid_content", "File contains binary data but has a text extension")
    for enc in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ExtractionError("invalid_content", "Unable to decode text file")


def detect_file_type(filename: str, data: bytes) -> str:
    """Validate that the content matches the extension (magic bytes / parseability)."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in SUPPORTED_EXTENSIONS:
        raise ExtractionError("unsupported_format", f"Unsupported file extension '.{ext}'")
    if not data:
        raise ExtractionError("empty_file", "File is empty")
    head = data[:8]
    if ext == "pdf" and not data.lstrip()[:5].startswith(b"%PDF-"):
        raise ExtractionError("invalid_content", "File does not look like a PDF")
    if ext == "xlsx" and not head.startswith(b"PK\x03\x04"):
        raise ExtractionError("invalid_content", "File does not look like an XLSX workbook")
    if ext == "xls" and not head.startswith(b"\xd0\xcf\x11\xe0"):
        if head.startswith(b"PK\x03\x04"):
            return "xlsx"
        raise ExtractionError("invalid_content", "File does not look like an XLS workbook")
    if ext in {"csv", "txt", "json", "xml"}:
        text = _decode_text(data[:65536])
        stripped = text.lstrip()
        if ext == "json" and not stripped[:1] in ("{", "["):
            raise ExtractionError("invalid_content", "File does not look like JSON")
        if ext == "xml" and not stripped.startswith("<"):
            raise ExtractionError("invalid_content", "File does not look like XML")
    return ext


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        if math.isnan(v):
            return ""
        if v.is_integer():
            return str(int(v))
    s = str(v).replace("\r", " ").replace("\n", " ").strip()
    if s.lower() in ("nan", "nat", "none"):
        return ""
    return s[:MAX_CELL]


# --------------------------------------------------------------------------- delimited text

def _delimited_rows(text: str) -> list[Row] | None:
    if not text.strip():
        return None
    # Score each delimiter by how many rows look tabular; free-text preambles defeat csv.Sniffer.
    best: list[Row] | None = None
    best_score = 0
    for delim in (",", ";", "\t", "|"):
        rows_d: list[Row] = []
        for i, cells in enumerate(csv.reader(io.StringIO(text), delimiter=delim), start=1):
            cells = [_cell(c) for c in cells]
            if any(cells):
                rows_d.append(Row(cells=cells, row_number=i))
        score = sum(1 for r in rows_d if len([c for c in r.cells if c]) >= 3)
        if score > best_score:
            best, best_score = rows_d, score
    rows = best
    if not rows:
        return None
    multi = sum(1 for r in rows if len([c for c in r.cells if c]) >= 3)
    # Statements often have key/value preambles; require a real table body, not a majority of wide rows.
    return rows if multi >= 3 and multi / len(rows) >= 0.3 else None


def parse_csv(data: bytes) -> ExtractedDocument:
    text = _decode_text(data)
    rows = _delimited_rows(text)
    if rows is None:
        raise ExtractionError("malformed_csv", "Could not detect a delimited table in the CSV file")
    return ExtractedDocument("csv", [Segment(0, "CSV", "table", rows=rows)])


def parse_txt(data: bytes) -> ExtractedDocument:
    text = _decode_text(data)
    rows = _delimited_rows(text)
    if rows is not None:
        return ExtractedDocument("txt", [Segment(0, "Delimited text", "table", rows=rows)])
    lines = [Line(text=ln.rstrip()[:1000], line_number=i) for i, ln in enumerate(text.splitlines(), start=1) if ln.strip()]
    if not lines:
        raise ExtractionError("empty_file", "Text file has no content")
    return ExtractedDocument("txt", [Segment(0, "Text", "text", lines=lines)])


# --------------------------------------------------------------------------- excel

def _excel_cell(v: Any) -> str:
    from datetime import date, datetime
    if isinstance(v, datetime):  # includes pandas.Timestamp
        return v.date().isoformat() if (v.hour, v.minute, v.second) == (0, 0, 0) else v.isoformat(sep=" ")
    if isinstance(v, date):
        return v.isoformat()
    return _cell(v)


def parse_excel(data: bytes, ext: str) -> ExtractedDocument:
    import pandas as pd
    try:
        sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=object,
                               engine="xlrd" if ext == "xls" else "openpyxl")
    except Exception as exc:  # corrupted / encrypted workbook
        msg = str(exc)
        if "encrypt" in msg.lower() or "password" in msg.lower():
            raise ExtractionError("password_protected", "Workbook is password protected")
        raise ExtractionError("corrupted_file", f"Unable to read workbook: {msg[:200]}")
    segments, detail_sheets = [], []
    for name, df in sheets.items():
        rows = []
        for i, values in enumerate(df.itertuples(index=False), start=1):
            cells = [_excel_cell(v) for v in values]
            if any(cells):
                rows.append(Row(cells=cells, row_number=i))
        if not rows:
            continue
        if not any(len([c for c in r.cells if c]) >= 3 for r in rows):
            # No row has a date, a description and an amount side by side, so this sheet cannot hold transactions:
            # it is a details sheet (e.g. "Account Summary: Bank | HDFC"), read as context instead of as a table.
            detail_sheets.append((name, rows))
            continue
        segments.append(Segment(len(segments), f"Sheet: {name}", "table", rows=rows))
    warnings: list[str] = []
    if detail_sheets and len(segments) == 1:
        for name, rows in detail_sheets:
            segments[0].context_lines.extend(f"[Sheet {name}] " + " | ".join(c for c in r.cells if c) for r in rows[:60])
    elif detail_sheets and segments:
        # Several tables: which account a details sheet describes is not provable, so nothing is attached.
        warnings.append(f"Sheet(s) {', '.join(n for n, _r in detail_sheets)} hold details, but the workbook has "
                        f"{len(segments)} tables, so they were not attached to any of them automatically")
    if not segments:
        if detail_sheets:
            raise ExtractionError("no_transactions", "Workbook has no sheet that can hold transactions")
        raise ExtractionError("empty_file", "Workbook has no data")
    return ExtractedDocument(ext, segments, warnings=warnings)


# --------------------------------------------------------------------------- json / xml

def _flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                out.update(_flatten(v, key))
            elif isinstance(v, list):
                if all(not isinstance(x, (dict, list)) for x in v):
                    out[key] = ", ".join(_cell(x) for x in v)
            else:
                out[key] = v
    return out


def _is_record_list(v: Any) -> bool:
    return isinstance(v, list) and len(v) > 0 and sum(isinstance(x, dict) for x in v) >= max(1, int(len(v) * 0.8))


def _find_record_lists(node: Any, path: str, context: list[str], found: list):
    if isinstance(node, dict):
        scalars = _flatten({k: v for k, v in node.items() if not _is_record_list(v) and not isinstance(v, list)})
        ctx = context + [f"{(path + '.') if path else ''}{k}: {_cell(v)}" for k, v in scalars.items() if _cell(v)]
        for k, v in node.items():
            p = f"{path}.{k}" if path else k
            if _is_record_list(v):
                # A list whose items themselves contain record lists is a container (e.g. accounts[]), not a table.
                if any(_is_record_list(x2) for item in v if isinstance(item, dict) for x2 in item.values()):
                    for i, item in enumerate(v):
                        _find_record_lists(item, f"{p}[{i}]", ctx, found)
                else:
                    found.append((p, v, ctx))
            elif isinstance(v, (dict, list)):
                _find_record_lists(v, p, ctx, found)
    elif isinstance(node, list):
        if _is_record_list(node) and not path:
            found.append(("records", node, context))
        else:
            for i, item in enumerate(node):
                _find_record_lists(item, f"{path}[{i}]", context, found)


def _records_to_segments(root: Any, file_type: str) -> ExtractedDocument:
    found: list = []
    _find_record_lists(root, "", [], found)
    if not found:
        raise ExtractionError("no_table", f"No list of records found in the {file_type.upper()} document")
    # Small record lists anywhere in the document (e.g. <Holders>) are context for every other table.
    small = {p: [f"{p}[{i}].{k}: {_cell(v)}" for i, r in enumerate(recs) if isinstance(r, dict)
                 for k, v in _flatten(r).items() if _cell(v)]
             for p, recs, _ in found if len(recs) <= 10}
    segments = []
    for path, records, ctx in found:
        ctx = ctx + [line for p, lines in small.items() if p != path for line in lines]
        flat = [_flatten(r) for r in records if isinstance(r, dict)]
        header: list[str] = []
        for r in flat:
            for k in r:
                if k not in header:
                    header.append(k)
        rows = [Row(cells=header, row_number=0)]
        rows += [Row(cells=[_cell(r.get(h)) for h in header], row_number=i) for i, r in enumerate(flat, start=1)]
        segments.append(Segment(len(segments), path, "table", rows=rows, context_lines=ctx[:80], header_known=True))
    return ExtractedDocument(file_type, segments)


def parse_json(data: bytes) -> ExtractedDocument:
    try:
        root = json.loads(_decode_text(data))
    except json.JSONDecodeError as exc:
        raise ExtractionError("corrupted_file", f"Invalid JSON: {exc.msg} at line {exc.lineno}")
    return _records_to_segments(root, "json")


def _xml_to_obj(el) -> Any:
    children = list(el)
    attrs = {f"@{k}": v for k, v in el.attrib.items()}
    if not children:
        text = (el.text or "").strip()
        return {**attrs, "#text": text} if attrs else text
    groups: dict[str, list] = {}
    for child in children:
        groups.setdefault(child.tag.split("}")[-1], []).append(_xml_to_obj(child))
    out: dict[str, Any] = dict(attrs)
    for tag, vals in groups.items():
        out[tag] = vals if len(vals) > 1 else vals[0]
    return out


def parse_xml(data: bytes) -> ExtractedDocument:
    from defusedxml import ElementTree as ET  # blocks entity expansion / XXE
    from defusedxml.common import DefusedXmlException
    try:
        root = ET.fromstring(data)
    except DefusedXmlException:
        raise ExtractionError("unsafe_xml", "XML contains forbidden constructs (DTD/entities)")
    except ET.ParseError as exc:
        raise ExtractionError("corrupted_file", f"Invalid XML: {exc}")
    obj ={root.tag.split("}")[-1]: _xml_to_obj(root)}
    _promote_single_records(obj)
    return _records_to_segments(obj, "xml")


def _promote_single_records(node: Any) -> None:
    """<Transactions><Transaction>..</Transaction></Transactions> with one child → make it a list."""
    if isinstance(node, dict):
        for k, v in list(node.items()):
            if isinstance(v, dict) and len(v) == 1:
                (ck, cv), = v.items()
                if isinstance(cv, dict) and not any(isinstance(x, (dict, list)) for x in cv.values()):
                    v[ck] = [cv]
            _promote_single_records(v)
    elif isinstance(node, list):
        for x in node:
            _promote_single_records(x)


# --------------------------------------------------------------------------- pdf / ocr

def _ocr_page(page) -> tuple[list[str], float]:
    import pytesseract
    from PIL import Image
    pix = page.get_pixmap(dpi=300)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    d = pytesseract.image_to_data(img, lang=get_settings().ocr_language, output_type=pytesseract.Output.DICT,
                                  config="--psm 6")
    lines: dict[tuple, list[str]] = {}
    confs = []
    for i, word in enumerate(d["text"]):
        if not word.strip():
            continue
        key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
        lines.setdefault(key, []).append(word)
        try:
            c = float(d["conf"][i])
            if c >= 0:
                confs.append(c)
        except (TypeError, ValueError):
            pass
    ordered = [" ".join(ws) for _, ws in sorted(lines.items())]
    return ordered, (sum(confs) / len(confs) if confs else 0.0)


def unlock_pdf(data: bytes, password: str | None) -> bytes:
    """Return the PDF without its open password, or ``data`` itself when it has none.

    Raises ``password_required`` / ``wrong_password``. Done at upload so the password is never stored:
    only the unlocked copy is kept (encrypted at rest like every upload)."""
    import fitz  # PyMuPDF
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractionError("corrupted_file", f"Unable to open PDF: {str(exc)[:200]}")
    try:
        if not doc.needs_pass:
            return data
        if not password:
            raise ExtractionError("password_required", "This PDF is password protected. Enter its password to upload it.")
        if not doc.authenticate(password):
            raise ExtractionError("wrong_password", "Incorrect password for this PDF. Check it and try again.")
        return doc.tobytes(encryption=fitz.PDF_ENCRYPT_NONE, garbage=1)
    finally:
        doc.close()


def parse_pdf(data: bytes, password: str | None = None) -> ExtractedDocument:
    import fitz  # PyMuPDF
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractionError("corrupted_file", f"Unable to open PDF: {str(exc)[:200]}")
    if doc.needs_pass and not (password and doc.authenticate(password)):
        raise ExtractionError("password_protected", "PDF is password protected; re-upload with the password")
    warnings: list[str] = []
    ocr_used = False
    table_rows: list[Row] = []
    lines: list[Line] = []
    context: list[str] = []
    line_no = 0
    seq = 0
    for pno, page in enumerate(doc, start=1):
        text = page.get_text("text") or ""
        page_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if len("".join(page_lines)) < 40:
            try:
                page_lines, conf = _ocr_page(page)
                ocr_used = True
                if conf < 60:
                    warnings.append(f"Page {pno}: low OCR confidence ({conf:.0f}%); review extracted values")
            except Exception as exc:  # tesseract missing / image failure
                warnings.append(f"Page {pno}: OCR failed ({str(exc)[:120]})")
                page_lines = []
        else:
            try:
                for tab in page.find_tables().tables:
                    data_rows = tab.extract()
                    if tab.col_count >= 3 and len(data_rows) >= 2:
                        for cells in data_rows:
                            seq += 1
                            table_rows.append(Row(cells=[_cell(c) for c in cells], row_number=seq, page_number=pno))
            except Exception as exc:
                log.debug("table detection failed on page %s: %s", pno, exc)
        for ln in page_lines:
            line_no += 1
            lines.append(Line(text=ln[:1000], line_number=line_no, page_number=pno))
        if pno == 1:
            context.extend(page_lines[:60])
    page_count = doc.page_count
    if lines and doc.page_count > 1:
        last_page = [ln.text for ln in lines if ln.page_number == page_count][-15:]
        context.extend(last_page)
    doc.close()
    if not lines and not table_rows:
        raise ExtractionError("no_text", "No readable text found in PDF (OCR produced nothing)")
    if len(table_rows) >= 3:
        seg = Segment(0, "PDF tables", "table", rows=table_rows, lines=lines, context_lines=context)
    else:
        seg = Segment(0, "PDF text", "text", lines=lines, context_lines=context)
    return ExtractedDocument("pdf", [seg], page_count=page_count, ocr_used=ocr_used, warnings=warnings)


def extract_document(filename: str, data: bytes, password: str | None = None) -> ExtractedDocument:
    ftype = detect_file_type(filename, data)
    if ftype == "csv":
        return parse_csv(data)
    if ftype == "txt":
        return parse_txt(data)
    if ftype in ("xls", "xlsx"):
        return parse_excel(data, ftype)
    if ftype == "json":
        return parse_json(data)
    if ftype == "xml":
        return parse_xml(data)
    return parse_pdf(data, password)
