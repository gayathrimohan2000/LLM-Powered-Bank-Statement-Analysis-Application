import uuid
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User, WorkspaceMember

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
    "manage_prompts": {"owner", "admin"},
    "manage_users": {"owner", "admin"},
    "reveal_sensitive": {"owner", "admin"},
    "delete_data": {"owner", "admin"},
}


@dataclass
class WorkspaceContext:
    user: User
    workspace_id: uuid.UUID
    role: str
    ip: str | None = None

    def can(self, permission: str) -> bool:
        return self.role in PERMISSIONS[permission]


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    user_id = decode_access_token(creds.credentials)
    if not user_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
    try:
        user = db.get(User, uuid.UUID(user_id))
    except ValueError:
        user = None
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive or not found")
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
