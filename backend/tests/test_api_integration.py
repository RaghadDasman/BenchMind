"""
API Integration Tests — FastAPI TestClient layer.

Tests the HTTP contract (status codes, response schema, auth enforcement,
rate-limit headers) using httpx.AsyncClient with mocked database sessions.
No real PostgreSQL or Redis required.

Run:
    pytest tests/test_api_integration.py -v
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.security import create_access_token, hash_password
from app.database import get_db
from app.main import app
from app.middleware.auth import get_db_with_rls
from app.models import UserRole, DocumentCollection


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

BASE = "/api/v1"

_WS_ID  = uuid.uuid4()
_USER_ID = uuid.uuid4()
_PROJ_ID = uuid.uuid4()
_DS_ID   = uuid.uuid4()


def _user_obj(email: str = "alice@test.com", password: str = "Secret123!"):
    """Minimal SQLAlchemy-like object that looks like a User row."""
    u = MagicMock()
    u.id = _USER_ID
    u.email = email
    u.hashed_password = hash_password(password)
    u.workspace_id = _WS_ID
    u.role = UserRole.admin
    u.is_active = True
    u.last_login_at = None
    u.created_at = datetime.now(timezone.utc)
    return u


def _project_obj(name: str = "My Project"):
    p = MagicMock()
    p.id = _PROJ_ID
    p.workspace_id = _WS_ID
    p.name = name
    p.description = None
    p.created_at = datetime.now(timezone.utc)
    p.updated_at = None
    return p


def _make_session(
    *,
    scalar_return=None,
    scalars_items: list | None = None,
    get_map: dict | None = None,
) -> AsyncMock:
    """
    Build a minimal async session mock.
    scalar_return  — what db.scalar(...) returns
    scalars_items  — list returned by db.scalars(...).all()
    get_map        — {ModelClass: object} for db.get(Model, id) lookups
    """
    # Build session as plain MagicMock, then wire async methods individually.
    # SQLAlchemy 2.0: add() is sync; flush/commit/rollback/close/scalar/scalars/get/execute/refresh are async.
    session = MagicMock()

    # ── async methods ────────────────────────────────────────────────────
    session.scalar = AsyncMock(return_value=scalar_return)

    scalars_result = MagicMock()
    scalars_result.all.return_value = scalars_items or []
    session.scalars = AsyncMock(return_value=scalars_result)

    async def _get(model, pk):
        return get_map.get(model) if get_map else None

    session.get = AsyncMock(side_effect=_get)
    session.flush   = AsyncMock(return_value=None)
    session.commit  = AsyncMock(return_value=None)
    session.rollback = AsyncMock(return_value=None)
    session.close   = AsyncMock(return_value=None)
    session.execute = AsyncMock(return_value=MagicMock())

    async def _refresh(obj):
        pass

    session.refresh = AsyncMock(side_effect=_refresh)

    # ── sync methods ──────────────────────────────────────────────────────
    def _add(obj):
        if hasattr(obj, "id") and obj.id is None:
            obj.id = uuid.uuid4()
        if hasattr(obj, "created_at") and obj.created_at is None:
            obj.created_at = datetime.now(timezone.utc)

    session.add = MagicMock(side_effect=_add)
    return session


def _valid_token(
    user_id: str | None = None,
    workspace_id: str | None = None,
    role: str = "admin",
) -> str:
    return create_access_token(
        str(user_id or _USER_ID),
        str(workspace_id or _WS_ID),
        role,
    )


def _override_db(session: AsyncMock):
    """Return a dependency-override factory that yields the given session."""
    async def _dep() -> AsyncGenerator:
        yield session

    return _dep


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    """Fresh ASGI client, no dependency overrides."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def authed_client() -> AsyncGenerator[tuple[AsyncClient, str], None]:
    """
    Client with a valid JWT pre-set in Authorization header.
    DB dependency is overridden with a session that returns a Project list.
    """
    token = _valid_token()
    session = _make_session(
        scalar_return=1,          # count query for Page
        scalars_items=[_project_obj()],
    )
    app.dependency_overrides[get_db_with_rls] = _override_db(session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        c.headers["Authorization"] = f"Bearer {token}"
        yield c, token
    app.dependency_overrides.pop(get_db_with_rls, None)


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 1: Health check
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_health_ok(client: AsyncClient):
    resp = await client.get(f"{BASE}/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "version" in data


@pytest.mark.asyncio
async def test_root_health_ok(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 2: Auth — register
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_register_success(client: AsyncClient):
    session = _make_session(scalar_return=None)  # no existing user
    app.dependency_overrides[get_db] = _override_db(session)
    try:
        resp = await client.post(f"{BASE}/auth/register", json={
            "email": "new@test.com",
            "password": "Secret123!",
            "workspace_name": "ACME Corp",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"
        assert data["expires_in"] > 0
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_register_duplicate_email_returns_409(client: AsyncClient):
    existing_user = _user_obj("dup@test.com")
    session = _make_session(scalar_return=existing_user)
    app.dependency_overrides[get_db] = _override_db(session)
    try:
        resp = await client.post(f"{BASE}/auth/register", json={
            "email": "dup@test.com",
            "password": "Secret123!",
            "workspace_name": "Dup Corp",
        })
        assert resp.status_code == 409
        assert "already registered" in resp.json()["detail"].lower()
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_register_invalid_body_returns_422(client: AsyncClient):
    resp = await client.post(f"{BASE}/auth/register", json={"email": "bad"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_register_short_password_returns_422(client: AsyncClient):
    resp = await client.post(f"{BASE}/auth/register", json={
        "email": "x@test.com",
        "password": "short",
        "workspace_name": "X",
    })
    assert resp.status_code == 422


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 3: Auth — login
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_login_success(client: AsyncClient):
    user = _user_obj("alice@test.com", "Secret123!")
    session = _make_session(scalar_return=user)
    app.dependency_overrides[get_db] = _override_db(session)
    try:
        resp = await client.post(f"{BASE}/auth/login", json={
            "email": "alice@test.com",
            "password": "Secret123!",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert "refresh_token" in data
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_login_wrong_password_returns_401(client: AsyncClient):
    user = _user_obj("alice@test.com", "Secret123!")
    session = _make_session(scalar_return=user)
    app.dependency_overrides[get_db] = _override_db(session)
    try:
        resp = await client.post(f"{BASE}/auth/login", json={
            "email": "alice@test.com",
            "password": "WrongPass!",
        })
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_login_unknown_user_returns_401(client: AsyncClient):
    session = _make_session(scalar_return=None)   # user not found
    app.dependency_overrides[get_db] = _override_db(session)
    try:
        resp = await client.post(f"{BASE}/auth/login", json={
            "email": "ghost@test.com",
            "password": "Secret123!",
        })
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_login_disabled_user_returns_401(client: AsyncClient):
    user = _user_obj("disabled@test.com", "Secret123!")
    user.is_active = False
    session = _make_session(scalar_return=user)
    app.dependency_overrides[get_db] = _override_db(session)
    try:
        resp = await client.post(f"{BASE}/auth/login", json={
            "email": "disabled@test.com",
            "password": "Secret123!",
        })
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 4: Auth enforcement — protected endpoints return 401 without token
# ─────────────────────────────────────────────────────────────────────────────

PROTECTED_ROUTES = [
    ("GET",  "/api/v1/projects/"),
    ("POST", "/api/v1/projects/"),
    ("GET",  f"/api/v1/projects/{_PROJ_ID}/runs/"),
    ("GET",  "/api/v1/model-configs/"),
    ("GET",  "/api/v1/eval-templates/"),
    ("GET",  "/api/v1/auth/me"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", PROTECTED_ROUTES)
async def test_protected_without_token_returns_401(
    client: AsyncClient,
    method: str,
    path: str,
):
    resp = await client.request(method, path)
    assert resp.status_code == 401, f"{method} {path} should be 401 but got {resp.status_code}"


@pytest.mark.asyncio
async def test_invalid_token_returns_401(client: AsyncClient):
    resp = await client.get(
        f"{BASE}/projects/",
        headers={"Authorization": "Bearer this.is.not.a.valid.jwt"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_malformed_authorization_header_returns_401(client: AsyncClient):
    resp = await client.get(
        f"{BASE}/projects/",
        headers={"Authorization": "NotBearer abc"},
    )
    assert resp.status_code == 401 or resp.status_code == 403


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 5: Protected endpoints — valid token
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_projects_with_valid_token(authed_client):
    c, _ = authed_client
    resp = await c.get(f"{BASE}/projects/")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "total" in data
    assert isinstance(data["items"], list)


@pytest.mark.asyncio
async def test_create_project_returns_201(authed_client):
    c, _ = authed_client
    proj = _project_obj("New Project")
    # Override session for this test to return the new project on refresh
    session = _make_session()
    session.refresh.side_effect = lambda obj: setattr(obj, "id", proj.id) or setattr(obj, "created_at", proj.created_at) or None
    app.dependency_overrides[get_db_with_rls] = _override_db(session)
    try:
        resp = await c.post(f"{BASE}/projects/", json={
            "name": "New Project",
            "description": "Testing",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "New Project"
    finally:
        app.dependency_overrides.pop(get_db_with_rls, None)


@pytest.mark.asyncio
async def test_get_nonexistent_project_returns_404(authed_client):
    c, _ = authed_client
    fake_id = uuid.uuid4()
    session = _make_session(get_map={})   # db.get returns None for everything
    app.dependency_overrides[get_db_with_rls] = _override_db(session)
    try:
        resp = await c.get(f"{BASE}/projects/{fake_id}")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db_with_rls, None)


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 6: Rate limiting — 429 after exceeding limit
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_register_rate_limit_returns_429():
    """
    Register limit is 10/minute. After 11 identical rapid-fire requests
    from the same IP the 11th should be 429.
    """
    session = _make_session(scalar_return=None)
    app.dependency_overrides[get_db] = _override_db(session)

    # slowapi uses in-memory storage by default; reset between test runs
    from app.middleware.rate_limit import limiter
    limiter._storage.reset()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Forwarded-For": "10.0.0.1"},
        ) as c:
            last_status = None
            for i in range(12):
                resp = await c.post(f"{BASE}/auth/register", json={
                    "email": f"user{i}@test.com",
                    "password": "Secret123!",
                    "workspace_name": f"Workspace{i}",
                })
                last_status = resp.status_code

            assert last_status == 429, (
                f"Expected 429 after exceeding rate limit, got {last_status}"
            )
    finally:
        app.dependency_overrides.pop(get_db, None)
        try:
            limiter._storage.reset()
        except Exception:
            pass


@pytest.mark.asyncio
async def test_login_rate_limit_returns_429():
    """Login limit is 20/minute. 21st request should be 429."""
    session = _make_session(scalar_return=None)   # user not found → 401
    app.dependency_overrides[get_db] = _override_db(session)

    from app.middleware.rate_limit import limiter
    limiter._storage.reset()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Forwarded-For": "10.0.0.2"},
        ) as c:
            last_status = None
            for _ in range(22):
                resp = await c.post(f"{BASE}/auth/login", json={
                    "email": "x@test.com",
                    "password": "wrong",
                })
                last_status = resp.status_code

            assert last_status == 429
    finally:
        app.dependency_overrides.pop(get_db, None)
        try:
            limiter._storage.reset()
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# SECTION: Document upload — regression for the E2E-found 500
# (POST /document-collections/{id}/documents used `body["filename"]` on an
#  untyped dict → unhandled KeyError → 500 on a missing field. Now a Pydantic
#  model validates the body → clean 422. These lock that contract.)
# ─────────────────────────────────────────────────────────────────────────────

def _collection_obj():
    col = MagicMock()
    col.id = uuid.uuid4()
    col.workspace_id = _WS_ID
    col.name = "col"
    return col


@pytest.mark.asyncio
async def test_add_document_missing_filename_returns_422():
    token = _valid_token()
    session = _make_session()
    app.dependency_overrides[get_db_with_rls] = _override_db(session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            c.headers["Authorization"] = f"Bearer {token}"
            resp = await c.post(
                f"{BASE}/document-collections/{uuid.uuid4()}/documents",
                json={"content": "no filename provided"},
            )
            # must be a clean validation error, NOT a 500
            assert resp.status_code == 422
    finally:
        app.dependency_overrides.pop(get_db_with_rls, None)


@pytest.mark.asyncio
async def test_add_document_valid_returns_201():
    token = _valid_token()
    col = _collection_obj()
    session = _make_session(get_map={DocumentCollection: col})
    app.dependency_overrides[get_db_with_rls] = _override_db(session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            c.headers["Authorization"] = f"Bearer {token}"
            resp = await c.post(
                f"{BASE}/document-collections/{col.id}/documents",
                json={"filename": "d.txt", "content": "hello world"},
            )
            assert resp.status_code == 201
            body = resp.json()
            assert body["filename"] == "d.txt"
            assert body["char_count"] == len("hello world")
    finally:
        app.dependency_overrides.pop(get_db_with_rls, None)
