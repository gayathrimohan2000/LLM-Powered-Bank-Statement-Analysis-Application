# How the AI is used: structured JSON prompts, validation and safety rules

The application treats the LLM as an untrusted assistant. The LLM proposes structure, labels, matches and wording. Deterministic code validates every proposal and computes every number that is stored or displayed. The LLM never sees database IDs, never creates tables and never writes SQL.

All inference goes to the local Ollama server at `OLLAMA_BASE_URL`. No statement data is sent to an external API.

## 1. Architecture

```
backend/prompts/*.json          one structured prompt per operation (the file defaults)
backend/prompts/_meta/          prompt.schema.json (meta-schema) + policy.json (platform rules, not editable)
prompt_versions (table)         per-workspace custom versions edited in AI Settings → Prompts
        │
        ▼
app/services/llm/prompt_registry.py   loads + validates prompt documents, renders messages
app/services/llm/prompt_manager.py    PromptManager.run(prompt_id, data): input check → render → Ollama
                                      → JSON Schema check → Pydantic check → retry → log
app/services/llm/client.py            Ollama /api/chat with `format` = output_schema, retries, timeouts, tokens
ai_call_logs (table)                  every call: prompt id + version, model + digest, status, attempts, tokens, time
```

Each prompt is a JSON document with these fields: `prompt_id`, `version`, `title`, `role`, `objective`, `context`, `instructions`, `input_schema`, `output_schema`, `validation_rules`, `examples`, `error_handling`. Optional fields are `description`, `prompt_options` and `changelog`. `_meta/prompt.schema.json` defines the document format. `input_schema` and `output_schema` are real JSON Schema (Draft 2020-12).

**How one call works** (`PromptManager.run`):

1. Resolves the active template: the workspace's active custom version if it is still valid, otherwise the file default.
2. Normalises the input (JSON round-trip) and validates it against `input_schema`. Invalid input is not sent: it raises `PromptInputError` and is logged as `input_invalid`.
3. Renders two messages:
   - **System message:** compact JSON with role, objective, context, instructions, validation rules, the model-facing part of error handling, the platform policy and the examples marked `include_in_prompt`.
   - **User message:** `{"task": "<prompt_id>", "input": {...}}`.
4. Sends both to Ollama with `format` set to `output_schema`, so decoding is constrained to the schema.
5. Validates the reply with JSON Schema (`Draft202012Validator`) and then with the Pydantic contract in `app/services/llm/schemas.py`.
6. On invalid JSON, a schema violation or a Pydantic error, retries up to `max_retries` times. The error is fed back to the model. If the reply is still invalid it raises `LLMInvalidResponse`, which carries the raw reply and the token counts.
7. Writes an `ai_call_logs` row in a separate session, so a later rollback cannot lose it. The row records the prompt version and the model version, so stored results can be traced. Classifications also store the prompt tag (e.g. `transaction_categorization@1.0.0`).

**Schemas are a locked contract.** Each `output_schema` must equal the Pydantic model, ignoring descriptions; `scripts/sync_prompt_schemas.py --check` is run in CI by `tests/test_prompts.py`. A custom version may change the text fields, `context`, `error_handling` and `examples`. It may not change `input_schema` or `output_schema`. Every example must validate against both schemas. Because of these rules, an admin can edit a prompt in the UI without any Python change, and the edit cannot break the code that consumes the output.

**Batching and timeouts.** `BaseEngine.run_batched` splits large inputs: categorisation uses `batch_size`, text extraction uses `chunk_size_lines`, and duplicate judgement uses 10 pairs. A failed batch becomes a review item, and the other batches continue. If the model is unavailable the job stops. The timeout and retry count are per-workspace settings.

## 2. The prompts and what the backend does with each answer

| prompt_id | Used in workflow step | Input (after redaction) | What deterministic code does with the answer |
|---|---|---|---|
| `statement_structure` | 1 · identify structure | Numbered first rows/lines of a segment | Picks the header row; it must be one of the supplied rows. The layout hint is passed on |
| `column_mapping` | 2 · map columns | Header cells + sample rows + layout hint | Each mapped header must fuzzy-match a real header. The parser then reads every row: amounts, dates, sign conventions, balance chain |
| `personal_information` | 3 · holders | Header/footer lines | Values must appear in the source text, or they become NULL. PAN is pattern-checked |
| `bank_account` | 4 · account | Header/footer lines | Bank, account number, IFSC, period and balances are grounded and pattern-checked. Balances are reconciled |
| `transaction_extraction` | 5 · text/OCR rows | Numbered lines in chunks, column headings, layout | Dates and amounts must be on the cited line. Direction is proven by the balance movement. More than 20% bad rows → review |
| `relationship_identification` | 6 · people ↔ accounts | Holders as `h1…`, candidate persons as `p1…` (PAN/DOB given only as same/different/unknown), candidate accounts as `a1…` | `relationships.validate_suggestions` drops invented refs, PAN/DOB contradictions, mismatched bank+last4 and joint ownership without evidence. The surviving suggestions are **advisory**: shown on reviews and used for ownership type. People are never merged automatically |
| `duplicate_identification` | 7 · weak duplicates | Pairs `d1…` with date, amount, direction and redacted narrations | The opinion is attached to the duplicate review. It never deletes or merges rows. If any pair is judged different, the review priority is raised |
| `transaction_categorization` | 8 · category | Distinct narration patterns (redacted), direction, amount | Category and subcategory must exist and belong together, and the direction must be allowed. The merchant must appear in the narration. Low confidence → review. **Amounts are never touched** |
| `subcategory_identification` | 9 · subcategory | Transactions categorised without a subcategory, plus that category's subcategories | The subcategory must belong to the category, otherwise it stays empty |
| `own_account_transfer` | 10 · transfers | SQL candidate pairs: same amount, ±3 days, accounts sharing a verified holder | Confirmed only with confidence ≥ `transfer_threshold` **and** strong evidence. Otherwise → `uncertain_transfer` review |
| `financial_insights` | 11 · insights | Facts computed by SQL, already formatted | Narrative is shown beside the facts. If it fails, the facts are still shown |
| `question_planning` | 11 · Q&A | The question + known person, bank and category names | Typed plan → fixed read-only SQLAlchemy queries. Unknown names answer "not found" |
| `answer_explanation` | 11 · Q&A | The question, the plan and the query result | Shown beside the result table |
| `connection_test` | settings | A fixed ping | Used by "Test connection" |

