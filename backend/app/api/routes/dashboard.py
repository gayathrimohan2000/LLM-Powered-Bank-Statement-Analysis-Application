from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.common import scope_params
from app.core.deps import WorkspaceContext, require_case
from app.db.session import get_db
from app.schemas.api import ChatIn
from app.services import analytics, audit, chat, insights
from app.services.analytics import Scope
from app.services.llm.prompt_manager import get_prompt_manager

router = APIRouter(tags=["Dashboards, insights & assistant"])


@router.get("/dashboard/options", summary="Selectable persons, banks, accounts, statements, categories and currencies")
def options(ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return analytics.scope_options(db, ctx.workspace_id)


@router.get("/dashboard/summary", summary="KPIs (per currency) and all chart series for the selected scope")
def summary(s: Scope = Depends(scope_params), chart_currency: str | None = Query(None, pattern=r"^([A-Z]{3}|N/A)$"),
            ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return {"scope": {k: str(v) for k, v in s.as_dict().items()}, "kpis": analytics.overview(db, ctx.workspace_id, s),
            "charts": analytics.charts(db, ctx.workspace_id, s, chart_currency or s.currency)}


@router.get("/dashboard/accounts-profile", summary="Bank, holders, coverage and statement balances of every account in scope")
def accounts_profile(s: Scope = Depends(scope_params), ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return analytics.account_profiles(db, ctx.workspace_id, s)


@router.get("/dashboard/categories", summary="AI category dashboard with subcategories, trends, merchants and review counts")
def categories(s: Scope = Depends(scope_params), chart_currency: str | None = Query(None, pattern=r"^([A-Z]{3}|N/A)$"),
               ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return analytics.category_dashboard(db, ctx.workspace_id, s, chart_currency or s.currency)


@router.post("/insights", summary="Database-computed facts plus an LLM-written narrative")
def generate_insights(s: Scope = Depends(scope_params), ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return insights.generate(db, get_prompt_manager(db, ctx.workspace_id), ctx.workspace_id, s)


@router.post("/chat", summary="Ask a question; the answer's figures come from read-only database queries")
def ask(body: ChatIn, ctx: WorkspaceContext = Depends(require_case("chat")), db: Session = Depends(get_db)):
    res = chat.ask(db, get_prompt_manager(db, ctx.workspace_id), ctx.workspace_id, body.question)
    audit.log_ctx(db, ctx, "chat.ask", entity_type="chat", after={"question": body.question[:300], "plan": res.get("plan")})
    db.commit()
    return res
