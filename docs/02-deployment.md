# Deployment and operations

## 1. Services

| Service | Image | Purpose | Port (host) |
|---|---|---|---|
| `db` | postgres:16-alpine | All application data | 127.0.0.1:`POSTGRES_PORT` (5433) |
| `redis` | redis:7-alpine | Celery broker; no persistence, jobs are also tracked in `processing_jobs` | none |
| `backend` | ./backend | FastAPI; runs `alembic upgrade head` before starting | 127.0.0.1:`BACKEND_PORT` (8000) |
| `worker` | ./backend | Celery worker, queues `extraction` and `classification` | none |
| `frontend` | ./frontend | nginx serving the React build and proxying `/api` to the backend | `FRONTEND_PORT` (8080) |
| `ollama` (optional, profile `ollama`) | ollama/ollama | Local LLM if you don't run Ollama on the host | 127.0.0.1:11435 |

The database and API ports are bound to `127.0.0.1` only. Users reach the application through the frontend port. To expose it on a network, put a TLS-terminating reverse proxy in front of `FRONTEND_PORT`, and do not publish the other ports.

## 2. Configuration (`.env`)

`python scripts/generate_env.py [--model=NAME] [--force]` writes a `.env` with random secrets. Every variable:

| Variable | Default | Notes |
|---|---|---|
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | generated | |
| `POSTGRES_PORT` | 5433 | Host port, for admin tools only |
| `SECRET_KEY` | generated | Signs JWTs; changing it logs everyone out |
| `ENCRYPTION_KEY` | generated | Fernet key for PAN, account numbers, staged data and stored files. **Losing it loses that data.** |
| `FINGERPRINT_KEY` | generated | HMAC key for matching fingerprints. Changing it breaks duplicate and overlap detection for existing data |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | Use `http://ollama:11434` with the compose profile |
| `DEFAULT_LLM_MODEL` | `qwen2.5:7b` | Initial model for new workspaces; change later in AI settings |
| `LLM_TIMEOUT_SECONDS` | 300 | Default request timeout; also set per workspace |
| `MAX_UPLOAD_MB` | 25 | Per file. nginx allows a 520 MB request so that 20 files fit in one upload |
| `ALLOW_REGISTRATION` | true | Set to `false` after creating the first user |
| `CORS_ORIGINS` | localhost:8080, 5173 | Only needed for the Vite dev server |
| `FRONTEND_PORT` / `BACKEND_PORT` | 8080 / 8000 | |
| `WORKER_CONCURRENCY` | 2 | Parallel jobs. **Use 1 on CPU-only machines**: parallel jobs share one CPU and stop Ollama reusing its prompt cache, so each runs at less than half speed |
| `STALE_JOB_MINUTES` | 0 | On worker start, jobs still marked running and started more than this many minutes ago are re-queued (0 = all, correct for the single worker container). With several workers, set it above the longest job duration |
| `ENVIRONMENT` | production | |

## 3. Start, stop, upgrade

```bash
docker compose up -d --build        # start or upgrade (migrations run on backend start)
docker compose ps                   # status
docker compose logs -f worker       # processing logs (no statement content is logged)
docker compose down                 # stop (data stays in volumes)
```

**Database migrations.** These are Alembic revisions in `backend/alembic/versions`. Run `docker compose run --rm backend alembic current` to see the revision the database is on.

**Interrupted jobs.** When the worker starts, it re-queues jobs left in `running` state (see `STALE_JOB_MINUTES`). A job interrupted three times is marked failed for a person to look at. Processing is idempotent: finalised segments are skipped, transactions are unique per account by fingerprint, and categorisation commits after each batch, so a resumed job only does the missing work.

## 4. Backup and restore

```bash
# backup
docker compose exec -T db pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB" > backup.dump
docker run --rm -v bank-statement-ai_storage:/s -v "$PWD":/b alpine tar czf /b/storage.tgz -C /s .
cp .env env.backup        # store separately and securely – required to decrypt

# restore
docker compose exec -T db pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean < backup.dump
docker run --rm -v bank-statement-ai_storage:/s -v "$PWD":/b alpine tar xzf /b/storage.tgz -C /s
```

