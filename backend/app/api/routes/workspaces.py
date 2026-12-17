import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import WorkspaceContext, get_current_user, require
from app.core.security import hash_password
from app.db.session import get_db
from app.models import Case, CaseMember, User, Workspace, WorkspaceMember
from app.schemas.api import DirectoryEntry, MemberCreate, MemberOut, MemberUpdate, WorkspaceCreate, WorkspaceOut, WorkspaceUpdate
from app.services import audit
from app.services.seed import seed_workspace

router = APIRouter(prefix="/workspaces", tags=["Workspaces & Users"])


@router.post("", response_model=WorkspaceOut, status_code=201)
def create_workspace(body: WorkspaceCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = Workspace(name=body.name, created_by=user.user_id)
    db.add(ws)
    db.flush()
    db.add(WorkspaceMember(workspace_id=ws.workspace_id, user_id=user.user_id, role="owner"))
    seed_workspace(db, ws.workspace_id)
    audit.log(db, "workspace.create", workspace_id=ws.workspace_id, user_id=user.user_id, entity_type="workspace", entity_id=ws.workspace_id)
    db.commit()
    return WorkspaceOut(workspace_id=ws.workspace_id, name=ws.name, role="owner")


@router.patch("/current", response_model=WorkspaceOut, summary="Rename the workspace or set its data-retention period")
def update_workspace(body: WorkspaceUpdate, ctx: WorkspaceContext = Depends(require("manage_settings")), db: Session = Depends(get_db)):
    ws = db.get(Workspace, ctx.workspace_id)
    before = audit.snapshot(ws, ["name", "retention_days"])
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(ws, k, v)
    audit.log_ctx(db, ctx, "workspace.update", entity_type="workspace", entity_id=ws.workspace_id, before=before,
                  after=audit.snapshot(ws, ["name", "retention_days"]))
    db.commit()
    return WorkspaceOut(workspace_id=ws.workspace_id, name=ws.name, role=ctx.role, retention_days=ws.retention_days)


def _member_out(m: WorkspaceMember, u: User, case_count: int = 0) -> MemberOut:
    return MemberOut(member_id=m.member_id, user_id=u.user_id, email=u.email, full_name=u.full_name, role=m.role,
                     is_active=u.is_active, created_at=m.created_at, case_count=case_count)


@router.get("/current/members", response_model=list[MemberOut],
            summary="Members with their role and the number of this workspace's cases they can open as a case member")
def list_members(ctx: WorkspaceContext = Depends(require("manage_users")), db: Session = Depends(get_db)):
    rows = db.execute(select(WorkspaceMember, User).join(User, User.user_id == WorkspaceMember.user_id)
                      .where(WorkspaceMember.workspace_id == ctx.workspace_id).order_by(User.full_name))
    counts = dict(db.execute(select(CaseMember.user_id, func.count()).join(Case, Case.case_id == CaseMember.case_id)
                             .where(Case.workspace_id == ctx.workspace_id).group_by(CaseMember.user_id)).all())
    return [_member_out(m, u, counts.get(u.user_id, 0)) for m, u in rows]


@router.get("/current/directory", response_model=list[DirectoryEntry],
            summary="Colleagues in this workspace (names and roles only), for the member filter on the Cases page")
def directory(ctx: WorkspaceContext = Depends(require("view")), db: Session = Depends(get_db)):
    rows = db.execute(select(WorkspaceMember.role, User).join(User, User.user_id == WorkspaceMember.user_id)
                      .where(WorkspaceMember.workspace_id == ctx.workspace_id).order_by(User.full_name))
    return [DirectoryEntry(user_id=u.user_id, full_name=u.full_name, role=role, is_active=u.is_active) for role, u in rows]


@router.post("/current/members", response_model=MemberOut, status_code=201,
             summary="Add a user to the workspace (creates the account if the email is new)")
def add_member(body: MemberCreate, ctx: WorkspaceContext = Depends(require("manage_users")), db: Session = Depends(get_db)):
    if body.role == "owner" and ctx.role != "owner":
        raise HTTPException(403, "Only an owner can add another owner")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if not user:
        if not body.password:
            raise HTTPException(422, "password is required for a new user")
        user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password))
        db.add(user)
        db.flush()
    if db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ctx.workspace_id, WorkspaceMember.user_id == user.user_id)):
        raise HTTPException(409, "User is already a member")
    m = WorkspaceMember(workspace_id=ctx.workspace_id, user_id=user.user_id, role=body.role)
    db.add(m)
    db.flush()
    audit.log_ctx(db, ctx, "member.add", entity_type="user", entity_id=user.user_id, after={"role": body.role, "email": user.email})
    db.commit()
    return _member_out(m, user)


@router.patch("/current/members/{member_id}", response_model=MemberOut)
def update_member(member_id: uuid.UUID, body: MemberUpdate, ctx: WorkspaceContext = Depends(require("manage_users")),
                  db: Session = Depends(get_db)):
    m = db.get(WorkspaceMember, member_id)
    if not m or m.workspace_id != ctx.workspace_id:
        raise HTTPException(404, "Member not found")
    user = db.get(User, m.user_id)
    if (m.role == "owner" or body.role == "owner") and ctx.role != "owner":
        raise HTTPException(403, "Only an owner can change owner roles")
    if m.user_id == ctx.user.user_id and body.role and body.role != m.role:
        raise HTTPException(400, "You cannot change your own role")
    before = {"role": m.role, "is_active": user.is_active}
    if body.role:
        if m.role == "owner" and body.role != "owner":
            owners = db.scalar(select(func.count()).select_from(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ctx.workspace_id, WorkspaceMember.role == "owner"))
            if owners <= 1:
                raise HTTPException(400, "A workspace needs at least one owner")
        m.role = body.role
    if body.is_active is not None:
        if m.user_id == ctx.user.user_id:
            raise HTTPException(400, "You cannot deactivate yourself")
        if user.is_active and not body.is_active:
            user.token_version = (user.token_version or 0) + 1  # end every open session of the user now
        user.is_active = body.is_active
    audit.log_ctx(db, ctx, "member.update", entity_type="user", entity_id=user.user_id, before=before,
                  after={"role": m.role, "is_active": user.is_active})
    db.commit()
    return _member_out(m, user)


@router.delete("/current/members/{member_id}", status_code=204)
def remove_member(member_id: uuid.UUID, ctx: WorkspaceContext = Depends(require("manage_users")), db: Session = Depends(get_db)):
    m = db.get(WorkspaceMember, member_id)
    if not m or m.workspace_id != ctx.workspace_id:
        raise HTTPException(404, "Member not found")
    if m.user_id == ctx.user.user_id:
        raise HTTPException(400, "You cannot remove yourself")
    if m.role == "owner" and ctx.role != "owner":
        raise HTTPException(403, "Only an owner can remove an owner")
    audit.log_ctx(db, ctx, "member.remove", entity_type="user", entity_id=m.user_id, before={"role": m.role})
    # their access to this workspace's cases ends with the membership (cases of other workspaces are untouched)
    db.execute(CaseMember.__table__.delete().where(
        CaseMember.user_id == m.user_id,
        CaseMember.case_id.in_(select(Case.case_id).where(Case.workspace_id == ctx.workspace_id))))
    db.delete(m)
    db.commit()
