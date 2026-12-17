# API reference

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
TOKEN=$(curl -s localhost:8080/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"..."}' | jq -r .access_token)
WS=$(curl -s localhost:8080/api/auth/me -H "Authorization: Bearer $TOKEN" | jq -r '.workspaces[0].workspace_id')
CASE=$(curl -s localhost:8080/api/cases -H "Authorization: Bearer $TOKEN" -H "X-Workspace-ID: $WS" \
  -H 'Content-Type: application/json' -d '{"name":"Loan review — Mehta"}' | jq -r .case_id)
curl -s localhost:8080/api/files/upload -H "Authorization: Bearer $TOKEN" -H "X-Workspace-ID: $WS" -H "X-Case-ID: $CASE" \
  -F files=@statement.pdf
curl -s "localhost:8080/api/dashboard/summary" -H "Authorization: Bearer $TOKEN" -H "X-Workspace-ID: $WS" -H "X-Case-ID: $CASE"
```

## Endpoints


### AI settings

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/settings/ai` | W | Get Settings  |  |
| `PUT /api/settings/ai` | W | Update Settings |  |
| `GET /api/settings/ai/models` | W | Models installed in the local Ollama instance |  |
| `POST /api/settings/ai/test` | W | Round-trip a small structured request to the configured model |  |
| `POST /api/settings/ai/benchmark` | W | Benchmark category accuracy, latency and memory of the configured model |  |
| `GET /api/settings/ai/benchmarks` | W | Benchmarks |  |

### Authentication

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `POST /api/auth/register` |  | Register: creates a new account AND a new workspace owned by it (never access to an existing workspace). The first user can always register; later ones while ALLOW_REGISTRATION is true. |  |
| `POST /api/auth/login` |  | Sign in. After repeated failures the account (and, at a higher count, the client IP) is locked for a while. |  |
| `GET /api/auth/me` |  | Current user, a refreshed token and their workspaces |  |
| `POST /api/auth/change-password` |  | Change your password. Every other session of yours ends; the returned token replaces the current one. |  |
| `POST /api/auth/logout-all` |  | Sign out everywhere: every token issued so far stops working |  |

### Cases

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/cases` | W | Cases the caller may see (owners and admins: all of the workspace, optionally those of one member) | `search`, `status`, `user_id`, `page`, `page_size` |
| `POST /api/cases` | W | Create a case; it gets a unique case number |  |
| `GET /api/cases/{case_id}` | W | Get Case |  |
| `PATCH /api/cases/{case_id}` | W | Rename a case, change its description, or close / reopen it |  |
| `DELETE /api/cases/{case_id}` | W | Delete a case and ALL its data (people, accounts, statements, transactions, files) | `confirm` |
| `PUT /api/cases/{case_id}/members` | W | Owners and admins: set who may open the case (members of this workspace only; owners and admins always can) |  |

### Category management

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/categories` | W | List Categories | `include_inactive` |
| `POST /api/categories` | W | Create Category |  |
| `PATCH /api/categories/{category_id}` | W | Update Category |  |
| `DELETE /api/categories/{category_id}` | W | Delete an unused category (used ones can only be deactivated) |  |
| `POST /api/categories/{category_id}/subcategories` | W | Add Subcategory |  |
| `DELETE /api/categories/{category_id}/subcategories/{subcategory_id}` | W | Delete Subcategory |  |
| `GET /api/categories/suggestions` | C | AI-suggested categories awaiting approval | `status` |
| `POST /api/categories/suggestions/{suggestion_id}` | C | Decide Suggestion |  |

