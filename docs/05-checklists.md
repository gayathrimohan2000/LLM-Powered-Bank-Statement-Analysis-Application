# Implementation and testing checklists

Status as of 2026-12-16. ✅ means implemented and covered by an automated test or a recorded verification. ⚠️ means implemented with a stated limitation. ⏳ means not done yet.

## 1. Implementation checklist by phase

### Phase 1: design
- ✅ Environment evaluation, assumptions, gaps, architecture, workflow, ER diagram and folder structure ([01-system-design.md](01-system-design.md))

### Phase 2: database
- ✅ 28 tables: the 13 required plus users/workspaces/members, banks, subcategories, suggestions, cache, staging, jobs, review queue, audit, benchmarks, prompt versions, prompt test runs, AI call logs, cases and upload batches ([db/schema.sql](../db/schema.sql))
- ✅ No table per person, bank, account or file. Composite foreign keys enforce workspace isolation and statement/account consistency at the database level
- ✅ Alembic migration: upgrade, downgrade and upgrade round trip verified; `alembic check` reports no drift
- ✅ Encrypted PAN, account numbers and stored files (Fernet); keyed fingerprints for matching

### Phase 3: ingestion
- ✅ CSV / XLS / XLSX / JSON / XML / text PDF / scanned PDF (Tesseract OCR) / TXT; multi-file upload; type detection by content
- ✅ Several accounts or statements per file (sheets, JSON/XML record lists, text segments)
- ✅ LLM structure mapping and metadata extraction with grounding checks; NULL when absent
- ✅ Deterministic row parsing: sign conventions, Dr/Cr, continuation lines, balance-chain check, reconciliation
- ✅ Per-file status, progress, cancel, retry (idempotent) and safe delete
- ✅ Errors are reported per file. One bad file does not affect the others
- ✅ Protection: XXE/DTD blocked, password-protected PDFs reported, size and count limits, path-traversal guard

### Phase 4: entity resolution and duplicates
- ✅ Person resolution: PAN, then account and name, then name and DOB; similar names only create a review
- ✅ Masked account numbers never used as identifiers; such statements go to `account_verification` review
- ✅ Exact duplicate file detection; overlap detection (fingerprint, strong match, weak match → review)
- ✅ Joint accounts (several holders per account)

### Phase 5: AI categorisation
- ✅ 23 seeded categories with subcategories, editable per workspace
- ✅ Batch LLM classification with confidence, reason, merchant and channel; validated against the taxonomy, direction and grounding
- ✅ Review threshold; suggestions for unknown categories; keyed classification cache without narration text
- ✅ Manual classification is never overwritten; history is kept (`is_current`)
- ✅ Own-account transfer detection with evidence rules; uncertain cases go to review

### Phase 6: analytics API
- ✅ Consolidated / person / bank / account / statement / category views, filtered by date and currency
- ✅ KPIs per currency; no cross-currency sums
- ✅ Income and expenses follow category semantics; confirmed internal transfers are excluded
- ✅ Category drill-down down to the original source rows
- ✅ Chat: typed plan, fixed read-only SQL, explanation built only from the result
- ✅ Insights: facts computed by SQL, narrative by the LLM
- ✅ Reports: 5 types × 4 formats; all matching rows; CSV formula-injection guard; exports audited

### Phase 7: frontend
- ✅ 15 screens: login/registration, overview, upload, statements, persons, accounts, transactions, AI categories, insights, review, assistant, category management, reports, AI settings, users/audit/jobs
- ✅ Charts follow one palette and fixed series order, show a legend only for two or more series, have tooltips and a table view for every chart, and support light and dark modes
- ✅ Server-side pagination, sorting and filtering; transaction drawer with the original statement rows and classification history
- ✅ Production build (`npm run build`), served by nginx with CSP and security headers
- ⚠️ Verified by building, serving and checking routes, plus API tests. There is no automated browser test suite yet. Manual click-through is listed in §3

### Phase 8: security and operations
- ✅ JWT auth, bcrypt, login throttling; 5 roles with a permission map; workspace isolation (404 for non-members)
- ✅ Reveal endpoints (full PAN or account number) are admin-only and audited; masking everywhere else
- ✅ Audit log for uploads, deletions, reviews, classifications, settings, member changes and exports
- ✅ Prompt-injection defence (see [04-ai-and-prompts.md](04-ai-and-prompts.md))
- ✅ Workspace data retention (beat task every 6 hours, safe deletion, audited)
- ✅ Stale-job recovery on worker start; Docker Compose with health checks; non-root backend container
- ✅ Works offline after images are built and the model is pulled

### Phase 9: tests, samples and documentation
- ✅ Synthetic samples covering every format and edge case, with `ground_truth.json`
- ✅ 62 automated tests (§2)
- ✅ `scripts/evaluate_llm.py`: real-model evaluation against the ground truth
- ✅ README, deployment, API, AI/prompts and checklist documents

