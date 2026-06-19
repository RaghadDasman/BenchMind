import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models import User, Workspace, RefreshToken
from app.core.security import (
    hash_password, verify_password,
    create_access_token, create_refresh_token, hash_refresh_token,
)
from app.core.exceptions import UnauthorizedError, ConflictError, NotFoundError
from app.schemas import RegisterRequest, LoginRequest, TokenResponse, RefreshRequest
from app.middleware.auth import get_current_user, get_db_with_rls
from app.middleware.rate_limit import limiter
from app.config import get_settings
import re
import uuid

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return f"{slug}-{str(uuid.uuid4())[:8]}"


@router.post("/register", response_model=TokenResponse, status_code=201)
@limiter.limit("10/minute")
async def register(request: Request, body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    # Create workspace + first user in one transaction
    workspace = Workspace(name=body.workspace_name, slug=_slugify(body.workspace_name))
    db.add(workspace)
    await db.flush()  # get workspace.id

    # Login is email-only, so registration must keep email globally unique.
    existing = await db.scalar(
        select(User).where(User.email == body.email)
    )
    if existing:
        raise ConflictError("Email already registered")

    from app.models import UserRole
    user = User(
        workspace_id=workspace.id,
        email=body.email,
        hashed_password=hash_password(body.password),
        role=UserRole.admin,
    )
    db.add(user)
    await db.flush()

    access_token = create_access_token(str(user.id), str(workspace.id), user.role.value)
    raw_refresh, hashed_refresh = create_refresh_token(str(user.id))

    refresh_record = RefreshToken(
        user_id=user.id,
        token_hash=hashed_refresh,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(refresh_record)
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/login", response_model=TokenResponse)
@limiter.limit("20/minute")
async def login(request: Request, body: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.email == body.email))
    if not user or not verify_password(body.password, user.hashed_password):
        raise UnauthorizedError("Invalid credentials")
    if not user.is_active:
        raise UnauthorizedError("Account disabled")

    user.last_login_at = datetime.now(timezone.utc)

    access_token = create_access_token(str(user.id), str(user.workspace_id), user.role.value)
    raw_refresh, hashed_refresh = create_refresh_token(str(user.id))

    refresh_record = RefreshToken(
        user_id=user.id,
        token_hash=hashed_refresh,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(refresh_record)
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    token_hash = hash_refresh_token(body.refresh_token)
    record = await db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.revoked == False,
        )
    )
    if not record or record.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise UnauthorizedError("Invalid or expired refresh token")

    user = await db.get(User, record.user_id)
    if not user or not user.is_active:
        raise UnauthorizedError("User not found or disabled")

    # Rotate — revoke old, issue new
    record.revoked = True
    raw_refresh, hashed_refresh = create_refresh_token(str(user.id))
    new_record = RefreshToken(
        user_id=user.id,
        token_hash=hashed_refresh,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(new_record)

    access_token = create_access_token(str(user.id), str(user.workspace_id), user.role.value)
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/logout", status_code=204)
async def logout(body: RefreshRequest | None = None, db: AsyncSession = Depends(get_db)):
    # Logout is best-effort: if a refresh token is supplied, revoke it server-side
    # so it can't be reused. With no body we still succeed (204) — the client simply
    # drops its tokens. (Previously a missing body returned 422.)
    if body and body.refresh_token:
        token_hash = hash_refresh_token(body.refresh_token)
        record = await db.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        if record:
            record.revoked = True
            await db.commit()


@router.get("/me")
async def get_me(
    token: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_with_rls),
):
    user_id = uuid.UUID(token["sub"])
    user = await db.get(User, user_id)
    if not user:
        raise NotFoundError("User not found")
    return {
        "id": str(user.id),
        "email": user.email,
        "role": user.role.value,
        "workspace_id": str(user.workspace_id),
        "is_active": user.is_active,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }
