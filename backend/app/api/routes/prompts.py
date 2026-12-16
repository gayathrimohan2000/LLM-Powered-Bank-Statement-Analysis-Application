"""Prompt Management (AI Settings → Prompts).

Viewing requires 'view'. Editing, activating, restoring and test runs require 'manage_prompts'
(workspace owner/admin). Custom versions belong to one workspace and never affect another.
input_schema and output_schema are the backend contract: they are shown but cannot be changed here.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.deps import WorkspaceContext, require
from app.db.session import get_db
from app.models import AICallLog, PromptTestRun, PromptVersion
from app.services import audit
from app.services.llm.client import LLMError, LLMInvalidResponse, get_llm
from app.services.llm.prompt_manager import PromptInputError, PromptManager, active_template
from app.services.llm.prompt_registry import PromptTemplate, copy_doc, default_prompt, load_defaults, validate_prompt_document

router = APIRouter(prefix="/settings/ai", tags=["Prompt management"])
FREE_TEXT = {"reason", "detail", "headline", "answer", "key_points", "title", "description"}


class ContentIn(BaseModel):
    content: dict


class VersionIn(BaseModel):
    content: dict
    change_note: str | None = Field(None, max_length=1000)
    activate: bool = True


class TestIn(BaseModel):
    content: dict | None = Field(None, description="Unsaved draft to test; default: the active version")
    version_id: str | None = Field(None, description="Test a saved custom version instead of the active one")
    input: dict | None = None
    example_index: int | None = Field(None, ge=0, description="Use this example's input (and output as expected)")
    expected: dict | None = None


def _version_row(v: PromptVersion) -> dict:
    return {"version_id": str(v.version_id), "version": v.version, "base_version": v.base_version, "is_active": v.is_active,
            "change_note": v.change_note, "created_at": v.created_at, "activated_at": v.activated_at,
            "created_by": str(v.created_by) if v.created_by else None}


def _default_or_404(prompt_id: str) -> PromptTemplate:
    try:
        return default_prompt(prompt_id)
    except KeyError:
        raise HTTPException(404, f"Unknown prompt '{prompt_id}'")


@router.get("/prompts", summary="All structured prompts with their active version")
def list_prompts(ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    active = {v.prompt_id: v for v in db.scalars(select(PromptVersion).where(PromptVersion.workspace_id == ctx.workspace_id,
                                                                            PromptVersion.is_active.is_(True)))}
    counts = dict(db.execute(select(PromptVersion.prompt_id, func.count()).where(PromptVersion.workspace_id == ctx.workspace_id)
                             .group_by(PromptVersion.prompt_id)).all())
    out = []
    for pid, tpl in load_defaults().items():
        a = active.get(pid)
        out.append({"prompt_id": pid, "title": tpl.doc["title"], "description": tpl.doc.get("description"),
                    "default_version": tpl.version, "active_version": a.version if a else tpl.version,
                    "active_source": "custom" if a else "file", "custom_versions": counts.get(pid, 0)})
    return {"prompts": out, "can_edit": ctx.can("manage_prompts")}


@router.get("/prompts/{prompt_id}", summary="Active and default prompt documents plus version history")
def get_prompt(prompt_id: str, ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    default = _default_or_404(prompt_id)
    active = active_template(db, ctx.workspace_id, prompt_id)
    versions = db.scalars(select(PromptVersion).where(PromptVersion.workspace_id == ctx.workspace_id, PromptVersion.prompt_id == prompt_id)
                          .order_by(PromptVersion.created_at.desc()))
    return {"prompt_id": prompt_id, "active": active.doc, "active_source": active.source, "active_version_id": active.version_id,
            "default": default.doc, "versions": [_version_row(v) for v in versions], "can_edit": ctx.can("manage_prompts"),
            "rendered_system_message": active.system_message}


@router.post("/prompts/validate", summary="Validate a prompt document without saving it")
def validate(body: ContentIn, ctx: WorkspaceContext = Depends(require("view"))):
    pid = body.content.get("prompt_id") if isinstance(body.content, dict) else None
    locked = None
    if pid:
        try:
            locked = default_prompt(pid).doc
        except KeyError:
            pass
    errors = validate_prompt_document(body.content, locked_to=locked)
    return {"valid": not errors, "errors": errors}


@router.post("/prompts/{prompt_id}/versions", status_code=201, summary="Save a new custom version (optionally activate it)")
def save_version(prompt_id: str, body: VersionIn, ctx: WorkspaceContext = Depends(require("manage_prompts")),
                 db: Session = Depends(get_db)):
    default = _default_or_404(prompt_id)
    content = copy_doc(body.content)
    n = (db.scalar(select(func.count()).select_from(PromptVersion).where(PromptVersion.workspace_id == ctx.workspace_id,
                                                                        PromptVersion.prompt_id == prompt_id)) or 0) + 1
    content["prompt_id"] = prompt_id
    content["version"] = f"{default.version}-custom.{n}"
    errors = validate_prompt_document(content, expected_id=prompt_id, locked_to=default.doc)
    if errors:
        raise HTTPException(422, {"message": "Prompt is not valid", "errors": errors})
    if body.activate:
        db.execute(update(PromptVersion).where(PromptVersion.workspace_id == ctx.workspace_id, PromptVersion.prompt_id == prompt_id)
                   .values(is_active=False))
    v = PromptVersion(workspace_id=ctx.workspace_id, prompt_id=prompt_id, version=content["version"], base_version=default.version,
                      content=content, is_active=body.activate, change_note=body.change_note, created_by=ctx.user.user_id,
                      activated_at=datetime.now(timezone.utc) if body.activate else None)
    db.add(v)
    db.flush()
    audit.log_ctx(db, ctx, "prompt.save", entity_type="prompt_version", entity_id=v.version_id,
                  after={"prompt_id": prompt_id, "version": v.version, "activated": body.activate, "note": body.change_note})
    db.commit()
    return _version_row(v)


@router.post("/prompts/{prompt_id}/versions/{version_id}/activate", summary="Activate (restore) a saved custom version")
def activate(prompt_id: str, version_id: str, ctx: WorkspaceContext = Depends(require("manage_prompts")), db: Session = Depends(get_db)):
    default = _default_or_404(prompt_id)
    v = db.scalar(select(PromptVersion).where(PromptVersion.workspace_id == ctx.workspace_id, PromptVersion.prompt_id == prompt_id,
                                              PromptVersion.version_id == version_id))
    if not v:
        raise HTTPException(404, "Version not found")
    errors = validate_prompt_document(v.content, expected_id=prompt_id, locked_to=default.doc)
    if errors:
        raise HTTPException(422, {"message": "This version no longer matches the backend contract", "errors": errors})
    db.execute(update(PromptVersion).where(PromptVersion.workspace_id == ctx.workspace_id, PromptVersion.prompt_id == prompt_id)
               .values(is_active=False))
    v.is_active, v.activated_at = True, datetime.now(timezone.utc)
    audit.log_ctx(db, ctx, "prompt.activate", entity_type="prompt_version", entity_id=v.version_id,
                  after={"prompt_id": prompt_id, "version": v.version})
    db.commit()
    return _version_row(v)


@router.post("/prompts/{prompt_id}/restore-default", summary="Deactivate custom versions; the file default is used again")
def restore_default(prompt_id: str, ctx: WorkspaceContext = Depends(require("manage_prompts")), db: Session = Depends(get_db)):
    default = _default_or_404(prompt_id)
    db.execute(update(PromptVersion).where(PromptVersion.workspace_id == ctx.workspace_id, PromptVersion.prompt_id == prompt_id)
               .values(is_active=False))
    audit.log_ctx(db, ctx, "prompt.restore_default", entity_type="prompt", after={"prompt_id": prompt_id, "version": default.version})
    db.commit()
    return {"prompt_id": prompt_id, "active_version": default.version, "active_source": "file"}


# ------------------------------------------------------------------ test runs

def _flatten(obj, prefix="") -> dict:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else k))
        return out
    if isinstance(obj, list):
        out = {f"{prefix}.length": len(obj)} if obj and isinstance(obj[0], dict) else {}
        if obj and isinstance(obj[0], dict):
            for i, v in enumerate(obj):
                out.update(_flatten(v, f"{prefix}[{i}]"))
            return out
        return {prefix: obj}
    return {prefix: obj}


def compare_outputs(expected: dict, actual: dict) -> dict:
    """Field-by-field comparison. Free-text fields are shown but not scored; confidences match within 0.25."""
    e, a = _flatten(expected), _flatten(actual)
    fields, diffs, compared, equal = [], [], 0, 0
    for path in sorted(set(e) | set(a)):
        leaf = path.rsplit(".", 1)[-1].split("[")[0]
        ev, av = e.get(path), a.get(path)
        if leaf in FREE_TEXT:
            status = "not_compared"
        elif leaf == "confidence" and isinstance(ev, (int, float)) and isinstance(av, (int, float)):
            status = "match" if abs(ev - av) <= 0.25 else "different"
        else:
            norm = (lambda x: x.strip().lower() if isinstance(x, str) else x)
            status = "match" if norm(ev) == norm(av) else ("missing" if path not in a else "different")
        if status != "not_compared":
            compared += 1
            equal += status == "match"
        fields.append({"path": path, "expected": ev, "actual": av, "status": status})
        if status in ("different", "missing"):
            diffs.append(path)
    return {"matches": compared > 0 and equal == compared, "compared_fields": compared, "matching_fields": equal,
            "match_rate": round(equal / compared, 3) if compared else None, "differences": diffs, "fields": fields}


@router.post("/prompts/{prompt_id}/test", summary="Run a prompt (active, saved or draft) on sample input with the local model")
def test_prompt(prompt_id: str, body: TestIn, ctx: WorkspaceContext = Depends(require("manage_prompts")), db: Session = Depends(get_db)):
    default = _default_or_404(prompt_id)
    if body.content is not None:
        content = copy_doc(body.content)
        content["prompt_id"] = prompt_id
        content.setdefault("version", default.version)
        errors = validate_prompt_document(content, expected_id=prompt_id, locked_to=default.doc)
        if errors:
            raise HTTPException(422, {"message": "Draft prompt is not valid", "errors": errors})
        tpl, is_draft = PromptTemplate(doc=content, source="draft"), True
    elif body.version_id:
        v = db.scalar(select(PromptVersion).where(PromptVersion.workspace_id == ctx.workspace_id, PromptVersion.prompt_id == prompt_id,
                                                  PromptVersion.version_id == body.version_id))
        if not v:
            raise HTTPException(404, "Version not found")
        tpl, is_draft = PromptTemplate(doc=v.content, source="custom", version_id=str(v.version_id)), False
    else:
        tpl, is_draft = active_template(db, ctx.workspace_id, prompt_id), False
    data, expected = body.input, body.expected
    if body.example_index is not None:
        examples = tpl.doc["examples"]
        if body.example_index >= len(examples):
            raise HTTPException(422, "No such example")
        data = data or examples[body.example_index]["input"]
        expected = expected if expected is not None else examples[body.example_index]["output"]
    if data is None:
        raise HTTPException(422, "Provide input or example_index")

    llm = get_llm(db, ctx.workspace_id)
    pm = PromptManager(llm, db, ctx.workspace_id, overrides={prompt_id: tpl})
    run_row = PromptTestRun(workspace_id=ctx.workspace_id, prompt_id=prompt_id, prompt_version=tpl.version, is_draft=is_draft,
                            model_name=llm.model, input_data=data, expected_output=expected, created_by=ctx.user.user_id)
    started = time.monotonic()
    try:
        run = pm.run(prompt_id, data)
        actual = run.data.model_dump(mode="json")
        run_row.actual_output, run_row.raw_response, run_row.schema_valid = actual, run.raw, True
        run_row.model_version, run_row.attempts = run.model_version, run.attempts
        run_row.prompt_tokens, run_row.output_tokens, run_row.duration_ms = run.prompt_tokens, run.output_tokens, run.duration_ms
        if expected is not None:
            cmp = compare_outputs(expected, actual)
            run_row.comparison, run_row.matches_expected = cmp, cmp["matches"]
    except PromptInputError as exc:
        raise HTTPException(422, {"message": "Input does not satisfy the prompt's input_schema", "errors": [str(exc)]})
    except LLMError as exc:
        run_row.error = f"{exc.code}: {str(exc)[:500]}"
        run_row.duration_ms = int((time.monotonic() - started) * 1000)
        if isinstance(exc, LLMInvalidResponse):
            run_row.raw_response, run_row.attempts = exc.raw, exc.attempts
            run_row.prompt_tokens, run_row.output_tokens = exc.prompt_tokens, exc.output_tokens
    db.add(run_row)
    audit.log_ctx(db, ctx, "prompt.test", entity_type="prompt", after={"prompt_id": prompt_id, "version": tpl.version, "draft": is_draft})
    db.commit()
    return _test_row(run_row)


def _test_row(r: PromptTestRun) -> dict:
    return {"run_id": str(r.run_id), "prompt_id": r.prompt_id, "prompt_version": r.prompt_version, "is_draft": r.is_draft,
            "model_name": r.model_name, "model_version": r.model_version, "input": r.input_data, "expected": r.expected_output,
            "actual": r.actual_output, "raw_response": r.raw_response, "schema_valid": r.schema_valid,
            "matches_expected": r.matches_expected, "comparison": r.comparison, "error": r.error, "duration_ms": r.duration_ms,
            "prompt_tokens": r.prompt_tokens, "output_tokens": r.output_tokens, "attempts": r.attempts, "created_at": r.created_at}


@router.get("/prompts/{prompt_id}/tests", summary="Recent test runs of a prompt")
def test_history(prompt_id: str, ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    _default_or_404(prompt_id)
    rows = db.scalars(select(PromptTestRun).where(PromptTestRun.workspace_id == ctx.workspace_id, PromptTestRun.prompt_id == prompt_id)
                      .order_by(PromptTestRun.created_at.desc()).limit(25))
    return [_test_row(r) for r in rows]


@router.get("/call-stats", summary="LLM call statistics per prompt and version (validity, retries, tokens, time)")
def call_stats(hours: int = Query(24 * 30, ge=1, le=24 * 366), ctx: WorkspaceContext = Depends(require("view")),
               db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    L = AICallLog
    rows = db.execute(select(
        L.prompt_id, L.prompt_version, L.engine, func.count().label("calls"),
        func.count().filter(L.status == "ok").label("ok"),
        func.count().filter(L.status == "ok", L.attempts == 1).label("first_attempt_ok"),
        func.count().filter(L.status != "ok").label("failed"),
        func.coalesce(func.sum(L.attempts), 0).label("attempts"),
        func.coalesce(func.sum(L.duration_ms), 0).label("duration_ms"),
        func.coalesce(func.sum(L.prompt_tokens), 0).label("prompt_tokens"),
        func.coalesce(func.sum(L.output_tokens), 0).label("output_tokens"),
        func.coalesce(func.sum(L.item_count), 0).label("items"),
    ).where(L.workspace_id == ctx.workspace_id, L.created_at >= since)
        .group_by(L.prompt_id, L.prompt_version, L.engine).order_by(L.prompt_id)).mappings().all()
    return {"since": since, "prompts": [dict(r) for r in rows]}
