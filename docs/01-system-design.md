# Phase 1 — System Design

Standalone application. It shares no code, database or configuration with the Financial
Intelligence application or ED Tool.

## 1. Environment evaluation (performed 2026-12-15)

| Resource | Found | Consequence |
|---|---|---|
| CPU | Intel i5-1334U (10C/12T) | CPU-only inference |
| GPU | Intel Iris Xe (no CUDA/ROCm) | Ollama runs on CPU |
| RAM | 15.7 GB total, ~2 GB free at idle | 7B Q4 (~4.7 GB) fits only with other apps closed |
| Docker | 29.7, 8 GB / 12 CPUs allotted | Postgres, Redis, API, worker, frontend in containers |
| Ollama | 0.33.3, `qwen2.5:3b` pulled | Used for local verification runs |
| Host Python | 3.14 (too new for several wheels) | Backend runs in a `python:3.12-slim` image |

**Model decision.** `.env.example` defaults to `qwen2.5:7b` (the spec's initial model). Each
workspace can switch models in **AI Settings**, which lists the installed Ollama models and
can benchmark them. On this laptop `qwen2.5:3b` is the practical choice. On a machine with
16 GB free RAM or a GPU, use `qwen2.5:7b` or larger.

**Licensing (check before commercial distribution).** Qwen2.5-7B is Apache-2.0. Qwen2.5-3B
is released under the *Qwen Research License*, which does not allow commercial use. Use 3B
for evaluation only.

## 2. Assumptions

1. **Multi-tenancy.** A *workspace* is the isolation boundary. Each user belongs to one or more workspaces with a role (`owner`, `admin`, `analyst`, `reviewer`, `viewer`). Every API call selects its workspace with the `X-Workspace-ID` header. Inside a workspace, all statement data belongs to a *case* (`X-Case-ID`). Cases never share or merge data; see [07-case-management.md](07-case-management.md).
2. **Banks are global reference data.** A bank (SBI, HDFC…) is not owned by a workspace. Everything holding customer data is workspace-scoped.
3. **Logical statements.** One uploaded file can contain several logical statements, for example several Excel sheets or several account blocks in one JSON/XML file. Each one becomes a *segment*, staged and finalised independently.
4. **Account identity.** Only an unmasked account number is an identifier. Its identity key is `HMAC-SHA256(FINGERPRINT_KEY, workspace_id ‖ normalised number)`. A masked number (`XXXX1234`) or a missing one never auto-matches. The segment stays in staging until a reviewer links it to an account or confirms a new one.
5. **Person identity.** A person is reused only on (a) a PAN fingerprint match, (b) the same normalised name already holding the same verified account, or (c) the same normalised name **and** the same date of birth. A name match alone always creates a separate profile plus a "possible duplicate person" review item. The LLM's opinion is attached to that review item but never merges records by itself.
6. **Income and expense semantics** come from `categories.category_type` and the transaction direction, not from the amount sign:

   | category_type | credit counts as income | debit counts as expense |
   |---|---|---|
   | income (Salary) | yes | no |
   | business | yes | yes |
   | expense (Grocery, Education…) | no | yes |
   | liability (Loan & EMI) | no (a loan receipt is not income) | yes (EMI) |
   | cash, investment, transfer, refund, neutral | no | no (reported separately) |

   Confirmed own-account transfers are excluded from income and expenses when both legs' accounts are inside the dashboard scope.
7. **Currencies are never mixed.** KPIs are returned per currency. Charts are drawn for one selected currency, which defaults to the most frequent one in scope.
8. **Running balance proves direction.** When balances are present, balance arithmetic can correct a debit/credit direction guessed for a text-mode row. Amounts are never changed.
9. **OCR** uses Tesseract (`eng` by default, configurable) inside the worker image.
10. **Ollama runs on the host** by default (`host.docker.internal:11434`). An optional compose profile runs it in a container instead.

## 3. Gaps found in the requirements and how they are closed

| Gap | Resolution |
|---|---|
| `transactions` had no column guaranteeing that the statement belongs to the same account | Composite FK `(statement_id, account_id) → bank_statements(statement_id, account_id)` |
| Workspace isolation for link tables (account_holders, statements, transactions, classifications) | A `workspace_id` column on each, plus composite FKs `(x_id, workspace_id)` to the parent. A cross-workspace link is impossible at the database level |
| The subcategory must belong to the category | Composite FK `(subcategory_id, category_id) → subcategories` |
| Legitimate identical repeated transactions vs. overlap duplicates | The fingerprint includes the occurrence index of identical rows *within a statement*. Overlap matching consumes each existing transaction at most once |
| Statements in different formats for the same account (narration truncated differently) | Secondary matching on date + amount + direction, confirmed by running balance or reference. Weak matches are linked and sent to review |
| PAN lookup cannot work on randomised ciphertext | A separate `pan_fingerprint` (keyed HMAC) column |
| `bank_accounts.bank_id` when the bank is unknown | The segment is blocked in staging (`account_verification` review) |
| Reconciliation not specified | `bank_statements.reconciliation_status` checks opening + credits − debits = closing |
| Staged data contains PAN/account numbers | The entity payload in `extraction_staging` is Fernet-encrypted |
| Multi-line narrations in PDFs | A row with no date and no amount after a transaction is appended to the previous narration |
| Text-only PDFs or scanned pages with no ruled table | LLM chunked extraction. Each value must appear verbatim in the cited source line, otherwise it is rejected |
| Category direction rules | `categories.allowed_direction` (`debit`/`credit`/`both`) validates every LLM classification |
| Classification-cache privacy | The cache stores only a keyed hash of the normalised narration plus the result. Narrations and person-to-person transfer counterparties are never cached |

## 4. Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI[React + MUI + Redux Toolkit + ApexCharts]
  end
  subgraph Docker
    NG[Nginx static + /api proxy]
    API[FastAPI<br/>REST + Swagger]
    W[Celery worker<br/>extraction · LLM · classification · transfers]
    PG[(PostgreSQL 16)]
    RD[(Redis 7<br/>broker)]
    FS[[Encrypted-at-rest volume<br/>/data/storage]]
  end
  OL[Ollama on host<br/>qwen2.5]
  UI --> NG --> API
  API --> PG
  API --> RD
  API --> FS
  RD --> W
  W --> PG
  W --> FS
  W -- JSON-schema constrained /api/chat --> OL
  API -- chat / insights --> OL
```

**Key decisions**

* **The LLM understands, the backend decides.** The LLM returns JSON constrained by a schema
  (Ollama `format` = Pydantic JSON schema). Every value is validated: it must appear in the
  source text, match a regex (PAN, IFSC), belong to a whitelist (categories) or agree with
  balance arithmetic. The LLM never writes SQL. Chat questions become a typed `QueryPlan`
  that the backend runs as parameterised, read-only SQLAlchemy queries.
* **Structured files: the LLM maps, the parser reads.** For CSV/XLS(X)/JSON/XML the LLM sees
  only ~25 head rows and ~8 tail rows and returns a column mapping. A deterministic
  normaliser then applies it to every row, so original row numbers are kept and large files
  cost a constant number of LLM calls.
* **Unstructured text goes in chunks.** Text PDFs, OCR output and TXT are sent in
  line-numbered chunks (default 40 lines) with source line references.
* **Staging, then finalisation in one database transaction.** Each segment is validated in
  `extraction_staging`. Finalisation (entity resolution, statement, transactions, sources)
  runs in one database transaction and is idempotent through
  `UNIQUE(file_id, segment_index)` and `UNIQUE(account_id, transaction_fingerprint)`.
* **All money is `NUMERIC(20,4)`/`Decimal`.** Every dashboard figure comes from SQL
  aggregates, never from the LLM.

## 5. End-to-end workflow

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant API
  participant W as Worker
  participant LLM as Ollama
  participant DB as PostgreSQL
  U->>API: POST /files/upload (n files)
  API->>API: size/extension/magic-byte checks, SHA-256
  API->>DB: uploaded_files (+duplicate detection by hash)
  API->>W: process_file(file_id) per file (independent)
  W->>W: format parser → segments (rows/lines, page, row no.)
  Note over W,LLM: every LLM call = PromptManager.run(prompt_id, data):<br/>structured JSON prompt → Ollama (format = output schema)<br/>→ JSON Schema + Pydantic → retry → ai_call_logs
  W->>LLM: statement_structure → column_mapping (tables) / transaction_extraction (text, OCR)
  W->>LLM: personal_information, bank_account
  W->>W: ground every value in source, parse dates/amounts, balance chain
  W->>DB: extraction_staging (entities encrypted, prompt provenance)
  W->>LLM: relationship_identification (temporary refs only; backend validates)
  alt identifiable account
    W->>DB: resolve bank/account/person, statement, dedupe, transactions, sources (1 tx)
    W->>LLM: duplicate_identification for weak matches (opinion on the review)
  else masked/missing account
    W->>DB: manual_review_queue (account_verification)
  end
  W->>LLM: transaction_categorization (cache first) → subcategory_identification
  W->>DB: transaction_classifications (history, is_current, prompt tag)
  W->>LLM: own-account transfer judgement for rule-generated candidates
  W->>DB: transfer_matches / review items
  U->>API: dashboards, drill-down, chat, reports (SQL aggregates)
```

## 6. Entity relationship diagram

Every case-data table also carries `workspace_id` and `case_id`; composite foreign keys keep parent and child rows in the same case. The diagram shows the main ownership lines only.

```mermaid
erDiagram
  users ||--o{ workspace_members : "member of"
  workspaces ||--o{ workspace_members : has
  workspaces ||--o{ cases : has
  cases ||--o{ personal_information : owns
  cases ||--o{ bank_accounts : owns
  cases ||--o{ uploaded_files : owns
  cases ||--o{ upload_batches : "folder uploads"
  upload_batches ||--o{ uploaded_files : ""
  cases ||--o{ transactions : owns
  workspaces ||--o{ categories : owns
  workspaces ||--|| ai_model_settings : configures
  banks ||--o{ bank_accounts : "one-to-many"
  personal_information ||--o{ account_holders : ""
  bank_accounts ||--o{ account_holders : ""
  bank_accounts ||--o{ bank_statements : "one-to-many"
  uploaded_files ||--o{ bank_statements : "one-to-many"
  uploaded_files ||--o{ processing_jobs : "one-to-many"
  uploaded_files ||--o{ extraction_staging : "segments"
  bank_accounts ||--o{ transactions : "one-to-many"
  bank_statements ||--o{ transactions : "original import"
  transactions ||--o{ transaction_sources : ""
  bank_statements ||--o{ transaction_sources : "many-to-many"
  transactions ||--o{ transaction_classifications : history
  categories ||--o{ subcategories : ""
  categories ||--o{ transaction_classifications : ""
  subcategories ||--o{ transaction_classifications : ""
  transactions ||--o| transfer_matches : "debit leg"
  transactions ||--o| transfer_matches : "credit leg"
  cases ||--o{ manual_review_queue : ""
  workspaces ||--o{ audit_logs : ""
  cases ||--o{ category_suggestions : ""
  cases ||--o{ classification_cache : ""

  personal_information {
    uuid person_id PK
    uuid workspace_id FK
    varchar full_name
    text pan_number "Fernet"
    varchar pan_fingerprint "HMAC"
    date date_of_birth
    varchar verification_status
  }
  banks { uuid bank_id PK
    varchar bank_name UK
    varchar bank_code }
  bank_accounts {
    uuid account_id PK
    uuid workspace_id FK
    uuid bank_id FK
    text account_number "Fernet"
    varchar account_fingerprint "HMAC, unique per ws"
    varchar account_last4
    varchar verification_status
  }
  account_holders {
    uuid holder_id PK
    uuid person_id FK
    uuid account_id FK
    varchar ownership_type
  }
  uploaded_files { uuid file_id PK
    varchar file_hash
    varchar processing_status }
  bank_statements {
    uuid statement_id PK
    uuid account_id FK
    uuid file_id FK
    int segment_index
    date start_date
    date end_date
    numeric opening_balance
    numeric closing_balance
  }
  transactions {
    uuid transaction_id PK
    uuid account_id FK
    uuid statement_id FK "composite with account_id"
    date transaction_date
    numeric debit_amount
    numeric credit_amount
    numeric balance
    varchar transaction_fingerprint "unique per account"
  }
  transaction_sources { uuid source_id PK
    uuid transaction_id FK
    uuid statement_id FK
    int source_row_number
    jsonb original_record }
  categories { uuid category_id PK
    varchar category_name
    varchar category_type
    varchar allowed_direction }
  subcategories { uuid subcategory_id PK
    uuid category_id FK }
  transaction_classifications {
    uuid classification_id PK
    uuid transaction_id FK
    uuid category_id FK
    uuid subcategory_id FK "composite with category_id"
    numeric confidence_score
    bool is_current "partial unique"
  }
  transfer_matches { uuid transfer_id PK
    uuid debit_transaction_id FK
    uuid credit_transaction_id FK }
```

## 7. Folder structure

```
.
├── backend/
│   ├── app/
│   │   ├── api/routes/        # one router per resource
│   │   ├── core/              # config, security, crypto, deps, permissions
│   │   ├── db/                # engine, session, declarative base
│   │   ├── models/            # SQLAlchemy models (identity, finance, classification, ops)
│   │   ├── schemas/           # Pydantic API schemas
│   │   ├── services/
│   │   │   ├── extraction/    # format parsers + OCR → ExtractedDocument
│   │   │   ├── llm/           # Ollama client, Prompt Manager + registry, output schemas, legacy engine
│   │   │   └── *.py           # understanding, staging, ingestion, classification, transfers,
│   │   │                      # analytics, chat, insights, reports, review, audit
│   │   └── workers/           # Celery app + tasks
│   ├── prompts/               # structured JSON prompts (+ _meta: prompt meta-schema, platform policy)
│   ├── alembic/               # migrations
│   ├── scripts/               # sample generator, schema dump, LLM evaluation
│   └── tests/
├── frontend/                  # Vite + React + MUI + Redux Toolkit + ApexCharts
├── samples/                   # synthetic statements + ground truth
├── db/schema.sql              # generated CREATE TABLE script
├── docs/
├── docker-compose.yml
└── .env.example
```
