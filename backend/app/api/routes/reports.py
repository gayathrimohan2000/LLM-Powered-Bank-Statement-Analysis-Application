from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.common import scope_params
from app.core.deps import WorkspaceContext, require_case
from app.db.session import get_db
from app.services import audit, reports
from app.services.analytics import Scope

router = APIRouter(prefix="/reports", tags=["Reports & exports"])
TITLES = {"transactions": "Transaction report", "monthly_summary": "Monthly summary", "category_summary": "Category report",
          "income_expense": "Income and expense report", "consolidated": "Consolidated report"}


@router.get("/export", summary="Export ALL records matching the scope (person-, account-, statement-, category-wise via filters)",
            response_class=Response)
def export(report_type: str = Query(..., pattern="^(" + "|".join(reports.REPORT_TYPES) + ")$"),
           format: str = Query("xlsx", pattern="^(csv|json|xlsx|pdf)$"), s: Scope = Depends(scope_params),
           ctx: WorkspaceContext = Depends(require_case("export")), db: Session = Depends(get_db)):
    tables = reports.build_tables(db, ctx.workspace_id, report_type, s)
    scope_desc = {k: str(v) for k, v in s.as_dict().items()}
    data = reports.render(tables, format, TITLES[report_type], scope_desc)
    audit.log_ctx(db, ctx, "report.export", entity_type="report",
                  after={"type": report_type, "format": format, "scope": scope_desc, "rows": sum(len(t[2]) for t in tables)})
    db.commit()
    fname = f"{report_type}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.{format}"
    return Response(content=data, media_type=reports.FORMATS[format],
                    headers={"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"})
