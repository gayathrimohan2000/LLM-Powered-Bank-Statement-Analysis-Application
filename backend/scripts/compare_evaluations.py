"""Side-by-side markdown comparison of two evaluate_llm.py reports (e.g. legacy text prompts vs JSON prompts).

    python scripts/compare_evaluations.py docs/evaluation/e2e_legacy_text_prompts.json docs/evaluation/e2e_json_prompts.json

Prints markdown tables to stdout. Numbers are copied from the reports; nothing is estimated.
"""
from __future__ import annotations

import json
import sys


def frac(v):
    """'35/45 (78%)' -> (35, 45)."""
    if not isinstance(v, str) or "/" not in v:
        return None
    a, b = v.split(" ")[0].split("/")
    return (int(a), int(b)) if a.isdigit() and b.isdigit() else None


def pct(t):
    return f"{100 * t[0] / t[1]:.0f}%" if t and t[1] else "—"


def row(label, a, b, better="higher"):
    fa, fb = frac(a), frac(b)
    delta = ""
    if fa and fb and fa[1] and fb[1]:
        d = 100 * fb[0] / fb[1] - 100 * fa[0] / fa[1]
        delta = f"{d:+.0f} pp"
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and a:
        delta = f"{100 * (b - a) / a:+.0f}%"
    return f"| {label} | {a if a is not None else '—'} | {b if b is not None else '—'} | {delta} |"


def main() -> int:
    old, new = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:3])
    so, sn = old["summary"], new["summary"]
    out = ["| Metric | Legacy text prompts | Structured JSON prompts | Change |", "|---|---|---|---|"]
    for k in sorted(set(so["metadata_accuracy"]) | set(sn["metadata_accuracy"])):
        out.append(row(f"Metadata: {k}", so["metadata_accuracy"].get(k), sn["metadata_accuracy"].get(k)))
    for k, label in (("transaction_recall", "Transaction extraction recall"), ("category_accuracy", "Category accuracy"),
                     ("subcategory_accuracy", "Subcategory accuracy"), ("qa_plan_accuracy", "Q&A plan accuracy")):
        out.append(row(label, so.get(k), sn.get(k)))
    for k in sorted(set(old.get("relationships", {})) | set(new.get("relationships", {}))):
        a, b = old.get("relationships", {}).get(k), new.get("relationships", {}).get(k)
        out.append(row(f"Relationship: {k}", json.dumps(a) if isinstance(a, dict) else a, json.dumps(b) if isinstance(b, dict) else b))
    do, dn = old.get("duplicates", {}), new.get("duplicates", {})
    out.append(row("Weak-duplicate pairs judged correctly", f"{do.get('correct', 0)}/{do.get('pairs', 0)}", f"{dn.get('correct', 0)}/{dn.get('pairs', 0)}"))
    out.append(row("Alt-export new rows correct", do.get("new_rows_correct"), dn.get("new_rows_correct")))
    for k in sorted(set(old.get("checks", {})) | set(new.get("checks", {}))):
        out.append(row(f"Check: {k}", old["checks"].get(k), new["checks"].get(k)))
    mo, mn = old.get("manual_review", {}), new.get("manual_review", {})
    out.append(row("Transactions flagged for manual review", f"{mo.get('classification_needs_review')}/{mo.get('transactions')}",
                   f"{mn.get('classification_needs_review')}/{mn.get('transactions')}"))
    to, tn = old.get("llm_totals") or {}, new.get("llm_totals") or {}
    for k, label in (("calls", "LLM calls"), ("failed", "Failed calls (no valid JSON after retries)"), ("attempts", "Attempts incl. retries"),
                     ("json_valid_first_attempt_pct", "Valid JSON on first attempt %"), ("json_valid_final_pct", "Valid JSON after retries %"),
                     ("prompt_tokens", "Prompt tokens"), ("output_tokens", "Output tokens")):
        out.append(row(label, to.get(k), tn.get(k)))
    out.append(row("LLM time (s, sum of calls)", round(to.get("duration_ms", 0) / 1000, 1) if to else None,
                   round(tn.get("duration_ms", 0) / 1000, 1) if tn else None))
    out.append(row("Wall time, file processing (s)", so.get("total_seconds"), sn.get("total_seconds")))
    out.append(row("Person profiles created", len(so.get("persons", [])), len(sn.get("persons", []))))
    print("\n".join(out))

    print("\n| Prompt | Engine | Calls | Valid 1st | Failed | Avg s | Tokens in | Tokens out |\n|---|---|---|---|---|---|---|---|")
    for rep in (old, new):
        for r in rep.get("llm_calls") or []:
            c = int(r["calls"]) or 1
            print(f"| {r['prompt_id']} | {r['engine']} | {r['calls']} | {r['first_attempt_ok']} | {r['failed']} | "
                  f"{int(r['duration_ms']) / c / 1000:.1f} | {r['prompt_tokens']} | {r['output_tokens']} |")

    print("\n| File | Legacy | JSON |\n|---|---|---|")
    for f in sorted(set(old["files"]) | set(new["files"])):
        fo, fn = old["files"].get(f, {}), new["files"].get(f, {})
        def desc(e):
            if not e:
                return "—"
            c = e.get("comparison") or {}
            return f"{e.get('status')} · {e.get('seconds')} s · found {c.get('found', '—')}/{c.get('expected', '—')} · cat {c.get('category_correct', '—')}/{c.get('category_total', '—')}"
        print(f"| {f} | {desc(fo)} | {desc(fn)} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
