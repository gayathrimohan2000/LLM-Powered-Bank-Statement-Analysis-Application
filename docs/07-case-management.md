# Case management and case-level data isolation

A **case** is an independent container for one investigation or customer file. Everything extracted from the statements uploaded into a case belongs to that case and to no other:

- personal information
- bank accounts and account holders
- uploaded files and statements
- transactions and their source rows
- AI categorisation results, the classification cache and category suggestions
- own-account transfers
- review items
- processing jobs and staging data

Nothing is ever matched, mapped or merged across cases. The same customer, PAN, account number or even the identical statement file can exist in several cases. Each copy is processed and analysed independently.

These stay **workspace-wide** because they are configuration, not case data: users and roles, the category list, AI model settings and prompts.

## 1. Using cases

1. **Cases** is the start page (`/`). Each case card shows its case number (`CASE-000123`, unique and never reused or changed by a rename), its name and description, and counts of statements, transactions, accounts and people. It also shows the statement period, the last upload, active processing and open reviews.
2. **New case** creates a case and opens it. Names must be unique within the workspace, ignoring case.
3. **Open case** makes it the current case. The sidebar then shows the case pages: dashboard, upload, statements, transactions, accounts, people, AI categories, insights, assistant, review and reports. Every one of them shows only this case. The header shows the open case and switches between open cases.
4. **Rename / edit**, **Close / reopen** and **Delete** are on the card menu.
   - A closed case keeps all its data readable but refuses new uploads (HTTP 409) until it is reopened.
   - Delete removes the case and **all** its data, including stored files. You confirm by typing the case number. A case with running jobs cannot be deleted. Other cases are never affected.
5. **Case dashboard** (`/dashboard`) shows:
   - the case header and KPIs per currency
   - the people (personal information) and uploaded statements of the case, and its bank accounts
   - transactions, AI categorisation status, income and expenditure, category-wise spending and the other charts
   - a one-click consolidated Excel report

   The **Reports** page has every report type and format, all restricted to the case.

Roles: owner, admin and analyst can create, rename, close and reopen cases. Only owner and admin can delete a case. A viewer can open cases and read them.

## 2. Uploading files and folders

The Upload page always uploads into the open case. Without an open case the upload page is not reachable.

- **Choose files**, or drop files: each file is checked against the case. An identical file (same SHA-256) already active in this case is recorded as a *duplicate* and not processed.
- **Choose folder**, or drop a folder: every file in the folder **and its subfolders** is assigned to the case, with its path inside the folder (for example `Ravi/2024/jan/sbi.csv`). Everything extracted from those files inherits the same case ID. The folder is recorded as one *upload batch*. A large folder is sent in parts of at most 20 files that share the batch. For each file:

  | Outcome | When | Processed? |
  |---|---|---|
  | `new` | The content is not yet in the case | yes |
  | `modified` | A file with the same path exists in the case but its content changed | yes |
  | `skipped` | The identical content (same case ID + file hash) is already in the case | no, and no new file row |
  | `rejected` | Hidden or system file, unsupported type, too large or unreadable | no |

  Uploading the same folder again under the same case therefore processes only new and modified files. Uploading it under **another** case processes every file from scratch, because duplicate detection is keyed on **(case ID, file hash)** and never looks at other cases.

- **Duplicate transactions** are also prevented inside a case. When a new or modified file overlaps statements already in the case, the overlapping rows are linked to the existing transactions (`transaction_sources`) instead of being imported again. The same rows in another case are separate transactions.

API: `POST /api/files/upload` (files), `POST /api/files/upload-folder` (multipart `files` with the relative path as filename, optional `folder_name` and `batch_id` to continue a batch), `GET /api/files/batches`.

## 3. How isolation is enforced

Isolation does not depend on every query remembering a filter. It is enforced in four layers.

