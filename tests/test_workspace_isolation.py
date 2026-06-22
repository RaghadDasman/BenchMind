"""
Workspace isolation (RLS) — REAL-DATABASE integration test.

Unlike the mocked integration suite, this proves the actual PostgreSQL
Row-Level Security policies isolate tenants: with `app.workspace_id` set to
workspace A, workspace B's rows are INVISIBLE — even by primary key.

Why a separate, opt-in test
---------------------------
RLS is enforced by PostgreSQL, not by Python, so it cannot be exercised against
mocked sessions. It also CANNOT be validated while connected as a SUPERUSER or a
BYPASSRLS role (Postgres skips RLS for them) — which is exactly the default
`benchmind` user. This test therefore:

  * is SKIPPED unless TEST_DATABASE_URL is set, and
  * SKIPS (loudly) if that connection's role can bypass RLS, telling you to point
    it at the least-privilege role from scripts/create_app_role.sql.

Run it:
    # 1. apply migrations (as the superuser) and create the app role:
    #    alembic upgrade head
    #    psql ... < scripts/create_app_role.sql
    # 2. point this test at the NON-superuser role:
    export TEST_DATABASE_URL="postgresql+asyncpg://benchmind_app:benchmind_app@127.0.0.1:55432/benchmind"
    pytest tests/test_workspace_isolation.py -v
"""
from __future__ import annotations

import os
import uuid

import pytest

TEST_DB_URL = os.getenv("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL,
    reason="Set TEST_DATABASE_URL (a NOSUPERUSER/NOBYPASSRLS role) to run the RLS isolation test.",
)


async def _set_ws(conn, ws_id) -> None:
    from sqlalchemy import text
    await conn.execute(
        text("SELECT set_config('app.workspace_id', :w, true)"), {"w": str(ws_id)}
    )


@pytest.mark.asyncio
async def test_rls_isolates_projects_across_workspaces():
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(TEST_DB_URL)

    ws_a, ws_b = uuid.uuid4(), uuid.uuid4()
    proj_a, proj_b = uuid.uuid4(), uuid.uuid4()

    try:
        # ── Guard: RLS is meaningless if this role can bypass it ─────────────
        async with engine.connect() as conn:
            row = (await conn.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            ))).first()
        if row and (row[0] or row[1]):
            pytest.skip(
                "Connected role can BYPASS RLS (superuser/bypassrls). Point "
                "TEST_DATABASE_URL at the benchmind_app role to get a real test."
            )

        # ── Seed: two workspaces (not RLS-bound) + one project each, where each
        # project is inserted UNDER ITS OWN workspace context so the policy's
        # WITH CHECK clause accepts it. ──────────────────────────────────────
        async with engine.begin() as conn:
            for ws, name in ((ws_a, "WS-A"), (ws_b, "WS-B")):
                await conn.execute(
                    text("INSERT INTO workspaces (id, name, slug) VALUES (:id, :n, :s)"),
                    {"id": str(ws), "n": name, "s": f"slug-{ws}"},
                )
            await _set_ws(conn, ws_a)
            await conn.execute(
                text("INSERT INTO projects (id, workspace_id, name) VALUES (:id, :w, :n)"),
                {"id": str(proj_a), "w": str(ws_a), "n": "Project A"},
            )
            await _set_ws(conn, ws_b)
            await conn.execute(
                text("INSERT INTO projects (id, workspace_id, name) VALUES (:id, :w, :n)"),
                {"id": str(proj_b), "w": str(ws_b), "n": "Project B"},
            )

        # ── Assert isolation: under context A, only A's project is visible ────
        async with engine.connect() as conn:
            await _set_ws(conn, ws_a)
            visible = {
                r[0] for r in (await conn.execute(
                    text("SELECT id FROM projects WHERE id IN (:a, :b)"),
                    {"a": str(proj_a), "b": str(proj_b)},
                )).all()
            }
            assert uuid.UUID(str(proj_a)) in visible or str(proj_a) in {str(x) for x in visible}
            # B is invisible even though we query it by primary key:
            assert str(proj_b) not in {str(x) for x in visible}

        # ── Assert deny-by-default: no workspace context → no rows at all ─────
        async with engine.connect() as conn:
            n = (await conn.execute(
                text("SELECT count(*) FROM projects WHERE id IN (:a, :b)"),
                {"a": str(proj_a), "b": str(proj_b)},
            )).scalar()
            assert n == 0, "Unset app.workspace_id must deny (NULLIF-safe), saw rows"

    finally:
        # Cleanup: delete each project under its own context, then workspaces.
        async with engine.begin() as conn:
            await _set_ws(conn, ws_a)
            await conn.execute(text("DELETE FROM projects WHERE id = :id"), {"id": str(proj_a)})
            await _set_ws(conn, ws_b)
            await conn.execute(text("DELETE FROM projects WHERE id = :id"), {"id": str(proj_b)})
            await conn.execute(
                text("DELETE FROM workspaces WHERE id IN (:a, :b)"),
                {"a": str(ws_a), "b": str(ws_b)},
            )
        await engine.dispose()