### Phase 10: structured JSON prompt architecture
- ✅ 14 structured JSON prompts in `backend/prompts/` (role, objective, context, instructions, input/output JSON Schema, validation rules, examples, error handling), validated against `_meta/prompt.schema.json`
- ✅ Output schemas locked to the Pydantic contracts (`scripts/sync_prompt_schemas.py --check`, run by the tests)
- ✅ Central Prompt Manager: input validation, rendering, Ollama `format` = output schema, JSON Schema + Pydantic validation, retry with error feedback, batching, timeouts, per-call log of prompt and model version, tokens and time (`ai_call_logs`)
- ✅ Every LLM call in the application goes through the Prompt Manager (structure, mapping, holders, account, text extraction, relationships, duplicates, category, subcategory, transfers, insights, Q&A, connection test)
- ✅ New steps: relationship identification and duplicate judgement. Both are advisory, use temporary refs only and are validated by the backend; the LLM never creates IDs, tables or SQL
- ✅ Prompt Management UI (AI settings → Prompts): view, edit, validate, test against expected output with raw response, time and tokens; per-workspace versions; activate and restore; admin-only editing; audited
- ✅ Migration `02c7d9e4a1b0` (prompt_versions, prompt_test_runs, ai_call_logs, prompt_engine, staging provenance): upgrade/downgrade verified, `alembic check` clean
- ✅ Legacy text prompts kept as a frozen baseline engine for A/B comparison ([06-prompt-comparison-report.md](06-prompt-comparison-report.md))
- ✅ Live-model tests (`tests/test_llm_live.py`, opt-in)

### Phase 11: case management and folder upload ([07-case-management.md](07-case-management.md))
- ✅ `cases` table (unique case number from a sequence, unique name per workspace, open/closed) and `upload_batches`
- ✅ `case_id` on every case-data table, with composite foreign keys to the case and between parent and child rows of the same case; identity keys (PAN, account, file hash, cache key, pending suggestion) unique per case
- ✅ Every case API requires and validates `X-Case-ID`; a request's session is scoped to the case automatically (reads filtered, foreign writes refused); workers bind the job's case
- ✅ Matching, duplicate detection, transfers, relationships, chat and LLM categorisation use only the case's data; the classification cache is per case; `ai_call_logs` and `audit_logs` record the case
- ✅ Folder upload with subfolders; re-upload skips identical (case, hash) files and processes new or modified ones; hidden and system files rejected; closed cases refuse uploads
- ✅ UI: Cases start page (create, open, rename, close/reopen, delete with typed confirmation); case switcher; case pages available only with an open case; case dashboard with people, statements and report download; folder upload with an outcome summary
- ✅ Migration `03a1c5e9d2f4` keeps existing data in one "Existing data" case per workspace. It was verified on a copy of the live database (identical counts and statuses), and the round trip is tested
- ✅ Tests: `test_cases.py` (13) and `test_migration_cases.py` (1)

### Phase 12: production hardening
- ✅ Production start-up refuses weak or malformed keys and `CORS_ORIGINS=*`; API docs off and registration closed by default
- ✅ Sign-in lockout per account and per IP, shared through Redis; unknown and known accounts answer alike
- ✅ Revocable sessions (`users.token_version`, migration `04b8e2f6c3d1`): password change, sign out everywhere and deactivation end every token at once; change-password UI
- ✅ Request ids, JSON logs in production, no stack traces in responses, CSP and other security headers, HSTS on HTTPS
- ✅ Restart policies, log rotation, health checks for every service, scheduled verified backups with retention, restore script
- ✅ HTTPS variant (`docker-compose.tls.yml`, `nginx-tls.conf`); nginx sets the real client IP
- ✅ All known dependency vulnerabilities fixed (pip-audit, npm audit: none), including FastAPI/Starlette, PyJWT, cryptography, Pillow, python-multipart and React Router
- ✅ Error boundary and lazy-loaded pages (main bundle 199 kB → 39 kB)
- ✅ CI workflow; generated API reference ([03-api.md](03-api.md))

### Phase 13: per-user case access
- ✅ Registration creates a new workspace owned by the registrant; workspaces never share cases
- ✅ `case_members` (migration `05c4a7d2e9f1`, existing access preserved): owners and admins see all cases; others see only cases they created or were given
- ✅ Manage access on the case card; per-member case filter for owners and admins; member case counts and a role table on the Users page
- ✅ Access checked by the `X-Case-ID` dependency, so every case endpoint follows it; removing or demoting a member takes effect at once
- ✅ Menus, pages and buttons follow the role: `/auth/me` returns `permissions` per workspace; hidden menu items, "Not available for your role" on guarded pages, role re-read every 2 minutes and on focus
- ✅ Tests: `test_case_access.py` (7)

