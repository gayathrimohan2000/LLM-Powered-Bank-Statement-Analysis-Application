import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app.api.routes import (
    auth, cases, categories, dashboard, entities, files, prompts, reports, review, settings, system, transactions, workspaces,
)
from app.core.config import get_settings
from app.core.logging import configure_logging, request_id_var

s = get_settings()
configure_logging(s.json_logs)
log = logging.getLogger("app.request")
app = FastAPI(
    title="Bank Statement AI — API",
    version="1.0.0",
    description=(
        "Standalone, offline bank-statement analysis powered by a local LLM (Ollama).\n\n"
        "Authenticate with `POST /api/auth/login`, then send `Authorization: Bearer <token>` and "
        "`X-Workspace-ID: <workspace_id>` on every request. All figures are computed with SQL; "
        "the LLM never writes SQL or computes totals."
    ),
    docs_url="/api/docs" if s.api_docs_enabled else None,
    redoc_url="/api/redoc" if s.api_docs_enabled else None,
    openapi_url="/api/openapi.json" if s.api_docs_enabled else None,
)
app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=False,
                   allow_methods=["*"], allow_headers=["Authorization", "Content-Type", "X-Workspace-ID", "X-Case-ID"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    docs = request.url.path.startswith(("/api/docs", "/api/redoc"))
    if request.url.path.startswith("/api/") and not docs:
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if request.headers.get("x-forwarded-proto", request.url.scheme) == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Request id (taken from the proxy's X-Request-ID when sane, else generated) on every log line and response,
    plus one access-log line with status and duration. Never logs bodies, query strings or headers."""
    incoming = request.headers.get("x-request-id", "")
    rid = incoming if 8 <= len(incoming) <= 64 and incoming.replace("-", "").isalnum() else uuid.uuid4().hex
    token = request_id_var.set(rid)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        response = JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": rid})
    finally:
        request_id_var.reset(token)
    response.headers["X-Request-ID"] = rid
    if not request.url.path.startswith("/api/health"):
        log.info("%s %s %s %.0fms", request.method, request.url.path, response.status_code, (time.perf_counter() - started) * 1000,
                 extra={"request_id": rid, "status": response.status_code})
    return response


@app.exception_handler(OperationalError)
async def db_down(_: Request, exc: OperationalError):
    logging.getLogger(__name__).error("database error: %s", exc)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable; please retry shortly"})


@app.exception_handler(RequestValidationError)
async def validation(_: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "Invalid request", "errors": [
        {"loc": e.get("loc"), "msg": e.get("msg")} for e in exc.errors()]})


for r in (auth, workspaces, cases, files, entities, transactions, categories, review, dashboard, reports, settings, prompts, system):
    app.include_router(r.router, prefix="/api")
