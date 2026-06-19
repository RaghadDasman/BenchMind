"""Enforce RLS: workspace policies on ALL tenant tables (NULLIF-safe) + FORCE.

Migration 0001 ENABLEd RLS but (a) created the workspace_isolation policy only on
the 4 tables with a workspace_id column, leaving 6 child tables RLS-enabled with
NO policy, and (b) used ENABLE (not FORCE) so the table OWNER bypassed RLS. This
migration:
  * (re)creates workspace_isolation on all 10 tenant tables, child tables via a
    parent-join; the context is read NULLIF-safe so an empty/unset
    app.workspace_id cleanly denies (returns no rows) instead of raising a uuid
    cast error.
  * FORCEs RLS so even the table owner is subject to policy.

IMPORTANT: FORCE still does NOT apply to SUPERUSER / BYPASSRLS roles. The app must
connect as a NON-superuser role (see scripts/create_app_role.sql) for isolation to
take effect. `users` / `workspaces` / `refresh_tokens` are intentionally NOT
RLS-bound (auth needs global email lookup).

Revision ID: 0010
Revises: 0009
"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

# NULLIF → empty string becomes NULL → comparison yields no rows (clean deny),
# never an "invalid input syntax for type uuid" error.
_WS = "NULLIF(current_setting('app.workspace_id', true), '')::uuid"

# table -> row-ownership expression for the current workspace
_POLICIES = {
    # parent tables (have workspace_id directly) — recreated NULLIF-safe
    "projects":               f"workspace_id = {_WS}",
    "model_configurations":   f"workspace_id = {_WS}",
    "evaluation_templates":   f"workspace_id = {_WS}",
    "webhook_subscriptions":  f"workspace_id = {_WS}",
    # child tables (scoped via parent joins)
    "datasets":          f"project_id IN (SELECT id FROM projects WHERE workspace_id = {_WS})",
    "prompt_templates":  f"project_id IN (SELECT id FROM projects WHERE workspace_id = {_WS})",
    "evaluation_runs":   f"project_id IN (SELECT id FROM projects WHERE workspace_id = {_WS})",
    "data_rows":         ("dataset_id IN (SELECT d.id FROM datasets d JOIN projects p ON p.id = d.project_id "
                          f"WHERE p.workspace_id = {_WS})"),
    "evaluation_results": ("run_id IN (SELECT r.id FROM evaluation_runs r JOIN projects p ON p.id = r.project_id "
                           f"WHERE p.workspace_id = {_WS})"),
    "metric_scores":     ("result_id IN (SELECT er.id FROM evaluation_results er "
                          "JOIN evaluation_runs r ON r.id = er.run_id JOIN projects p ON p.id = r.project_id "
                          f"WHERE p.workspace_id = {_WS})"),
}


def upgrade() -> None:
    for table, expr in _POLICIES.items():
        op.execute(f"DROP POLICY IF EXISTS workspace_isolation ON {table}")
        op.execute(f"CREATE POLICY workspace_isolation ON {table} "
                   f"USING ({expr}) WITH CHECK ({expr})")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    # restore the original (0001) behaviour: NO FORCE, parent policies non-NULLIF,
    # child tables policy-less.
    _orig = "workspace_id = current_setting('app.workspace_id', true)::uuid"
    for table in _POLICIES:
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS workspace_isolation ON {table}")
    for table in ["projects", "model_configurations", "evaluation_templates", "webhook_subscriptions"]:
        op.execute(f"CREATE POLICY workspace_isolation ON {table} USING ({_orig})")
