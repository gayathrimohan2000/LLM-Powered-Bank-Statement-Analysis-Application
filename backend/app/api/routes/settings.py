from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import WorkspaceContext, require
from app.db.session import get_db
from app.models import AIModelSetting, ModelBenchmark
from app.schemas.api import AISettingsIn, AISettingsOut, BenchmarkOut
from app.services import audit, benchmark
from app.services.classification import load_taxonomy
from app.services.llm.client import LLMError, get_llm
from app.services.llm.prompt_manager import get_prompt_manager

router = APIRouter(prefix="/settings/ai", tags=["AI settings"])


def _settings(db: Session, ws) -> AIModelSetting:
    s = db.scalar(select(AIModelSetting).where(AIModelSetting.workspace_id == ws))
    if not s:
        raise HTTPException(404, "AI settings not initialised")
    return s


@router.get("", response_model=AISettingsOut)
def get_settings_(ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    return AISettingsOut.model_validate(_settings(db, ctx.workspace_id))


@router.put("", response_model=AISettingsOut)
def update_settings(body: AISettingsIn, ctx: WorkspaceContext = Depends(require("manage_settings")), db: Session = Depends(get_db)):
    s = _settings(db, ctx.workspace_id)
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    before = {k: getattr(s, k) for k in data}
    for k, v in data.items():
        setattr(s, k, v)
    s.updated_by = ctx.user.user_id
    audit.log_ctx(db, ctx, "ai_settings.update", entity_type="ai_settings", entity_id=s.setting_id, before=before, after=data)
    db.commit()
    db.refresh(s)
    return AISettingsOut.model_validate(s)


@router.get("/models", summary="Models installed in the local Ollama instance")
def models(ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    llm = get_llm(db, ctx.workspace_id)
    try:
        installed = llm.list_models()
        running = llm.running()
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "error": f"Ollama not reachable: {str(exc)[:200]}", "models": [], "running": []}
    return {"available": True, "configured": llm.model,
            "models": [{"name": m.get("name"), "size_mb": int(m.get("size", 0) / 1024 / 1024),
                        "parameter_size": (m.get("details") or {}).get("parameter_size"),
                        "quantization": (m.get("details") or {}).get("quantization_level"), "digest": (m.get("digest") or "")[:12]}
                       for m in installed],
            "running": [{"name": m.get("name"), "memory_mb": int(m.get("size", 0) / 1024 / 1024)} for m in running]}


@router.post("/test", summary="Round-trip a small structured request to the configured model")
def test(ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    pm = get_prompt_manager(db, ctx.workspace_id)
    try:
        res = pm.run("connection_test", {"message": "Hello"})
        return {"ok": True, "model": res.model, "model_version": res.model_version, "latency_ms": res.duration_ms, "reply": res.data.answer,
                "prompt_version": res.tag, "engine": pm.engine}
    except LLMError as exc:
        return {"ok": False, "error": f"{exc.code}: {exc}"}


@router.post("/benchmark", response_model=BenchmarkOut, summary="Benchmark category accuracy, latency and memory of the configured model")
def run_benchmark(ctx: WorkspaceContext = Depends(require("manage_settings")), db: Session = Depends(get_db)):
    pm = get_prompt_manager(db, ctx.workspace_id)
    llm = pm.llm
    tax = load_taxonomy(db, ctx.workspace_id)
    s = _settings(db, ctx.workspace_id)
    result = benchmark.run(pm, tax.for_prompt(), batch_size=s.batch_size)
    if result["avg_latency_ms"] is None:
        raise HTTPException(503, "Model unavailable; benchmark could not run")
    b = ModelBenchmark(workspace_id=ctx.workspace_id, model_name=llm.model, **result)
    db.add(b)
    audit.log_ctx(db, ctx, "ai.benchmark", entity_type="benchmark", after={"model": llm.model, "accuracy": result["category_accuracy"]})
    db.commit()
    return BenchmarkOut.model_validate(b)


@router.get("/benchmarks", response_model=list[BenchmarkOut])
def benchmarks(ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    return [BenchmarkOut.model_validate(b) for b in db.scalars(
        select(ModelBenchmark).where(ModelBenchmark.workspace_id == ctx.workspace_id).order_by(ModelBenchmark.created_at.desc()).limit(20))]
