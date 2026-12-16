"""Case management (workspace level). Everything inside a case is reached through the case-scoped
endpoints with the X-Case-ID header, which the backend validates against the caller's workspace."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import WorkspaceContext, require
from app.db.session import get_db
from app.models import Case, ProcessingJob
from app.schemas.api import CaseCounts, CaseCreate, CaseOut, CaseUpdate, Page
from app.services import audit, cases, deletion

router = APIRouter(prefix="/cases", tags=["Cases"])


def _get(db: Session, ctx: WorkspaceContext, case_id: uuid.UUID) -> Case:
    case = db.get(Case, case_id)
    if case is None or case.workspace_id != ctx.workspace_id:
        raise HTTPException(404, "Case not found")
    return case


def _out(case: Case, counts: dict | None) -> CaseOut:
    out = CaseOut.model_validate(case)
    out.counts = CaseCounts(**(counts or {}))
    return out


def _name_taken(db: Session, ctx: WorkspaceContext, name: str, exclude: uuid.UUID | None = None) -> bool:
    q = select(Case.case_id).where(Case.workspace_id == ctx.workspace_id, func.lower(Case.name) == name.strip().lower())
    if exclude:
        q = q.where(Case.case_id != exclude)
    return db.scalar(q) is not None


@router.get("", response_model=Page[CaseOut], summary="Cases of this workspace with their record counts")
def list_cases(search: str | None = Query(None, max_length=200), status: str | None = Query(None, pattern="^(open|closed)$"),
               page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=500),
               ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    q = select(Case).where(Case.workspace_id == ctx.workspace_id)
    if search:
        q = q.where(or_(Case.name.ilike(f"%{search}%"), Case.case_number.ilike(f"%{search}%"), Case.description.ilike(f"%{search}%")))
    if status:
        q = q.where(Case.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    items = list(db.scalars(q.order_by(Case.updated_at.desc()).limit(page_size).offset((page - 1) * page_size)))
    counts = cases.summaries(db, ctx.workspace_id, [c.case_id for c in items]) if items else {}
    return Page(items=[_out(c, counts.get(c.case_id)) for c in items], total=total, page=page, page_size=page_size)


@router.post("", response_model=CaseOut, status_code=201, summary="Create a case; it gets a unique case number")
def create_case(body: CaseCreate, ctx: WorkspaceContext = Depends(require("manage_cases")), db: Session = Depends(get_db)):
    name = body.name.strip()
    if _name_taken(db, ctx, name):
        raise HTTPException(409, "A case with this name already exists")
    case = Case(workspace_id=ctx.workspace_id, case_number=cases.next_case_number(db), name=name,
                description=(body.description or "").strip() or None, status="open", created_by=ctx.user.user_id)
    db.add(case)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A case with this name already exists")
    audit.log_ctx(db, ctx, "case.create", entity_type="case", entity_id=case.case_id, case_id=case.case_id,
                  after={"case_number": case.case_number, "name": name})
    db.commit()
    return _out(case, {})


@router.get("/{case_id}", response_model=CaseOut)
def get_case(case_id: uuid.UUID, ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    case = _get(db, ctx, case_id)
    return _out(case, cases.summaries(db, ctx.workspace_id, [case_id]).get(case_id))


@router.patch("/{case_id}", response_model=CaseOut, summary="Rename a case, change its description, or close / reopen it")
def update_case(case_id: uuid.UUID, body: CaseUpdate, ctx: WorkspaceContext = Depends(require("manage_cases")),
                db: Session = Depends(get_db)):
    case = _get(db, ctx, case_id)
    before = {"name": case.name, "description": case.description, "status": case.status}
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise HTTPException(422, "Name cannot be empty")
        if _name_taken(db, ctx, name, exclude=case_id):
            raise HTTPException(409, "A case with this name already exists")
        case.name = name
    if "description" in data:
        case.description = (data["description"] or "").strip() or None
    if data.get("status"):
        case.status = data["status"]
    audit.log_ctx(db, ctx, "case.update", entity_type="case", entity_id=case_id, case_id=case_id, before=before,
                  after={"name": case.name, "description": case.description, "status": case.status})
    db.commit()
    db.refresh(case)
    return _out(case, cases.summaries(db, ctx.workspace_id, [case_id]).get(case_id))


@router.delete("/{case_id}", summary="Delete a case and ALL its data (people, accounts, statements, transactions, files)")
def delete_case(case_id: uuid.UUID, confirm: str = Query(..., description="The case number, to confirm"),
                ctx: WorkspaceContext = Depends(require("delete_data")), db: Session = Depends(get_db)):
    case = _get(db, ctx, case_id)
    if confirm.strip().upper() != case.case_number:
        raise HTTPException(422, "Type the case number to confirm deletion")
    if db.scalar(select(ProcessingJob.job_id).where(ProcessingJob.case_id == case_id, ProcessingJob.job_status == "running")):
        raise HTTPException(409, "Files of this case are being processed; cancel the jobs first")
    number, name = case.case_number, case.name
    stats = cases.delete_case(db, case)
    paths = stats.pop("_file_paths")
    # case_id=None: the audit row must not reference the deleted case (its FK would be nulled anyway)
    audit.log_ctx(db, ctx, "case.delete", entity_type="case", entity_id=case_id, case_id=None,
                  before={"case_number": number, "name": name}, after=stats["deleted"])
    db.commit()
    for p in paths:
        deletion.remove_blob(p)
    return {"case_id": str(case_id), "case_number": number, **stats}
