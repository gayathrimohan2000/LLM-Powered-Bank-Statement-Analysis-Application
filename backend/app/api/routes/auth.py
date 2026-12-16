from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db
from app.models import User, Workspace, WorkspaceMember
from app.schemas.api import LoginIn, RegisterIn, TokenOut, UserOut, WorkspaceOut
from app.services import audit
from app.services.seed import seed_workspace

router = APIRouter(prefix="/auth", tags=["Authentication"])

# Simple in-process brute-force throttle (per email + IP).
_failures: dict[str, list[float]] = {}


def _throttle(key: str) -> None:
    now = datetime.now(timezone.utc).timestamp()
    recent = [t for t in _failures.get(key, []) if now - t < 900]
    _failures[key] = recent
    if len(recent) >= 10:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed logins; try again in 15 minutes")


def workspaces_for(db: Session, user: User) -> list[WorkspaceOut]:
    rows = db.execute(select(Workspace, WorkspaceMember.role).join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.workspace_id)
                      .where(WorkspaceMember.user_id == user.user_id).order_by(Workspace.created_at))
    return [WorkspaceOut(workspace_id=w.workspace_id, name=w.name, role=r, retention_days=w.retention_days) for w, r in rows]


@router.post("/register", response_model=TokenOut, status_code=201,
             summary="Register a user. The first user of the system can always register; later ones only if ALLOW_REGISTRATION.")
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    first = db.scalar(select(func.count()).select_from(User)) == 0
    if not first and not get_settings().allow_registration:
        raise HTTPException(403, "Self-registration is disabled; ask an administrator")
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    ws = Workspace(name=body.workspace_name, created_by=user.user_id)
    db.add(ws)
    db.flush()
    db.add(WorkspaceMember(workspace_id=ws.workspace_id, user_id=user.user_id, role="owner"))
    seed_workspace(db, ws.workspace_id)
    audit.log(db, "user.register", workspace_id=ws.workspace_id, user_id=user.user_id, entity_type="user", entity_id=user.user_id,
              ip=request.client.host if request.client else None)
    db.commit()
    return TokenOut(access_token=create_access_token(str(user.user_id)), user=UserOut.model_validate(user), workspaces=workspaces_for(db, user))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    key = f"{body.email.lower()}|{request.client.host if request.client else ''}"
    _throttle(key)
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash) or not user.is_active:
        _failures.setdefault(key, []).append(datetime.now(timezone.utc).timestamp())
        audit.log(db, "user.login_failed", ip=request.client.host if request.client else None, after={"email": body.email.lower()})
        db.commit()
        raise HTTPException(401, "Invalid email or password")
    _failures.pop(key, None)
    user.last_login_at = datetime.now(timezone.utc)
    audit.log(db, "user.login", user_id=user.user_id, ip=request.client.host if request.client else None)
    db.commit()
    return TokenOut(access_token=create_access_token(str(user.user_id)), user=UserOut.model_validate(user), workspaces=workspaces_for(db, user))


@router.get("/me", response_model=TokenOut, summary="Current user, a refreshed token and their workspaces")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return TokenOut(access_token=create_access_token(str(user.user_id)), user=UserOut.model_validate(user), workspaces=workspaces_for(db, user))
