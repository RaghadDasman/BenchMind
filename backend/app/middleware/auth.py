from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.security import decode_access_token
from app.core.exceptions import UnauthorizedError, ForbiddenError
from app.database import get_db
from app.models import User, UserRole

security = HTTPBearer(auto_error=False)


# ── Extract + validate JWT ────────────────────────────────────────────────

async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict:
    if not credentials:
        raise UnauthorizedError("Bearer token required")
    try:
        payload = decode_access_token(credentials.credentials)
    except ValueError as exc:
        raise UnauthorizedError(str(exc))
    return payload


# ── Workspace-scoped DB session ───────────────────────────────────────────

async def get_db_with_rls(
    token_payload: dict = Depends(get_current_user),
) -> AsyncSession:
    workspace_id = token_payload.get("workspace_id")
    async for session in get_db(workspace_id=workspace_id):
        yield session


# ── RBAC role-gating factories ────────────────────────────────────────────

def require_role(*roles: UserRole):
    """
    Usage:
        @router.post("/", dependencies=[Depends(require_role(UserRole.admin, UserRole.member))])
    """
    async def _check(token_payload: dict = Depends(get_current_user)):
        role = token_payload.get("role")
        if role not in [r.value for r in roles]:
            raise ForbiddenError(f"Required roles: {[r.value for r in roles]}")
        return token_payload
    return _check


require_admin = require_role(UserRole.admin)
require_member_or_above = require_role(UserRole.admin, UserRole.member)
require_any_role = require_role(UserRole.admin, UserRole.member, UserRole.viewer)