### Dashboards, insights & assistant

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/dashboard/options` | C | Selectable persons, banks, accounts, statements, categories and currencies |  |
| `GET /api/dashboard/summary` | C | KPIs (per currency) and all chart series for the selected scope | `chart_currency`, `person_id`, `bank_id`, `account_id`, `statement_id`, `category_id`, `subcategory_id`, `merchant`, `date_from`, `date_to`, `currency`, `direction`, `min_amount`, `max_amount`, `search`, `needs_review`, `uncategorized_only` |
| `GET /api/dashboard/accounts-profile` | C | Bank, holders, coverage and statement balances of every account in scope | `person_id`, `bank_id`, `account_id`, `statement_id`, `category_id`, `subcategory_id`, `merchant`, `date_from`, `date_to`, `currency`, `direction`, `min_amount`, `max_amount`, `search`, `needs_review`, `uncategorized_only` |
| `GET /api/dashboard/categories` | C | AI category dashboard with subcategories, trends, merchants and review counts | `chart_currency`, `person_id`, `bank_id`, `account_id`, `statement_id`, `category_id`, `subcategory_id`, `merchant`, `date_from`, `date_to`, `currency`, `direction`, `min_amount`, `max_amount`, `search`, `needs_review`, `uncategorized_only` |
| `POST /api/insights` | C | Database-computed facts plus an LLM-written narrative | `person_id`, `bank_id`, `account_id`, `statement_id`, `category_id`, `subcategory_id`, `merchant`, `date_from`, `date_to`, `currency`, `direction`, `min_amount`, `max_amount`, `search`, `needs_review`, `uncategorized_only` |
| `POST /api/chat` | C | Ask a question; the answer's figures come from read-only database queries |  |

### Jobs, audit & health

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/jobs` | C | List Jobs | `job_status`, `file_id`, `page`, `page_size` |
| `GET /api/jobs/{job_id}` | C | Get Job |  |
| `POST /api/jobs/{job_id}/cancel` | C | Cancel Job |  |
| `POST /api/jobs/{job_id}/retry` | C | Create a new job of the same type (idempotent processing) |  |
| `GET /api/audit-logs` | W | Audit Logs | `action`, `case_id`, `page`, `page_size` |
| `GET /api/changes` | C | A cheap stamp that changes whenever the data changes (pages poll it to refresh live); with X-Case-ID only that case's data counts |  |
| `GET /api/health` |  | Database, queue and local LLM availability |  |

### Manual review

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/review` | C | List Reviews | `status`, `review_type`, `file_id`, `page`, `page_size` |
| `GET /api/review/stats` | C | Open review items per type |  |
| `GET /api/review/{review_id}` | C | Get Review |  |
| `POST /api/review/{review_id}/resolve` | C | Approve / reject / correct a review item. Allowed actions are listed on each item. |  |

### Personal information, accounts & statements

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/persons` | C | List Persons | `search`, `verification_status`, `page`, `page_size` |
| `GET /api/persons/{person_id}` | C | Get Person |  |
| `PATCH /api/persons/{person_id}` | C | Correct personal details (marks the record verified) |  |
| `GET /api/persons/{person_id}/accounts` | C | Person Accounts |  |
| `POST /api/persons/{person_id}/reveal` | C | Reveal the full PAN (admin only, audited) |  |
| `GET /api/banks` | C | List Banks |  |
| `GET /api/accounts` | C | List Accounts | `bank_id`, `person_id`, `verification_status`, `page`, `page_size` |
| `GET /api/accounts/{account_id}` | C | Get Account |  |
| `PATCH /api/accounts/{account_id}` | C | Update Account |  |
| `POST /api/accounts/{account_id}/holders` | C | Link a (joint) holder to an account |  |
| `DELETE /api/accounts/{account_id}/holders/{holder_id}` | C | Remove Holder |  |
| `POST /api/accounts/{account_id}/reveal` | C | Reveal the full account number (admin only, audited) |  |
| `GET /api/statements` | C | List Statements | `account_id`, `file_id`, `bank_id`, `page`, `page_size` |
| `GET /api/statements/{statement_id}` | C | Get Statement |  |

