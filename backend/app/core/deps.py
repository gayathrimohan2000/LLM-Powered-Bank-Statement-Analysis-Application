import uuid
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.case_scope import set_case_scope
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import Case, User, WorkspaceMember

bearer = HTTPBearer(auto_error=False)

# Permission -> roles allowed
PERMISSIONS: dict[str, set[str]] = {
    "view": {"owner", "admin", "analyst", "reviewer", "viewer"},
    "upload": {"owner", "admin", "analyst"},
    "review": {"owner", "admin", "analyst", "reviewer"},
    "classify": {"owner", "admin", "analyst", "reviewer"},
    "export": {"owner", "admin", "analyst"},
    "chat": {"owner", "admin", "analyst", "reviewer", "viewer"},
    "manage_categories": {"owner", "admin", "analyst"},
    "manage_settings": {"owner", "admin"},
    "manage_cases": {"owner", "admin", "analyst"},
    # every member sees every case of their own workspace (never another workspace's); the role decides what they do in it
    "view_all_cases": {"owner", "admin", "analyst", "reviewer", "viewer"},
    "manage_prompts": {"owner", "admin"},
    "manage_users": {"owner", "admin"},
    "reveal_sensitive": {"owner", "admin"},
    "delete_data": {"owner", "admin"},
}


def permissions_for(role: str) -> list[str]:
    return sorted(p for p, roles in PERMISSIONS.items() if role in roles)


@dataclass
class WorkspaceContext:
    user: User
    workspace_id: uuid.UUID
    role: str
    ip: str | None = None
    case_id: uuid.UUID | None = None  # set only by the case dependency

    def can(self, permission: str) -> bool:
        return self.role in PERMISSIONS[permission]


@dataclass
class CaseContext(WorkspaceContext):
    case: Case | None = None


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    decoded = decode_access_token(creds.credentials)
    if not decoded:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
    user_id, version = decoded
    try:
        user = db.get(User, uuid.UUID(user_id))
    except ValueError:
        user = None
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive or not found")
    if version != (user.token_version or 0):
        # signed out everywhere, password changed or account deactivated after this token was issued
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ended; please sign in again", headers={"WWW-Authenticate": "Bearer"})
    return user


def get_workspace_context(
    request: Request,
    x_workspace_id: str = Header(..., alias="X-Workspace-ID", description="Workspace to operate in"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceContext:
    try:
        ws_id = uuid.UUID(x_workspace_id)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid X-Workspace-ID")
    member = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.user_id == user.user_id))
    if not member:
        # 404 rather than 403 so workspace existence is not disclosed.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    return WorkspaceContext(user=user, workspace_id=ws_id, role=member.role, ip=request.client.host if request.client else None)


def require(permission: str):
    def dependency(ctx: WorkspaceContext = Depends(get_workspace_context)) -> WorkspaceContext:
        if not ctx.can(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Role '{ctx.role}' lacks permission '{permission}'")
        return ctx
    return dependency


def get_case_context(
    x_case_id: str = Header(..., alias="X-Case-ID", description="Case to operate in (every case-scoped endpoint)"),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> CaseContext:
    """Validates that the case exists in the caller's workspace, then binds the request's DB session to it:
    from here on every query on case data is restricted to this case (app.core.case_scope)."""
    try:
        case_id = uuid.UUID(x_case_id)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid X-Case-ID")
    from app.services.case_access import can_open
    case = db.get(Case, case_id)
    if case is None or not can_open(db, ctx, case):
        # 404 rather than 403, so neither a case of another workspace nor one this member was not given is disclosed.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    set_case_scope(db, case_id)
    return CaseContext(user=ctx.user, workspace_id=ctx.workspace_id, role=ctx.role, ip=ctx.ip, case_id=case_id, case=case)


def require_case(permission: str):
    def dependency(ctx: CaseContext = Depends(get_case_context)) -> CaseContext:
        if not ctx.can(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Role '{ctx.role}' lacks permission '{permission}'")
        return ctx
    return dependency
