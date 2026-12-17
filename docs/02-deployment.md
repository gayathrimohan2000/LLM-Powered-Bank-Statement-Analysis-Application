# Deployment and operations

## 1. Services

| Service | Image | Purpose | Port (host) |
|---|---|---|---|
| `db` | postgres:16-alpine | All application data | 127.0.0.1:`POSTGRES_PORT` (5433) |
| `redis` | redis:7-alpine | Celery broker; no persistence, jobs are also tracked in `processing_jobs` | none |
| `backend` | ./backend | FastAPI; runs `alembic upgrade head` before starting | 127.0.0.1:`BACKEND_PORT` (8000) |
| `worker` | ./backend | Celery worker, queues `extraction` and `classification` | none |
| `frontend` | ./frontend | nginx serving the React build and proxying `/api` to the backend | `FRONTEND_PORT` (8080) |
| `backup` | postgres:16-alpine | Scheduled database dump and archive of the uploaded files into `BACKUP_DIR` (§4) | none |
| `ollama` (optional, profile `ollama`) | ollama/ollama | Local LLM if you don't run Ollama on the host | 127.0.0.1:11435 |

Every service restarts automatically after a crash or reboot (`restart: unless-stopped`) and keeps at most 30 MB of logs. `backend`, `worker`, `frontend`, `db` and `redis` have health checks; `docker compose ps` shows their state.

All ports are bound to `127.0.0.1`, so the application can only be reached from this machine. To serve other machines, use HTTPS (§3a). Never publish the database, API, Redis or Ollama ports.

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
| `ALLOW_REGISTRATION` | true | Anyone can register, and each registration creates a new, separate workspace owned by that person. People join an existing workspace only when its owner or an admin adds them. Set `false` for a closed installation, where only the first user can register |
| `ENABLE_API_DOCS` | empty | Empty = interactive docs at `/api/docs` on in development, off in production. `true` turns them on |
| `API_WORKERS` | 2 | API processes |
| `LOGIN_MAX_FAILURES_PER_ACCOUNT` / `LOGIN_LOCKOUT_MINUTES` | 5 / 15 | After this many failed sign-ins an account is locked for this long (counted in Redis; a client IP is locked after 30) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 480 | Session length. Sessions also end at once on password change, "sign out everywhere" and deactivation |
| `BACKUP_DIR` / `BACKUP_INTERVAL_HOURS` / `BACKUP_KEEP_DAYS` | ./backups / 24 / 14 | Scheduled backups (§4) |
| `FRONTEND_BIND` | 127.0.0.1 | Interface the HTTP site listens on. Leave it; use HTTPS for network access |
| `CORS_ORIGINS` | localhost:8080, 5173 | Only needed for the Vite dev server |
| `FRONTEND_PORT` / `BACKEND_PORT` | 8080 / 8000 | |
| `WORKER_CONCURRENCY` | 2 | Parallel jobs. **Use 1 on CPU-only machines**: parallel jobs share one CPU and stop Ollama reusing its prompt cache, so each runs at less than half speed |
| `STALE_JOB_MINUTES` | 0 | On worker start, jobs still marked running and started more than this many minutes ago are re-queued (0 = all, correct for the single worker container). With several workers, set it above the longest job duration |
| `ENVIRONMENT` | production | In production the backend refuses to start with weak or malformed keys (`SECRET_KEY`/`FINGERPRINT_KEY` shorter than 32 characters or equal, an invalid `ENCRYPTION_KEY`, `CORS_ORIGINS=*`), logs one JSON object per line and hides the API docs |

## 3. Start, stop, upgrade

```bash
docker compose up -d --build        # start or upgrade (migrations run on backend start)
docker compose ps                   # status
docker compose logs -f worker       # processing logs (no statement content is logged)
docker compose down                 # stop (data stays in volumes)
```

**Database migrations.** These are Alembic revisions in `backend/alembic/versions`. Run `docker compose run --rm backend alembic current` to see the revision the database is on.

**Interrupted jobs.** When the worker starts, it re-queues jobs left in `running` state (see `STALE_JOB_MINUTES`). A job interrupted three times is marked failed for a person to look at. Processing is idempotent: finalised segments are skipped, transactions are unique per account by fingerprint, and categorisation commits after each batch, so a resumed job only does the missing work.

### 3a. HTTPS for access from other machines

1. Put the certificate chain and key in `./certs/fullchain.pem` and `./certs/privkey.pem`. They can come from your internal CA or from Let's Encrypt via your own tooling; `certs/` is git-ignored.
2. In `.env`, set `CORS_ORIGINS=https://<host name>`.
3. Start with the HTTPS override:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.tls.yml up -d --build
   ```

nginx then listens on 443 (TLS 1.2/1.3, HSTS) and redirects port 80 to HTTPS. Bind it to one interface with `HTTPS_BIND`/`HTTP_BIND` if the machine has several, and allow only 443 (and 80 for the redirect) in the firewall.

**Headers.** The site sends a strict Content-Security-Policy (same-origin scripts only), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer` and a Permissions-Policy. API responses are `no-store`. nginx overwrites `X-Forwarded-For` with the real client address, which the backend uses for throttling and the audit log. On Docker Desktop (Windows, macOS) the port mapping hides client addresses: every client appears as the Docker gateway (for example `172.26.0.1`). The per-IP sign-in limit is then shared by all users, and the audit log shows that address. The per-account lockout is unaffected. On a Linux Docker host the real addresses come through.

**Logs and tracing.** Each request gets an `X-Request-ID`, which nginx passes on and the backend returns. It appears on every log line of that request, so an error message shown to a user can be traced in `docker compose logs backend`. In production, logs are JSON lines ready for a log collector. Statement content, query strings and request bodies are never logged.

## 4. Backup and restore

**Scheduled backups.** The `backup` service writes `db-<time>.dump` (pg_dump custom format, verified with `pg_restore --list`) and `storage-<time>.tar.gz` (the encrypted uploaded files) to `BACKUP_DIR` every `BACKUP_INTERVAL_HOURS`. Backups older than `BACKUP_KEEP_DAYS` are deleted. A failure is logged as `BACKUP FAILED` in `docker compose logs backup`.

```bash
docker compose run --rm backup sh /backup.sh once     # one backup now
docker compose logs backup                            # history
```

Copy `BACKUP_DIR` to another disk or machine regularly: a backup on the same disk does not survive the disk.

**The keys are not in the backup.** Keep a copy of `.env` somewhere separate and secure. Without the same `ENCRYPTION_KEY` and `FINGERPRINT_KEY`, the encrypted fields and files in a backup cannot be read, and duplicate detection breaks.

**Restore.** This replaces all current data. It asks you to type `RESTORE`.

```bash
./scripts/restore.sh backups/db-<time>.dump backups/storage-<time>.tar.gz
```

Test a restore on a spare machine from time to time; an untested backup is not a backup.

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

- [ ] `.env` generated with fresh secrets (`scripts/generate_env.py`), readable only by the deploying user, and a copy stored securely elsewhere
- [ ] `ENVIRONMENT=production` (the backend then refuses weak keys and hides the API docs)
- [ ] `ALLOW_REGISTRATION` chosen deliberately: `true` lets anyone create their own separate workspace; `false` closes registration after the first user
- [ ] For network access, HTTPS (§3a) with a valid certificate; database, API, Redis and Ollama ports not exposed
- [ ] Ollama reachable only from the stack. It has no authentication of its own
- [ ] `backup` service running; `BACKUP_DIR` copied off the machine; a restore tested
- [ ] Each user signs in with their own account; admins review the audit log (**Users & Audit**)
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
