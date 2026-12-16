"""Report generation. Every export runs the full scoped query (no pagination)."""
import csv
import io
import json
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import distinct, select
from sqlalchemy.orm import Session

from app.models import Bank, BankAccount
from app.services import analytics
from app.services.analytics import Scope, base_query

REPORT_TYPES = ("transactions", "monthly_summary", "category_summary", "income_expense", "consolidated")
FORMATS = {"csv": "text/csv", "json": "application/json",
           "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf"}

Table = tuple[str, list[str], list[list]]


def _num(v):
    return float(v) if isinstance(v, Decimal) else v


def transactions_table(db: Session, ws, s: Scope) -> Table:
    b = base_query(ws, s).subquery()
    q = (select(b, Bank.bank_name, BankAccount.account_last4).select_from(b)
         .join(BankAccount, BankAccount.account_id == b.c.account_id).join(Bank, Bank.bank_id == BankAccount.bank_id)
         .order_by(b.c.transaction_date, b.c.transaction_id))
    cols = ["Date", "Bank", "Account", "Description", "Debit", "Credit", "Balance", "Currency", "Reference", "Channel",
            "Counterparty", "Category", "Subcategory", "Merchant", "Confidence", "Needs review", "Internal transfer", "Transaction ID"]
    rows = []
    for r in db.execute(q).mappings():
        rows.append([r["transaction_date"].isoformat(), r["bank_name"], f"XXXX{r['account_last4'] or ''}", r["description"],
                     _num(r["debit_amount"]), _num(r["credit_amount"]), _num(r["balance"]), r["currency"], r["reference_number"],
                     r["payment_channel"], r["counterparty_name"], r["category_name"], r["subcategory_name"], r["merchant_name"],
                     _num(r["confidence_score"]), bool(r["needs_review"]), bool(r["is_internal"]), str(r["transaction_id"])])
    return "Transactions", cols, rows


def _currencies(db: Session, ws, s: Scope) -> list[str]:
    if s.currency:
        return [s.currency]
    b = base_query(ws, s).subquery()
    return [c or "N/A" for c in db.scalars(select(distinct(b.c.currency)))]


def monthly_table(db: Session, ws, s: Scope) -> Table:
    rows = []
    for cur in _currencies(db, ws, s):
        for m in analytics.charts(db, ws, s, cur).get("monthly", []):
            rows.append([cur, m["month"], _num(m["total_credits"]), _num(m["total_debits"]), _num(m["income"]), _num(m["expenses"]),
                         _num(m["income"] - m["expenses"]), _num(m["internal_transfer_amount"]), m["transactions"]])
    return "Monthly summary", ["Currency", "Month", "Total credits", "Total debits", "Income", "Expenses", "Net cash flow",
                               "Internal transfers", "Transactions"], rows


def category_table(db: Session, ws, s: Scope) -> Table:
    rows = []
    for cur in _currencies(db, ws, s):
        for c in analytics.category_dashboard(db, ws, s, cur)["categories"]:
            for sub in c["subcategories"] or [{"subcategory": "(none)", "amount": 0, "count": 0}]:
                rows.append([cur, c["category_name"], c["category_type"], sub["subcategory"], _num(sub["amount"]), sub["count"],
                             _num(c["debit_total"]), _num(c["credit_total"]), round(c["pct_of_expenses"], 2),
                             round(float(c["avg_confidence"] or 0), 3), c["pending_review"]])
    return "Category summary", ["Currency", "Category", "Type", "Subcategory", "Subcategory amount", "Subcategory count",
                                "Category debits", "Category credits", "% of expenses", "Avg confidence", "Pending review"], rows


def income_expense_table(db: Session, ws, s: Scope) -> Table:
    ov = analytics.overview(db, ws, s)
    rows = [[m["currency"], m["total_credits"], m["total_debits"], m["income"], m["expenses"], m["net_cash_flow"],
             m["internal_transfer_amount"], m["transactions"]] for m in ov["money"]]
    return "Income & expenses", ["Currency", "Total credits", "Total debits", "Identified income", "Identified expenses",
                                 "Net cash flow", "Internal transfers (excluded)", "Transactions"], rows


def build_tables(db: Session, ws, report_type: str, s: Scope) -> list[Table]:
    if report_type == "transactions":
        return [transactions_table(db, ws, s)]
    if report_type == "monthly_summary":
        return [monthly_table(db, ws, s)]
    if report_type == "category_summary":
        return [category_table(db, ws, s)]
    if report_type == "income_expense":
        return [income_expense_table(db, ws, s), monthly_table(db, ws, s)]
    return [income_expense_table(db, ws, s), monthly_table(db, ws, s), category_table(db, ws, s), transactions_table(db, ws, s)]


def _safe(v):
    """Neutralise spreadsheet formula injection in text cells."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def render(tables: list[Table], fmt: str, title: str, scope_desc: dict) -> bytes:
    if fmt == "json":
        return json.dumps({"title": title, "generated_at": datetime.now(timezone.utc).isoformat(), "scope": scope_desc,
                           "tables": [{"name": n, "rows": [dict(zip(c, r)) for r in rows]} for n, c, rows in tables]},
                          default=str, indent=2).encode()
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        for i, (name, cols, rows) in enumerate(tables):
            if len(tables) > 1:
                if i:
                    w.writerow([])
                w.writerow([f"# {name}"])
            w.writerow(cols)
            w.writerows([[_safe(v) for v in r] for r in rows])
        return buf.getvalue().encode("utf-8-sig")
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        wb.remove(wb.active)
        for name, cols, rows in tables:
            ws_ = wb.create_sheet(name[:31])
            ws_.append(cols)
            for c in ws_[1]:
                c.font = Font(bold=True)
            for r in rows:
                ws_.append([_safe(v) for v in r])
            ws_.freeze_panes = "A2"
            for i, col in enumerate(cols, start=1):
                ws_.column_dimensions[ws_.cell(1, i).column_letter].width = min(max(12, len(col) + 2), 50)
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()
    if fmt == "pdf":
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle
        out = io.BytesIO()
        doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=20, rightMargin=20, topMargin=24, bottomMargin=24)
        st = getSampleStyleSheet()
        small = st["BodyText"].clone("small", fontSize=6.5, leading=8)
        story = [Paragraph(title, st["Title"]),
                 Paragraph(f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC · Scope: {json.dumps(scope_desc, default=str)}", small),
                 Spacer(1, 8)]
        for name, cols, rows in tables:
            story.append(Paragraph(name, st["Heading2"]))
            if not rows:
                story.append(Paragraph("No data.", st["BodyText"]))
                continue
            data = [[Paragraph(str(c), small) for c in cols]] + [
                [Paragraph("" if v is None else (f"{v:,.2f}" if isinstance(v, float) else str(v))[:200], small) for v in r] for r in rows]
            t = LongTable(data, repeatRows=1)
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
                                   ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                   ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story += [t, Spacer(1, 10)]
        doc.build(story)
        return out.getvalue()
    raise ValueError(f"Unsupported format {fmt}")
