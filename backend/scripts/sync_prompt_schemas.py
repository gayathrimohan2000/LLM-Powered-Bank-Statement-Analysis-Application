"""Write each prompt file's output_schema from its Pydantic response contract (app/services/llm/schemas.py).

    python scripts/sync_prompt_schemas.py          # update files
    python scripts/sync_prompt_schemas.py --check  # exit 1 if any file is out of sync

Descriptions already edited in a file are kept. Files are written with a compact, readable layout."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.llm.prompt_registry import PROMPTS_DIR, _strip_descriptions  # noqa: E402
from app.services.llm.schemas import RESPONSE_MODELS, contract_schema  # noqa: E402


def dumps(obj, indent=0, width=130) -> str:
    """JSON with short containers kept on one line."""
    flat = json.dumps(obj, ensure_ascii=False)
    if len(flat) + indent <= width or not isinstance(obj, (dict, list)) or not obj:
        return flat
    pad, inner = " " * indent, " " * (indent + 2)
    if isinstance(obj, dict):
        items = [f"{inner}{json.dumps(k, ensure_ascii=False)}: {dumps(v, indent + 2, width)}" for k, v in obj.items()]
        return "{\n" + ",\n".join(items) + "\n" + pad + "}"
    items = [f"{inner}{dumps(v, indent + 2, width)}" for v in obj]
    return "[\n" + ",\n".join(items) + "\n" + pad + "]"


def main() -> int:
    check = "--check" in sys.argv
    stale = []
    for pid in RESPONSE_MODELS:
        path = PROMPTS_DIR / f"{pid}.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        contract = contract_schema(pid)
        if _strip_descriptions(doc.get("output_schema") or {}) == _strip_descriptions(contract):
            continue
        stale.append(pid)
        if not check:
            doc["output_schema"] = contract
            path.write_text(dumps(doc) + "\n", encoding="utf-8")
    print(("Out of sync: " if check else "Updated: ") + (", ".join(stale) or "none"))
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
