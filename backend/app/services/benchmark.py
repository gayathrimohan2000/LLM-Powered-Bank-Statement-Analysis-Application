"""Model benchmark on a fixed, synthetic, hand-labelled set of narrations (no customer data)."""
import time
from decimal import Decimal

from app.services.llm import prompts
from app.services.llm.client import LLMError
from app.services.llm.schemas import ClassificationBatch

# narration, direction, expected category
LABELLED = [
    ("UPI/DR/412345678901/DMART AVENUE SUPERMARTS/YESB/dmart@ybl", "debit", "Grocery"),
    ("NEFT CR-HDFC0000001-ACME TECHNOLOGIES PVT LTD-SALARY DEC", "credit", "Salary"),
    ("ATM WDL/ATM ID S1BW000123/MG ROAD BANGALORE", "debit", "Cash Withdrawal"),
    ("POS 4567XXXXXXXX1234 APOLLO HOSPITALS ENTERPRISE", "debit", "Healthcare"),
    ("ACH D- HDFC LTD HOME LOAN EMI 00123456", "debit", "Loan & EMI"),
    ("UPI/DR/412398765432/SWIGGY/AXIS/swiggy@axisbank", "debit", "Food & Dining"),
    ("BIL/ONL/000123/BESCOM ELECTRICITY BILL", "debit", "Utilities"),
    ("IMPS/P2A/412311112222/DELHI PUBLIC SCHOOL FEES TERM2", "debit", "Education"),
    ("AMAZON PAY INDIA PVT LTD ORDER 402-1234567", "debit", "Shopping"),
    ("UBER INDIA SYSTEMS PVT LTD TRIP", "debit", "Transportation"),
    ("IRCTC E-TICKET PNR 4512345678", "debit", "Travel"),
    ("NETFLIX.COM SUBSCRIPTION", "debit", "Entertainment"),
    ("SMS ALERT CHARGES QTR ENDED", "debit", "Bank Charges"),
    ("REFUND FROM FLIPKART INTERNET ORDER OD12345", "credit", "Refunds"),
    ("CASH DEPOSIT BY SELF AT BRANCH", "credit", "Cash Deposit"),
    ("ZERODHA BROKING LTD MUTUAL FUND SIP", "debit", "Investments"),
    ("LIC OF INDIA PREMIUM POLICY 123456", "debit", "Insurance"),
    ("INCOME TAX CHALLAN 280 ITNS", "debit", "Government & Tax"),
    ("RENT FOR FLAT 302 MAY TO LANDLORD SURESH", "debit", "Housing & Rent"),
    ("UPI/DR/412300001111/AKSHAYA PATRA FOUNDATION DONATION", "debit", "Donations"),
]


def run(llm, taxonomy: list[dict], batch_size: int = 10) -> dict:
    correct, latencies, errors, details = 0, [], 0, []
    started = time.monotonic()
    for start in range(0, len(LABELLED), batch_size):
        batch = LABELLED[start:start + batch_size]
        payload = [{"transaction_id": f"t{i}", "narration": n, "direction": d, "amount": "1000.00", "currency": "INR"}
                   for i, (n, d, _) in enumerate(batch)]
        t0 = time.monotonic()
        try:
            res = llm.structured(prompts.CLASSIFY_SYSTEM, prompts.classify_user(taxonomy, payload), ClassificationBatch)
        except LLMError as exc:
            errors += len(batch)
            details.append({"error": str(exc)[:200]})
            continue
        latencies.append((time.monotonic() - t0) * 1000)
        by_id = {r.transaction_id: r for r in res.data.results}
        for i, (n, d, expected) in enumerate(batch):
            got = by_id.get(f"t{i}")
            ok = bool(got and got.category.strip().lower() == expected.lower())
            correct += ok
            details.append({"narration": n, "expected": expected, "predicted": got.category if got else None,
                            "confidence": got.confidence if got else None, "correct": ok})
    memory_mb = None
    try:
        for m in llm.running():
            if m.get("name") == llm.model or m.get("model") == llm.model:
                memory_mb = int(m.get("size", 0) / 1024 / 1024)
    except Exception:  # noqa: BLE001
        pass
    return {"sample_size": len(LABELLED), "category_accuracy": Decimal(correct) / Decimal(len(LABELLED)),
            "avg_latency_ms": int(sum(latencies) / len(latencies)) if latencies else None,
            "total_seconds": Decimal(str(round(time.monotonic() - started, 2))), "model_memory_mb": memory_mb,
            "details": {"items": details, "errors": errors, "batch_size": batch_size}}