Uploaded files are stored Fernet-encrypted in the `storage` volume. They are needed for retries and for the "original statement" view. Deleting a file in the UI removes the file, its statements, and any transactions that no other statement supports.

## 5. Hardware sizing and model choice

All AI calls are local. Throughput depends almost entirely on the model and on whether a GPU is available.

| Setup | Model | Notes |
|---|---|---|
| NVIDIA GPU ≥ 8 GB VRAM | qwen2.5:7b | Recommended; a few seconds per LLM call |
| CPU, ≥ 16 GB RAM free for the stack | qwen2.5:7b | Works; tens of seconds per call |
| CPU, ~8 GB RAM (development laptop) | qwen2.5:3b | Usable for evaluation; lower accuracy and a non-commercial licence |

Measured results on the development machine (Intel i5-1334U, no CUDA GPU, 16 GB RAM, qwen2.5:3b) are in [evaluation/](evaluation/).

**Tuning in AI settings.**
- `batch_size`: transactions per classification request.
- `chunk_size_lines`: lines per text or OCR extraction request.
- `num_ctx`: context window. Larger values use more memory.
- `max_concurrency`: parallel LLM requests per worker.

On CPU, set `WORKER_CONCURRENCY=1` and `max_concurrency=1`. The worker log prints prompt and output tokens and seconds for every LLM call (`LLM <model> <schema>: …`), so you can check throughput directly.

Measured on the development laptop with qwen2.5:3b: a categorisation batch of 10 went from ~135 s to ~22 s after the classify-v2 prompt (short reasons, compact JSON). Grouping identical narrations means a 103-transaction statement needed far fewer model calls than transactions.

**GPU with the compose Ollama.** Add a GPU reservation to the `ollama` service:

```yaml
    deploy: {resources: {reservations: {devices: [{driver: nvidia, count: all, capabilities: [gpu]}]}}}
```

Alternatively, run Ollama natively on the host, which is what the default `OLLAMA_BASE_URL` expects.

## 6. Offline operation

After `docker compose build` and `ollama pull <model>`, nothing needs the internet:
- The Python and JavaScript dependencies are baked into the images.
- Tesseract's English data is installed in the backend image. Change `OCR_LANGUAGE` and add the language package to `backend/Dockerfile` for other languages.

To deploy on an air-gapped machine:
1. Save the images with `docker save`.
2. Copy Ollama's model directory.
3. Load both on the target machine.

## 7. Security checklist for a deployment

- [ ] `.env` generated with fresh secrets, readable only by the deploying user, and backed up securely
- [ ] `ALLOW_REGISTRATION=false` once the first owner exists
- [ ] TLS reverse proxy in front of `FRONTEND_PORT`; database, API and Ollama ports not exposed
- [ ] Ollama reachable only from the stack. It has no authentication of its own
- [ ] Regular `pg_dump` and storage-volume backups, plus a restore test
- [ ] Model licence verified for the intended use
- [ ] Optional: set a workspace data-retention period (`PATCH /api/workspaces/current`)

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `/api/health` shows `"llm": false` | Ollama is not running or not reachable at `OLLAMA_BASE_URL`. On Linux without Docker Desktop, `host.docker.internal` comes from `extra_hosts: host-gateway`, which is already configured. Ollama must listen on an address the containers can reach (`OLLAMA_HOST=0.0.0.0`) |
| Files stay `queued` | The worker is not running. Check `docker compose logs worker` |
| `Ollama not reachable` / timeouts on CPU | Use a smaller model, raise `request_timeout_seconds`, lower `batch_size` |
| `model "x" not found` | Run `ollama pull x` on the Ollama host |
| Port already allocated | Change `BACKEND_PORT` / `FRONTEND_PORT` / `POSTGRES_PORT` |
| A statement shows "needs review" | Open **Manual review**. Masked account numbers, unidentified holders and reconciliation mismatches deliberately wait for a person |
| Scanned PDF extracted poorly | OCR quality depends on the scan. Low-confidence pages produce a warning on the file. Correct the extraction through review, or re-upload a better scan |