The model only sees temporary refs (`h1`, `p1`, `a1`, `d1`, `t0`). The backend maps them back to real rows. An unknown ref is rejected.

## 3. Prompt-injection defence

Statement content, including narrations, header text and file names, is untrusted.

1. **Separation.** Document content travels only inside the user message's `input` object, as JSON. Instructions travel only in the system message. `_meta/policy.json` adds the untrusted-input policy to every prompt, and a custom version cannot remove it.
2. **Constrained output.** Ollama decodes against `output_schema`. JSON Schema and Pydantic validate the reply again, and nothing in it is ever executed.
3. **Grounding.** Extracted values that do not appear in the source are dropped.
4. **The LLM has no authority over numbers.** Amounts, balances and dates come from the parser. Totals come from SQL.
5. **Label validation.** A debit can never become "Salary", whatever the narration says.
6. **No SQL from the model.** The chat model fills in a typed plan.

`samples/10_Injection_Test.csv`, `tests/test_pipeline.py::test_07` and `tests/test_llm_live.py::test_injection_in_narration_is_ignored` (run against the real model) exercise this path.

## 4. Data minimisation

`redact_for_llm` (`app/core/crypto.py`) removes the following from narrations before categorisation, transfer judgement and duplicate judgement:
- e-mail addresses
- PAN-like tokens
- runs of six or more digits

Structure, metadata and text/OCR extraction must see the document as written. Everything stays on the local Ollama server, and PAN and account numbers are encrypted as soon as they are validated. The relationship prompt never receives a PAN or DOB value, only whether two values are the same. Every LLM request is built from the data of one case only, and the categorisation cache is kept per case, so nothing learned in one case is reused in another ([07-case-management.md](07-case-management.md)). `ai_call_logs` stores the case, counts, timings and versions, never content. Prompt test runs store the test input that an admin typed in.

## 5. Prompt Management (AI Settings → Prompts)

Anyone in the workspace can view prompts. Owners and admins (permission `manage_prompts`) can also:

- edit role, objective, instructions, validation rules, `context` and `error_handling` in the form, or the whole document in the JSON tab
- **Validate** against the meta-schema and the schema lock
- **Test** a draft or the active version with an example or their own input on the local model. The test shows the validated output, the raw response, a field-by-field comparison with the expected output, processing time, tokens and attempts. Free-text fields are shown but not scored, and confidence matches within ±0.25
- **Save** as a new version (`1.0.0-custom.N`), **activate** any saved version, or **restore** the file default
- see LLM call statistics per prompt version: calls, first-attempt validity, failures, average time and tokens

Custom versions belong to one workspace. Every save, activation, restore and test is audited. API endpoints (`/api/settings/ai/…`): `GET prompts`, `GET prompts/{id}`, `POST prompts/validate`, `POST prompts/{id}/versions`, `POST prompts/{id}/versions/{vid}/activate`, `POST prompts/{id}/restore-default`, `POST prompts/{id}/test`, `GET prompts/{id}/tests`, `GET call-stats`.

**Prompt engine.** AI Settings → Model → *Prompt engine* can switch a workspace to `legacy_text`: the previous plain-text prompts, frozen in `legacy_prompts.py` and replayed by `legacy_engine.py` behind the same interface. It exists only to compare old and new prompts on the same data and model; see `docs/06-prompt-comparison-report.md`.

## 6. Thresholds and settings (per workspace)

| Setting | Default | Effect |
|---|---|---|
| `review_threshold` | 0.70 | Classifications below this confidence are marked for review |
| `transfer_threshold` | 0.75 | Minimum confidence for an automatically confirmed own-account transfer (strong evidence is also required) |
| `temperature` | 0.0 | A prompt can override it with `prompt_options.temperature` |
| `batch_size` / `chunk_size_lines` | 10 / 40 | Request sizes |
| `max_retries` / `request_timeout_seconds` | 2 / 300 | Retries after an invalid reply / per-request timeout |
| `enable_cache` | on | Reuse confident, non-personal classifications for identical narration patterns |
| `prompt_engine` | `json` | `legacy_text` only for A/B comparison |

## 7. Changing or adding a prompt in code

1. Text-only change: edit `backend/prompts/<id>.json`, bump `version` and add a `changelog` entry. You can also do it in the UI as a workspace version.
2. Output shape change: update the Pydantic model in `app/services/llm/schemas.py` (and `RESPONSE_MODELS` for a new prompt), then run `python scripts/sync_prompt_schemas.py` to rewrite `output_schema`. Update the examples to match.
3. Run `pytest tests` (the fake LLM implements every prompt) and `LIVE_LLM=1 pytest tests/test_llm_live.py` against the real model.
4. Run `scripts/evaluate_llm.py` and compare with the previous report.

Stored classifications keep their prompt tag. Manually verified records are never changed by re-runs.