1. **Database.**
   - Every case-data table has `case_id NOT NULL` with a composite foreign key `(case_id, workspace_id) → cases` (`ON DELETE CASCADE`), so a row cannot belong to a case of another workspace.
   - Parent tables have a unique `(pk, case_id)`, and child tables reference it with composite foreign keys, for example `account_holders(person_id, case_id) → personal_information(person_id, case_id)`. PostgreSQL itself therefore refuses a link between rows of two cases: a holder, statement, transaction, source row, classification, transfer, job, staging row or review item.
   - The identity keys are unique **per case**: PAN fingerprint, account fingerprint, the active file hash, the classification-cache key and the pending suggestion.
2. **API.**
   - Every case endpoint requires the `X-Case-ID` header. The backend checks that the case exists in the caller's workspace: a missing header returns 422, a malformed one 400, and an unknown case or one from another workspace 404, so its existence is not disclosed.
   - Records are loaded with `get_in_workspace`, which also returns 404 for a record of another case. Asking for another case's transaction, person, account, statement or file by ID always returns 404.
3. **Session scope** (`app/core/case_scope.py`). After validation the request's database session is bound to the case.
   - A `do_orm_execute` hook adds `case_id = :case` to every ORM query on the 15 case-data models. This covers selects, counts, joins, sub-queries and bulk updates.
   - A `before_flush` hook stamps the case on new rows and raises `CaseScopeViolation` if a row of another case is written or a row is moved between cases.
   - Background jobs bind the same scope from `processing_jobs.case_id` before extraction and classification.
4. **Explicit filters.** Code that matches entities filters `case_id` explicitly as well: person and account resolution, similar-person and duplicate candidates, relationships, transfers, the classification cache and chat. Raw SQL (transfer detection, the change stamp) also filters the case itself.

**LLM requests.** Each request is built from the rows of one case only. The categorisation cache is per case, so a result learned in one case is never reused in another. Every call in `ai_call_logs` records its `case_id`. The model still runs locally, and the JSON prompts are unchanged.

`audit_logs.case_id` records which case an action belonged to; filter with `GET /api/audit-logs?case_id=…`.

## 4. Migration of existing data

Migration `03a1c5e9d2f4` preserves everything uploaded before cases existed.

- It creates one open case named **"Existing data"** for each workspace that holds data and assigns all of that workspace's rows to it.
- If the same file had been uploaded more than once in a workspace, the later active copies are marked `duplicate`, pointing to the earliest, so that the new (case, hash) rule holds. Their statements and transactions are kept.
- Workspaces without data get no case.
- The downgrade restores the workspace-level keys. The upgrade → downgrade → upgrade round trip is covered by `tests/test_migration_cases.py`.

Before it was applied to the running installation, the migration was run on a copy of the live database. All row counts and file statuses were unchanged afterwards (45 files, 287 transactions, 27 people, 29 accounts, 920 classifications), and every row had a case.

## 5. Tests

`tests/test_cases.py` (FakeLLM, real PostgreSQL):

- **The same two statements uploaded into two cases.**
  - Both are fully processed and neither is flagged as a duplicate of the other.
  - Both cases have identical, separate counts and share no row IDs. The same PAN and account fingerprint exist once in each case.
  - Every child row points to parents in its own case.
  - Both cases make the same LLM requests, so no cache is reused across them.
  - No "possible duplicate person" review is raised between the cases. Dashboards and reports are not doubled.
- Cross-case access by ID returns 404 for reads, edits, deletes and filters.
- Deleting a file, or a whole case, leaves the other case unchanged.
- An identical upload and an overlapping export are still deduplicated within a case.
- The database rejects a holder linking two cases, and the session scope rejects writing or reading another case's rows.
- Folder upload covers subfolder paths and the case ID on every derived row; a re-upload gives skipped, modified and new; hidden and unsupported files are rejected; the same folder in another case is processed; a batch can be continued across requests.
- Case CRUD covers unique numbers, name conflicts, closed cases refusing uploads, delete confirmation, audit, header validation and roles.

`tests/test_migration_cases.py` covers the data-preserving migration on a scratch database.
