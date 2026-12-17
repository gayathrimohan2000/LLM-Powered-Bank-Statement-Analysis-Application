"""Write docs/03-api.md from the application's OpenAPI schema (so the endpoint list never drifts from the code).

    python scripts/generate_api_doc.py [out.md]      default: ../docs/03-api.md
    python scripts/generate_api_doc.py --check       exit 1 if the file is out of date
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("ENABLE_API_DOCS", "true")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import app  # noqa: E402

HEADER = """# API reference

Generated from the code by `backend/scripts/generate_api_doc.py`; do not edit by hand.

## Conventions

- Base path `/api`. JSON in and out; file uploads are `multipart/form-data`.
- **Authentication:** `POST /api/auth/login` returns `access_token`; send `Authorization: Bearer <token>` on every other call.
  Tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES` (default 480) and are revoked at once by a password change,
  `POST /api/auth/logout-all` or deactivation. `GET /api/auth/me` returns a fresh token.
- **Workspace:** `X-Workspace-ID: <workspace_id>` on every workspace call (marked **W**).
- **Case:** `X-Case-ID: <case_id>` on every call that reads or writes statement data (marked **C**). The case must belong
  to the workspace; all data returned is restricted to it. See [07-case-management.md](07-case-management.md).
- **Errors:** `{"detail": "..."}` with 400 (bad input), 401 (not signed in / session ended), 403 (role lacks the permission),
  404 (not found, also for records of another workspace or case), 409 (conflict), 413 (too large), 422 (validation; `errors`
  lists the fields), 429 (too many sign-in attempts; see `Retry-After`), 500 (with a `request_id` to find the log line).
  Every response carries `X-Request-ID`.
- **Lists** take `page` (from 1) and `page_size` and return `{"items": [...], "total", "page", "page_size"}`.
- Interactive documentation is at `/api/docs` when `ENABLE_API_DOCS=true` (off in production by default).

## Example

```bash
TOKEN=$(curl -s localhost:8080/api/auth/login -H 'Content-Type: application/json' \\
  -d '{"email":"me@example.com","password":"..."}' | jq -r .access_token)
WS=$(curl -s localhost:8080/api/auth/me -H "Authorization: Bearer $TOKEN" | jq -r '.workspaces[0].workspace_id')
CASE=$(curl -s localhost:8080/api/cases -H "Authorization: Bearer $TOKEN" -H "X-Workspace-ID: $WS" \\
  -H 'Content-Type: application/json' -d '{"name":"Loan review — Mehta"}' | jq -r .case_id)
curl -s localhost:8080/api/files/upload -H "Authorization: Bearer $TOKEN" -H "X-Workspace-ID: $WS" -H "X-Case-ID: $CASE" \\
  -F files=@statement.pdf
curl -s "localhost:8080/api/dashboard/summary" -H "Authorization: Bearer $TOKEN" -H "X-Workspace-ID: $WS" -H "X-Case-ID: $CASE"
```

## Endpoints
"""


def render() -> str:
    spec = app.openapi()
    by_tag: dict[str, list[str]] = {}
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            headers = {p["name"].lower() for p in op.get("parameters", []) if p.get("in") == "header"}
            scope = ("C" if "x-case-id" in headers else "W" if "x-workspace-id" in headers else "")
            query = [p["name"] for p in op.get("parameters", []) if p.get("in") == "query"]
            summary = (op.get("summary") or op.get("operationId", "")).replace("|", "\\|")
            row = f"| `{method.upper()} {path}` | {scope} | {summary} | {', '.join(f'`{q}`' for q in query)} |"
            by_tag.setdefault((op.get("tags") or ["Other"])[0], []).append(row)
    out = [HEADER]
    for tag in sorted(by_tag):
        out += [f"\n### {tag}\n", "| Endpoint | Scope | Purpose | Query parameters |", "|---|---|---|---|", *by_tag[tag]]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    target = Path(__file__).resolve().parent.parent.parent / "docs" / "03-api.md"
    args = [a for a in sys.argv[1:] if a != "--check"]
    if args:
        target = Path(args[0])
    text = render()
    if "--check" in sys.argv:
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        sys.exit(0 if current == text else "docs/03-api.md is out of date: run scripts/generate_api_doc.py")
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target}")
