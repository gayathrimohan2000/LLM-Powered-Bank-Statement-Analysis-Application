import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app.api.routes import (
    auth, cases, categories, dashboard, entities, files, prompts, reports, review, settings, system, transactions, workspaces,
)
from app.core.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

s = get_settings()
app = FastAPI(
    title="Bank Statement AI — API",
    version="1.0.0",
    description=(
        "Standalone, offline bank-statement analysis powered by a local LLM (Ollama).\n\n"
        "Authenticate with `POST /api/auth/login`, then send `Authorization: Bearer <token>` and "
        "`X-Workspace-ID: <workspace_id>` on every request. All figures are computed with SQL; "
        "the LLM never writes SQL or computes totals."
    ),
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)
app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=False,
                   allow_methods=["*"], allow_headers=["Authorization", "Content-Type", "X-Workspace-ID", "X-Case-ID"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/") and not request.url.path.startswith("/api/docs"):
        response.headers.setdefault("Cache-Control", "no-store")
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
