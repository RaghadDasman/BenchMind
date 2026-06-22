"""
RBAC enforcement tests — proves `require_role` actually DENIES under-privileged
roles, not just that the dependency exists.

These run fully on mocked DB sessions: role-gating happens at the dependency
layer (it reads only the JWT `role` claim via get_current_user), so a denied
request returns 403 BEFORE the handler — and the allowed request only has to
clear the gate. No real PostgreSQL needed.

Role matrix under test:
    POST   /projects/{id}/datasets/   require_member_or_above  (admin, member)
    DELETE /projects/{id}             require_admin            (admin only)
    GET    /projects/{id}/datasets/   require_any_role         (everyone)
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.middleware.auth import get_db_with_rls
from app.models import Project

# Reuse the mock-session + token helpers from the integration suite so the two
# files stay in lockstep.
from tests.test_api_integration import (
    BASE, _WS_ID, _PROJ_ID, _make_session, _override_db, _valid_token,
)


def _client_with(session, role: str) -> AsyncClient:
    app.dependency_overrides[get_db_with_rls] = _override_db(session)
    c = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    c.headers["Authorization"] = f"Bearer {_valid_token(role=role)}"
    return c


def _proj_obj():
    p = Project()
    p.id = _PROJ_ID
    p.workspace_id = _WS_ID
    p.name = "P"
    p.created_at = datetime.now(timezone.utc)
    return p


# ── Denials: under-privileged role → 403 (gate fires before handler) ──────────

@pytest.mark.asyncio
async def test_viewer_cannot_create_dataset():
    session = _make_session()
    c = _client_with(session, role="viewer")
    try:
        resp = await c.post(f"{BASE}/projects/{_PROJ_ID}/datasets/", json={
            "name": "ds", "task_type": "QA_TRUTHFULNESS",
        })
        assert resp.status_code == 403, resp.text
    finally:
        await c.aclose()
        app.dependency_overrides.pop(get_db_with_rls, None)


@pytest.mark.asyncio
async def test_viewer_cannot_delete_project():
    session = _make_session(get_map={Project: _proj_obj()})
    c = _client_with(session, role="viewer")
    try:
        resp = await c.delete(f"{BASE}/projects/{_PROJ_ID}")
        assert resp.status_code == 403, resp.text
    finally:
        await c.aclose()
        app.dependency_overrides.pop(get_db_with_rls, None)


@pytest.mark.asyncio
async def test_member_cannot_delete_project():
    """A member is NOT an admin — delete must still be forbidden."""
    session = _make_session(get_map={Project: _proj_obj()})
    c = _client_with(session, role="member")
    try:
        resp = await c.delete(f"{BASE}/projects/{_PROJ_ID}")
        assert resp.status_code == 403, resp.text
    finally:
        await c.aclose()
        app.dependency_overrides.pop(get_db_with_rls, None)


# ── Allowances: sufficient role clears the gate ───────────────────────────────

@pytest.mark.asyncio
async def test_admin_can_delete_project():
    session = _make_session(get_map={Project: _proj_obj()})
    session.delete = AsyncMock(return_value=None)
    c = _client_with(session, role="admin")
    try:
        resp = await c.delete(f"{BASE}/projects/{_PROJ_ID}")
        assert resp.status_code == 204, resp.text
    finally:
        await c.aclose()
        app.dependency_overrides.pop(get_db_with_rls, None)


@pytest.mark.asyncio
async def test_member_passes_dataset_create_gate():
    """A member must clear the member-or-above gate (i.e. NOT 403/401).

    We only assert the request reached the HANDLER (the role gate let it
    through) — not that the mock produces a perfectly serialisable Dataset, so
    `raise_app_exceptions=False` lets a downstream serialisation 500 surface as
    a response instead of bubbling out of the client.
    """
    session = _make_session()
    app.dependency_overrides[get_db_with_rls] = _override_db(session)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    c = AsyncClient(transport=transport, base_url="http://test")
    c.headers["Authorization"] = f"Bearer {_valid_token(role='member')}"
    try:
        resp = await c.post(f"{BASE}/projects/{_PROJ_ID}/datasets/", json={
            "name": "ds", "task_type": "QA_TRUTHFULNESS",
        })
        assert resp.status_code not in (401, 403), resp.text
    finally:
        await c.aclose()
        app.dependency_overrides.pop(get_db_with_rls, None)


@pytest.mark.asyncio
async def test_viewer_can_list_datasets():
    """Positive control: a viewer is NOT over-blocked on read-only routes."""
    session = _make_session(scalar_return=0, scalars_items=[])
    c = _client_with(session, role="viewer")
    try:
        resp = await c.get(f"{BASE}/projects/{_PROJ_ID}/datasets/")
        assert resp.status_code == 200, resp.text
    finally:
        await c.aclose()
        app.dependency_overrides.pop(get_db_with_rls, None)
