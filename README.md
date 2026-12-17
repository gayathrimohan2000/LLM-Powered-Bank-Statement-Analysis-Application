# Bank Statement AI

A standalone, offline application that reads bank statements in many formats and works out their structure with a local LLM. It stores personal, account, statement and transaction data in a normalised PostgreSQL schema and categorises every transaction. Dashboards, drill-downs, reports and a chat assistant all draw on figures the database computes; the AI never does the arithmetic.

It does not use or depend on any other application. All AI inference runs on a local [Ollama](https://ollama.com) server, and no statement data leaves the machine.

| Layer | Technology |
|---|---|
| UI | React 18, Material UI 6, Redux Toolkit, ApexCharts, Axios (Vite build, served by nginx) |
| API | FastAPI, SQLAlchemy 2, Pydantic 2, Alembic |
| Database | PostgreSQL 16 |
| Background processing | Celery 5 + Redis 7 |
| Document processing | Pandas, OpenPyXL/xlrd, PyMuPDF, Tesseract OCR, defusedxml |
| AI | Ollama, any local model. Default: Qwen 2.5 7B Instruct. Configurable per workspace |
| Deployment | Docker Compose |

## What it does

**Cases.** All work happens inside a *case*, with a unique case number such as `CASE-000123`. Each case is an independent container for one investigation or customer file. Its people, accounts, statements, transactions and AI categories are never matched or merged with another case, so the same customer, PAN, account or statement can be analysed in several cases independently. Create, open, rename, close and delete cases on the **Cases** start page. Each case has its own dashboard and reports. See [docs/07-case-management.md](docs/07-case-management.md).

**Users and access.** Whoever registers gets a new, private workspace and is its owner. Owners and admins add members with a role (admin, analyst, reviewer or viewer), and the role decides what each member may do. Owners and admins see every case of their workspace and can filter the cases by member. Other members see only the cases they created or were given access to. Workspaces never see each other's data.

**Folder upload.** Upload single files or a whole folder, subfolders included, into the open case. Every file and everything extracted from it gets the case ID. Uploading the same folder again into the same case skips unchanged files (duplicate detection by case ID + file hash) and processes only new or modified ones.

**Input formats.** Upload CSV, XLS, XLSX, JSON, XML, text PDFs, scanned PDFs (OCR) and TXT. Several files can be uploaded at once, and one file may hold several accounts or statements. Each file shows its own live status.

**Structured JSON prompts.** Every AI step uses its own versioned JSON prompt in `backend/prompts/`. Each prompt has a role, an objective, instructions, an input and an output JSON Schema, validation rules, examples and error handling. A central Prompt Manager validates the input, sends the prompt to the local model with the output schema as a decoding constraint, validates the reply with JSON Schema and Pydantic, retries invalid answers and logs the prompt and model version of every call. Admins can view, edit, validate, test, version, activate and restore prompts under **AI settings → Prompts**, with no Python change.

**Statement understanding.** The LLM reads the header and a sample of rows and maps the layout: which column is the date, the debit and so on. Deterministic code then applies that mapping to every row. For unstructured text and OCR output, the LLM extracts transactions in chunks. Every value the LLM returns must appear in the source document, or it is discarded, and every result is validated with Pydantic. Missing values stay `NULL`, never invented.

**Normalised storage.** One table per entity type, never one per file or person. PAN and account numbers are encrypted, and keyed fingerprints are used for matching.

**Entity resolution.**
- People are matched by PAN, then by account and name, then by name and date of birth.
- Similar names alone only raise a review item; they are never merged automatically. The LLM gives an opinion (same person or not, with a reason) using only temporary refs, and the backend rejects any suggestion that contradicts PAN, DOB or account evidence.
- A masked account number is never treated as a unique identifier.

**Duplicates and overlap.**
- An identical file upload within the same case is detected.
- Rows that overlap with an earlier statement are linked to the existing transaction rather than duplicated.
- Weak matches go to review, with the LLM's same/different opinion for each pair. The AI never deletes or merges transactions.

**AI categorisation.**
- Uses 23 editable categories, each with subcategories and merchant extraction.
- The LLM returns a confidence score and a reason.
- Each result is checked against the allowed direction, the subcategory membership and the merchant grounding.
- Anything below the threshold goes to review. Unknown categories become suggestions for you to approve.
- A transaction you have verified manually is never overwritten by a later AI run.

**Own-account transfers.** Transfers between accounts of the same person are detected and excluded from income and expense totals.

**Dashboards.**
- Six views: consolidated, person, bank, account, statement and category.
- Each view offers KPIs per currency and 10 charts, each with a table view.
- The drill-down path is Category → Subcategory → Merchant → Transaction → original statement row.

**AI assistant and insights.** The model turns a question into a typed, read-only query plan. The plan is executed by fixed SQL, and the model only explains the result.

**Manual review.** Ten review types, each with its own actions. Every decision is written to the audit log.

**Reports.** Transactions, monthly, category, income/expense and consolidated reports in Excel, CSV, JSON or PDF. Every export includes all matching rows, not one page.

**Security.**
- Sign-in lockout after repeated failures, sessions revoked at once on password change, "sign out everywhere" or deactivation, and registration closed after the first user.
- Role-based access with five roles, isolation between workspaces, and isolation between cases enforced by the database (composite foreign keys), the API (`X-Case-ID` validated on every case request) and an automatic per-request query scope.
- Sensitive fields are encrypted at rest. Revealing a full PAN or account number requires the admin role and is audited.
- Defences against prompt injection, formula injection in CSV exports, XXE in XML uploads and path traversal.

## Requirements

- Docker Desktop or Docker Engine with Compose v2, and at least 8 GB of memory available to Docker.
- [Ollama](https://ollama.com/download) on the host, or the optional `ollama` compose profile.
- RAM for the model: about 6 GB free for `qwen2.5:7b`, or about 3 GB for `qwen2.5:3b`.
- Optional: an NVIDIA GPU. CPU-only inference works but is slow; see [docs/02-deployment.md](docs/02-deployment.md).

## Install and run

```bash
# 1. Pull a model once (this is the only step that needs the internet)
ollama pull qwen2.5:7b          # or: ollama pull qwen2.5:3b on machines with < 8 GB free RAM

# 2. Create .env with freshly generated secrets (never overwrites an existing .env)
python scripts/generate_env.py                    # default model qwen2.5:7b
python scripts/generate_env.py --model=qwen2.5:3b # or choose the model

# 3. Build and start everything (migrations run automatically)
docker compose up -d --build

# 4. Open the app and register the first user (it becomes owner of its workspace)
#    http://localhost:8080
```

| URL | What |
|---|---|
| http://localhost:8080 | Web application |
| http://localhost:8080/api/docs | Interactive OpenAPI documentation |
| http://localhost:8080/api/health | Database, queue and LLM health |

If port 8000 or 8080 is already in use, set `BACKEND_PORT` or `FRONTEND_PORT` in `.env`.

**Back up `.env`.** Losing `ENCRYPTION_KEY` makes the encrypted PAN and account numbers unreadable. Changing `FINGERPRINT_KEY` breaks duplicate detection for data that already exists.

After the first registration, set `ALLOW_REGISTRATION=false` and add further users under **Users & audit**.

## Trying it with the sample statements

`samples/` contains synthetic statements, with made-up people and numbers, that exercise every path:

- CSV, XLSX, text PDF, JSON, XML and TXT
- a scanned PDF with a masked account number
- a USD account
- an exact duplicate upload
- an overlapping month
- the same name with a different PAN
- a joint account
- a prompt-injection narration
- an alternative export of an earlier month from a different bank template (weak duplicates)
- a second person at another bank, with unknown merchants
- a statement with no account holder named

The expected results are in `samples/ground_truth.json`. Create a case, then upload them on the **Upload** page (files or the whole `samples` folder), or run the automated evaluation against the real model:

```bash
docker compose run --rm -v "$PWD/samples:/samples:ro" -v "$PWD/docs/evaluation:/out" backend \
  python scripts/evaluate_llm.py --base http://backend:8000/api --samples /samples --out /out/report.json \
  [--prompt-engine json|legacy_text] [--only 01,02]
```

The report covers extraction, metadata, categories and subcategories, relationships, duplicates, Q&A plans, insights, manual-review rate, JSON validity, retries, tokens and time. `--prompt-engine legacy_text` replays the previous plain-text prompts on the same model for an A/B comparison; see [docs/06-prompt-comparison-report.md](docs/06-prompt-comparison-report.md).

To regenerate the samples, run `docker compose run --rm -v "$PWD/samples:/samples" backend python scripts/generate_samples.py /samples`.

## Tests

The tests use a dedicated `bsa_test` database, created and migrated with Alembic for each run. They run Celery in eager mode and use a deterministic, test-only fake LLM, so they need no model.

```bash
docker compose up -d db redis
docker compose run --rm -v "$PWD/backend:/app" -v "$PWD/samples:/samples:ro" backend python -m pytest tests -q
```

| Suite | Covers |
|---|---|
| `tests/test_units.py` | Crypto, masking, amount/date parsing, header mapping, balance chain, reconciliation, every parser including real Tesseract OCR, XXE blocking, the formula-injection guard and LLM output validation |
| `tests/test_pipeline.py` | End to end through the HTTP API: every format, duplicates and overlap, person resolution, masked-account review, categorisation and the review threshold, manual verification surviving reclassification, transfers, dashboard totals checked against ground truth, currency separation, reports exporting all rows, chat, RBAC, workspace isolation, prompt injection and deletion |
| `tests/test_cases.py` | Case management and isolation: identical statements in two cases stay independent (no shared rows, no cross-case matching, duplicate flags or cache reuse, no doubled dashboards), cross-case access returns 404, case deletion, in-case duplicate prevention, database-level cross-case link rejection, folder upload (subfolders, re-upload skips unchanged files, modified and new files processed, other case processed independently), case CRUD and roles |
| `tests/test_migration_cases.py` | The case migration keeps all pre-existing data, in one "Existing data" case per workspace (upgrade, downgrade, upgrade) |
| `tests/test_security.py` | Production configuration checks (weak keys refused, docs and registration closed by default), sign-in lockout, no account enumeration, password change and "sign out everywhere" revoking tokens, deactivation, forged and malformed tokens, request id and security headers |
| `tests/test_prompts.py` | Every prompt file against the meta-schema and the Pydantic contract, rendering, input rejection, schema enforcement and retry, Prompt Management API (edit, validate, test, activate, restore, RBAC, workspace isolation, audit), relationship validation (invented refs rejected, joint accounts, a missing holder), weak duplicates, subcategory pass, call statistics and the legacy engine |
| `tests/test_llm_live.py` | **Real local model** (skipped unless `LIVE_LLM=1`): every prompt example, prompt injection, unknown merchants, a missing holder, exact amounts, no invented refs, off-topic questions |

Run the live-model tests with:

```bash
docker compose run --rm -e LIVE_LLM=1 -v "$PWD/backend:/app" backend python -m pytest tests/test_llm_live.py -q
```

CI (`.github/workflows/ci.yml`) runs these tests, the frontend build, `pip-audit` and `npm audit`, the prompt-schema and API-reference checks, and validates and builds the images on every push.

The fake LLM is used only by the tests. Real model quality is measured separately with `scripts/evaluate_llm.py`; see [docs/evaluation/](docs/evaluation/).

## Changing the model

Go to **AI settings**, pick any model installed in Ollama, and use **Test connection** and **Run benchmark** to compare accuracy, latency and memory. New jobs use the new model immediately. Every classification records the model name and version and the prompt version.

**Licensing.** Check a model's licence before any commercial distribution:
- Qwen2.5-7B-Instruct is Apache-2.0.
- Qwen2.5-3B-Instruct is under the Qwen Research License, which is non-commercial.

## Documentation

| Document | Contents |
|---|---|
| [docs/01-system-design.md](docs/01-system-design.md) | Environment evaluation, assumptions, architecture, workflow, ER diagram, folder structure |
| [docs/02-deployment.md](docs/02-deployment.md) | Deployment, configuration, HTTPS, logging, scheduled backups and restore, hardware sizing, security checklist, troubleshooting |
| [docs/03-api.md](docs/03-api.md) | API reference generated from the code: conventions, an example, every endpoint |
| [docs/04-ai-and-prompts.md](docs/04-ai-and-prompts.md) | Structured JSON prompts, Prompt Manager, Prompt Management UI, validation, safety rules |
| [docs/05-checklists.md](docs/05-checklists.md) | Implementation and testing checklists, acceptance status, known limitations |
| [docs/06-prompt-comparison-report.md](docs/06-prompt-comparison-report.md) | Test report: legacy text prompts vs structured JSON prompts on the same data and model |
| [docs/07-case-management.md](docs/07-case-management.md) | Cases, folder upload, how case isolation is enforced, migration of existing data |
| [db/schema.sql](db/schema.sql) | The generated PostgreSQL schema |
