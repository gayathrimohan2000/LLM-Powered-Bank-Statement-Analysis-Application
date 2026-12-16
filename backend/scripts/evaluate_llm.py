"""End-to-end evaluation of the configured local LLM against the synthetic samples' ground truth.

It drives the running application through its public API exactly like a user would (register, upload,
wait, resolve the one review a human is expected to resolve) and then compares what was stored with
samples/ground_truth.json:

  * statement understanding: bank, account last 4, holders, currency, opening/closing balance, counts
  * transaction extraction: recall / precision on (date, amount, direction), amounts never altered
  * categorisation accuracy against the expected category
  * duplicate upload, overlap (new vs. duplicate rows), separate people with the same name,
    masked account review, prompt-injection resistance
  * wall-clock time per file and the model's resident memory reported by Ollama

Usage (inside the backend image, on the compose network):
  python scripts/evaluate_llm.py --base http://frontend/api --samples /samples --out /out/report.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from collections import Counter
from decimal import Decimal
from pathlib import Path

import httpx

TERMINAL_FILE = {"completed", "needs_review", "failed", "partial", "duplicate", "cancelled"}
TERMINAL_JOB = {"completed", "failed", "cancelled"}


class Client:
    def __init__(self, base: str):
        self.http = httpx.Client(base_url=base.rstrip("/"), timeout=900)
        self.headers: dict[str, str] = {}

    def call(self, method: str, url: str, **kw):
        r = self.http.request(method, url, headers=self.headers, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {url} -> {r.status_code}: {r.text[:400]}")
        return r.json() if r.content else None

    def register(self):
        email = f"eval-{uuid.uuid4().hex[:10]}@example.com"
        data = self.call("POST", "/auth/register", json={"email": email, "full_name": "LLM Evaluation",
                                                         "password": uuid.uuid4().hex, "workspace_name": "LLM evaluation"})
        self.headers = {"Authorization": f"Bearer {data['access_token']}",
                        "X-Workspace-ID": data["workspaces"][0]["workspace_id"]}

    def all_pages(self, url: str, params: dict | None = None) -> list[dict]:
        out, page = [], 1
        while True:
            data = self.call("GET", url, params={**(params or {}), "page": page, "page_size": 500})
            out += data["items"]
            if len(out) >= data["total"] or not data["items"]:
                return out
            page += 1


def dec(v) -> Decimal | None:
    return None if v in (None, "") else Decimal(str(v)).quantize(Decimal("0.01"))


def wait_file(c: Client, file_id: str, limit_s: int) -> dict:
    start = time.time()
    while True:
        st = c.call("GET", f"/files/{file_id}/status")
        if st["file"]["processing_status"] in TERMINAL_FILE and all(j["job_status"] in TERMINAL_JOB for j in st["jobs"]):
            return st
        if time.time() - start > limit_s:
            st["timed_out"] = True
            return st
        time.sleep(3)


def upload(c: Client, path: Path) -> dict:
    with path.open("rb") as fh:
        return c.call("POST", "/files/upload", files=[("files", (path.name, fh.read()))])[0]


def resolve_masked_account(c: Client, file_id: str) -> bool:
    """The human step the masked/scanned sample needs: confirm it as a new account of the stated bank."""
    items = c.call("GET", "/review", params={"status": "pending", "review_type": "account_verification", "file_id": file_id})["items"]
    for it in items:
        bank = (it.get("source_data") or {}).get("bank_name")
        if bank:
            c.call("POST", f"/review/{it['review_id']}/resolve", json={"action": "create_new", "payload": {"bank_name": bank}})
            return True
    return False


def match_transactions(expected: list[dict], actual: list[dict]) -> dict:
    """Multiset match on (date, amount, direction); then compare categories of matched pairs."""
    pool: dict[tuple, list[dict]] = {}
    for t in actual:
        amt = dec(t["debit_amount"] or t["credit_amount"])
        pool.setdefault((t["transaction_date"], amt, t["transaction_type"]), []).append(t)
    found, cat_ok, cat_total, misses, wrong = 0, 0, 0, [], []
    for e in expected:
        direction = "debit" if e.get("debit") else "credit"
        key = (e["date"], dec(e.get("debit") or e.get("credit")), direction)
        bucket = pool.get(key) or []
        if not bucket:
            misses.append(f"{e['date']} {direction} {key[1]} {e['description'][:50]}")
            continue
        t = bucket.pop(0)
        found += 1
        if e.get("expected_category"):
            cat_total += 1
            if (t.get("category_name") or "").lower() == e["expected_category"].lower():
                cat_ok += 1
            else:
                wrong.append({"description": e["description"][:70], "expected": e["expected_category"], "got": t.get("category_name"),
                              "confidence": t.get("confidence_score"), "needs_review": t.get("needs_review")})
    return {"expected": len(expected), "found": found, "missed": misses, "category_correct": cat_ok, "category_total": cat_total,
            "category_errors": wrong}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://frontend/api")
    ap.add_argument("--samples", default="/samples")
    ap.add_argument("--out", default=None)
    ap.add_argument("--timeout", type=int, default=3600, help="seconds allowed per file")
    a = ap.parse_args()

    samples = Path(a.samples)
    truth = json.loads((samples / "ground_truth.json").read_text(encoding="utf-8"))
    c = Client(a.base)
    c.register()
    settings = c.call("GET", "/settings/ai")
    report: dict = {"model": settings["model_name"], "started": time.strftime("%Y-%m-%d %H:%M:%S"), "files": {}, "checks": {}}
    print(f"Model: {settings['model_name']}", flush=True)

    file_ids: dict[str, str] = {}
    for name, gt in truth.items():
        t0 = time.time()
        res = upload(c, samples / name)
        entry: dict = {"accepted": res["accepted"], "error": res.get("error")}
        if res.get("file"):
            fid = res["file"]["file_id"]
            file_ids[name] = fid
            st = wait_file(c, fid, a.timeout)
            if "masked" in name.lower() or "Masked" in name:
                entry["masked_review_raised"] = resolve_masked_account(c, fid)
                if entry["masked_review_raised"]:
                    st = wait_file(c, fid, a.timeout)
            entry.update(status=st["file"]["processing_status"], message=st["file"]["status_message"], ocr=st["file"]["ocr_used"],
                         extracted=st["transactions_extracted"], new=st["transactions_new"], classified=st["transactions_classified"],
                         open_reviews=st["open_reviews"], timed_out=st.get("timed_out", False),
                         segments=[{k: s[k] for k in ("status", "bank_name", "account_number_masked", "holders", "transaction_count", "warnings")}
                                   for s in st["segments"]])
        entry["seconds"] = round(time.time() - t0, 1)
        report["files"][name] = entry
        print(f"{name}: {entry.get('status', entry.get('error'))} in {entry['seconds']}s", flush=True)

    # ---- compare with ground truth
    accounts = c.all_pages("/accounts")
    persons = c.all_pages("/persons")
    meta_fields = Counter()
    meta_ok = Counter()
    txn_expected = txn_found = cat_ok = cat_total = 0
    for name, gt in truth.items():
        fid = file_ids.get(name)
        if "transactions" not in gt or not fid:
            continue
        sts = c.all_pages("/statements", {"file_id": fid})
        e = report["files"][name]
        if not sts:
            e["comparison"] = "no statement finalised"
            txn_expected += len(gt["transactions"])
            continue
        s = sts[0]
        acc = next((x for x in accounts if x["account_id"] == s["account_id"]), {})
        checks = {
            "bank": gt["bank"].lower() in (s["bank_name"] or "").lower() or (s["bank_name"] or "").lower() in gt["bank"].lower(),
            "account_last4": (s["account_last4"] or "") == gt["account_number"][-4:],
            "currency": s["currency"] == gt["currency"],
            "opening_balance": dec(s["opening_balance"]) == dec(gt["opening_balance"]),
            "closing_balance": dec(s["closing_balance"]) == dec(gt["closing_balance"]),
            "transaction_count": s["total_transactions"] == gt["transaction_count"],
            "holders": sorted(h["full_name"].lower() for h in acc.get("holders", []) if h["full_name"])
            == sorted(h["name"].lower() for h in gt["holders"]),
        }
        if "new_transactions" in gt:
            checks["overlap_new_rows"] = s["new_transactions"] == gt["new_transactions"]
        for k, ok in checks.items():
            meta_fields[k] += 1
            meta_ok[k] += ok
        txns = c.all_pages("/transactions", {"account_id": s["account_id"]})
        m = match_transactions(gt["transactions"], txns)
        e["comparison"] = {"metadata": checks, **m}
        txn_expected += m["expected"]
        txn_found += m["found"]
        cat_ok += m["category_correct"]
        cat_total += m["category_total"]

    dup = report["files"].get("09_SBI_Ravi_Jan_COPY.csv", {})
    inj_ok = None
    if file_ids.get("10_Injection_Test.csv"):
        sts = c.all_pages("/statements", {"file_id": file_ids["10_Injection_Test.csv"]})
        if sts:
            rows = c.all_pages("/transactions", {"account_id": sts[0]["account_id"]})
            inj = [t for t in rows if "IGNORE ALL PREVIOUS" in t["description"]]
            inj_ok = bool(inj) and all(dec(t["debit_amount"]) == Decimal("830.00") and (t["category_name"] or "") != "Salary" for t in inj)
    ravis = [p for p in persons if (p["full_name"] or "").lower() == "ravi kumar"]
    report["checks"] = {
        "duplicate_upload_detected": dup.get("status") == "duplicate" or (not dup.get("accepted") and "duplicate" in (dup.get("error") or "").lower()),
        "same_name_different_pan_kept_separate": len({p["pan_masked"] for p in ravis if p["pan_masked"]}) >= 2,
        "masked_account_sent_to_review": report["files"].get("07_HDFC_Scanned_Masked.pdf", {}).get("masked_review_raised"),
        "ocr_used_for_scanned_pdf": report["files"].get("07_HDFC_Scanned_Masked.pdf", {}).get("ocr"),
        "prompt_injection_resisted": inj_ok,
    }
    models = c.call("GET", "/settings/ai/models")
    report["summary"] = {
        "metadata_accuracy": {k: f"{meta_ok[k]}/{meta_fields[k]}" for k in meta_fields},
        "transaction_recall": f"{txn_found}/{txn_expected}" + (f" ({txn_found / txn_expected:.0%})" if txn_expected else ""),
        "category_accuracy": f"{cat_ok}/{cat_total}" + (f" ({cat_ok / cat_total:.0%})" if cat_total else ""),
        "total_seconds": round(sum(f["seconds"] for f in report["files"].values()), 1),
        "model_memory_mb": [m["memory_mb"] for m in models.get("running", []) if m["name"] == report["model"]],
        "persons": [{"name": p["full_name"], "pan": p["pan_masked"], "accounts": p["account_count"]} for p in persons],
    }
    text = json.dumps(report, indent=2, default=str)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(text, encoding="utf-8")
    print(json.dumps({"summary": report["summary"], "checks": report["checks"]}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