## 2. Automated test checklist (`pytest tests` → 113 passed, 27 live-model tests skipped)

| Area | Tests |
|---|---|
| Crypto, masking, fingerprints, redaction | `test_units.py` |
| Amount, date and Excel-serial parsing; header resolution; balance chain; reconciliation | `test_units.py` |
| Parsers: CSV with preamble, delimiter detection, XLSX, JSON, XML (XXE blocked), text PDF, OCR PDF, TXT | `test_units.py` |
| LLM output validation (grounding, PAN/IFSC patterns, direction, subcategory membership) | `test_units.py` |
| Single CSV end to end; KPIs equal ground truth | `test_pipeline.py::test_01` |
| Duplicate upload rejected | `test_02` |
| Overlapping statement: only new rows are added | `test_03` |
| JSON / XML joint / PDF / TXT; same name with a different PAN kept separate | `test_04` |
| Merge with confirmation, then own-account transfer detected and excluded | `test_05` |
| Masked scanned PDF → OCR → account verification review → finalised | `test_06` |
| Prompt injection cannot change an amount or a category | `test_07` |
| Multi-currency totals are never mixed | `test_08` |
| Dashboard totals match the source data exactly | `test_09` |
| Category drill-down | `test_10` |
| Manual classification survives AI reclassification | `test_11` |
| Reports export all rows | `test_12` |
| Chat figures come from the database | `test_13` |
| Insights | `test_14` |
| Workspace isolation | `test_15` |
| Case isolation: identical statements in two cases, cross-case 404s, case deletion, in-case duplicates, database-level link rejection | `test_cases.py` |
| Folder upload: subfolders, skipped / modified / new on re-upload, another case processed independently | `test_cases.py` |
| Case migration keeps existing data | `test_migration_cases.py` |
| Per-user case access, workspace separation, member removal and demotion | `test_case_access.py` |
| Production configuration, sign-in lockout, session revocation, token forgery, headers | `test_security.py` |
| RBAC (viewer cannot upload or export) | `test_16` |
| Invalid LLM output → failed file → retry recovers, idempotently | `test_17` |
| Safe deletion keeps transactions proven elsewhere | `test_18` |
| Retention deletes only expired files of that workspace | `test_19` |
| Interrupted jobs are re-queued on worker start, then failed after the attempt limit | `test_20` |
| Identical narrations grouped; generic ones never | `test_units.py` |
| Text mode recovers amounts from the source line when the model omits them (replay of real qwen2.5:3b output) | `test_units.py` |

The pipeline tests use the deterministic, test-only `FakeLLM`. They prove the system's logic and safety rules, not model quality. Model quality is measured in §4.

## 3. Manual UI acceptance checklist

- [ ] Register, log in and switch the light/dark theme
- [ ] Access: register two users (two separate workspaces, each sees only its own cases); as owner add an analyst and a viewer; the analyst creates a case the viewer cannot see; give the viewer access (Manage access) and confirm they can read but not upload; filter Cases by member
- [ ] Cases: create two cases; upload the same statement into both; each dashboard shows only its own data; rename, close (upload refused), reopen and delete one (typed case number); the other is unchanged
- [ ] Upload a folder with subfolders; upload it again (all unchanged files skipped); change one file and add one, then upload again (one modified, one new)
- [ ] Upload all samples at once; watch per-file progress; the duplicate is flagged
- [ ] Overview: KPIs per currency; every chart toggles to its table; clicking a category bar opens filtered transactions
- [ ] Person / bank / account / statement views change all figures
- [ ] AI Categories: category → subcategory → merchant → transaction → original row
- [ ] Review: resolve one item of each type shown; the dashboard updates
- [ ] Transactions: search, sort, filter, manual correction, re-run AI on a selection
- [ ] Assistant: example questions answer with tables that match the dashboards
- [ ] Reports: each type in each format opens correctly and contains all rows
- [ ] AI settings: test connection; run benchmark; change model
- [ ] AI settings → Prompts: open each prompt; edit an instruction; Validate; Test with an example (see output, raw response, comparison, time, tokens); Save & activate; restore the default; confirm a viewer sees no edit buttons
- [ ] Users: add a viewer and confirm they cannot upload, export or see the audit log

## 4. Real-model evaluation

See [06-prompt-comparison-report.md](06-prompt-comparison-report.md) for the latest real-model results and the old-vs-new prompt comparison. The raw JSON reports are written to `docs/evaluation/`.

## 5. Acceptance status and known limitations

Production readiness is **not** claimed until the manual UI checklist (§3) has been completed and a production-grade model (qwen2.5:7b or better) has been evaluated on the target hardware.