### Prompt management

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/settings/ai/prompts` | W | All structured prompts with their active version |  |
| `GET /api/settings/ai/prompts/{prompt_id}` | W | Active and default prompt documents plus version history |  |
| `POST /api/settings/ai/prompts/validate` | W | Validate a prompt document without saving it |  |
| `POST /api/settings/ai/prompts/{prompt_id}/versions` | W | Save a new custom version (optionally activate it) |  |
| `POST /api/settings/ai/prompts/{prompt_id}/versions/{version_id}/activate` | W | Activate (restore) a saved custom version |  |
| `POST /api/settings/ai/prompts/{prompt_id}/restore-default` | W | Deactivate custom versions; the file default is used again |  |
| `POST /api/settings/ai/prompts/{prompt_id}/test` | W | Run a prompt (active, saved or draft) on sample input with the local model |  |
| `GET /api/settings/ai/prompts/{prompt_id}/tests` | W | Recent test runs of a prompt |  |
| `GET /api/settings/ai/call-stats` | W | LLM call statistics per prompt and version (validity, retries, tokens, time) | `hours` |

### Reports & exports

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/reports/export` | C | Export ALL records matching the scope (person-, account-, statement-, category-wise via filters) | `report_type`, `format`, `person_id`, `bank_id`, `account_id`, `statement_id`, `category_id`, `subcategory_id`, `merchant`, `date_from`, `date_to`, `currency`, `direction`, `min_amount`, `max_amount`, `search`, `needs_review`, `uncategorized_only` |

### Transactions & classification

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `GET /api/transactions` | C | Search transactions (server-side filters, sorting, pagination) | `sort`, `order`, `person_id`, `bank_id`, `account_id`, `statement_id`, `category_id`, `subcategory_id`, `merchant`, `date_from`, `date_to`, `currency`, `direction`, `min_amount`, `max_amount`, `search`, `needs_review`, `uncategorized_only`, `page`, `page_size` |
| `GET /api/transactions/{transaction_id}` | C | Transaction with original source rows, classification history and transfer link |  |
| `POST /api/transactions/{transaction_id}/classification` | C | Manually set the category (becomes the current, manually verified classification) |  |
| `POST /api/transactions/reclassify` | C | Queue AI categorisation for unclassified (or selected) transactions; manual ones are never touched |  |

### Uploaded statements

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `POST /api/files/upload` | C | Upload one or more statements into the selected case; each file is validated and processed independently |  |
| `POST /api/files/upload-folder` | C | Upload a folder (with subfolders) into the selected case: unchanged files are skipped, new and modified files processed |  |
| `GET /api/files/batches` | C | Upload batches (files and folders) of the selected case | `page`, `page_size` |
| `GET /api/files` | C | List Files | `status_filter`, `search`, `batch_id`, `page`, `page_size` |
| `GET /api/files/status` | C | Live status for several files (upload screen polling) | `ids` |
| `GET /api/files/{file_id}/status` | C | File Status |  |
| `POST /api/files/{file_id}/retry` | C | Re-run extraction (idempotent: finalised segments are skipped) |  |
| `POST /api/files/{file_id}/cancel` | C | Cancel |  |
| `DELETE /api/files/{file_id}` | C | Delete a file and its statements; transactions also proven by other statements are kept |  |

### Workspaces & Users

| Endpoint | Scope | Purpose | Query parameters |
|---|---|---|---|
| `POST /api/workspaces` |  | Create Workspace |  |
| `PATCH /api/workspaces/current` | W | Rename the workspace or set its data-retention period |  |
| `GET /api/workspaces/current/members` | W | Members with their role and the number of this workspace's cases they can open as a case member |  |
| `POST /api/workspaces/current/members` | W | Add a user to the workspace (creates the account if the email is new) |  |
| `PATCH /api/workspaces/current/members/{member_id}` | W | Update Member |  |
| `DELETE /api/workspaces/current/members/{member_id}` | W | Remove Member |  |
