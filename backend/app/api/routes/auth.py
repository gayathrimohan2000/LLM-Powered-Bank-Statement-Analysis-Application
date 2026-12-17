from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.core import throttle
from app.core.security import hash_password, token_for, verify_password
from app.db.session import get_db
from app.models import User, Workspace, WorkspaceMember
from app.schemas.api import LoginIn, PasswordChangeIn, RegisterIn, TokenOut, UserOut, WorkspaceOut
from app.services import audit
from app.services.seed import seed_workspace

router = APIRouter(prefix="/auth", tags=["Authentication"])

# Compared against when the e-mail is unknown, so a login takes as long for unknown as for known accounts.
_DUMMY_HASH = hash_password("not-a-real-password-0000")


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _locked(email: str, ip: str) -> bool:
    s = get_settings()
    window = s.login_lockout_minutes * 60
    return (throttle.failures(f"acct:{email}", window) >= s.login_max_failures_per_account
            or throttle.failures(f"ip:{ip}", window) >= s.login_max_failures_per_ip)


def workspaces_for(db: Session, user: User) -> list[WorkspaceOut]:
    rows = db.execute(select(Workspace, WorkspaceMember.role).join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.workspace_id)
                      .where(WorkspaceMember.user_id == user.user_id).order_by(Workspace.created_at))
    return [WorkspaceOut(workspace_id=w.workspace_id, name=w.name, role=r, retention_days=w.retention_days) for w, r in rows]


@router.post("/register", response_model=TokenOut, status_code=201,
             summary="Register: creates a new account AND a new workspace owned by it (never access to an existing workspace). "
                     "The first user can always register; later ones while ALLOW_REGISTRATION is true.")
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
    return TokenOut(access_token=token_for(user), user=UserOut.model_validate(user), workspaces=workspaces_for(db, user))


@router.post("/login", response_model=TokenOut,
             summary="Sign in. After repeated failures the account (and, at a higher count, the client IP) is locked for a while.")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    s = get_settings()
    email, ip = body.email.lower(), _ip(request)
    if _locked(email, ip):
        audit.log(db, "user.login_locked", ip=ip or None, after={"email": email})
        db.commit()
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Too many failed sign-in attempts; try again in {s.login_lockout_minutes} minutes",
                            headers={"Retry-After": str(s.login_lockout_minutes * 60)})
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok or not user.is_active:
        window = s.login_lockout_minutes * 60
        throttle.record_failure(f"acct:{email}", window)
        throttle.record_failure(f"ip:{ip}", window)
        audit.log(db, "user.login_failed", ip=ip or None, after={"email": email})
        db.commit()
        raise HTTPException(401, "Invalid email or password")
    throttle.clear(f"acct:{email}")
    user.last_login_at = datetime.now(timezone.utc)
    audit.log(db, "user.login", user_id=user.user_id, ip=ip or None)
    db.commit()
    return TokenOut(access_token=token_for(user), user=UserOut.model_validate(user), workspaces=workspaces_for(db, user))


@router.get("/me", response_model=TokenOut, summary="Current user, a refreshed token and their workspaces")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return TokenOut(access_token=token_for(user), user=UserOut.model_validate(user), workspaces=workspaces_for(db, user))


@router.post("/change-password", response_model=TokenOut,
             summary="Change your password. Every other session of yours ends; the returned token replaces the current one.")
def change_password(body: PasswordChangeIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = get_settings()
    key = f"pwd:{user.user_id}"
    window = s.login_lockout_minutes * 60
    if throttle.failures(key, window) >= s.login_max_failures_per_account:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, f"Too many attempts; try again in {s.login_lockout_minutes} minutes")
    if not verify_password(body.current_password, user.password_hash):
        throttle.record_failure(key, window)
        raise HTTPException(400, "Current password is incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(400, "The new password must differ from the current one")
    throttle.clear(key)
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = datetime.now(timezone.utc)
    user.token_version = (user.token_version or 0) + 1
    audit.log(db, "user.password_change", user_id=user.user_id, entity_type="user", entity_id=user.user_id, ip=_ip(request) or None)
    db.commit()
    return TokenOut(access_token=token_for(user), user=UserOut.model_validate(user), workspaces=workspaces_for(db, user))


@router.post("/logout-all", status_code=204, summary="Sign out everywhere: every token issued so far stops working")
def logout_all(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.token_version = (user.token_version or 0) + 1
    audit.log(db, "user.logout_all", user_id=user.user_id, entity_type="user", entity_id=user.user_id, ip=_ip(request) or None)
    db.commit()
