"""
Usage & cost observability — PRD §1 (cost vs quality vs latency) / §7.4 (Cost).

Rolls up token usage and dollar cost across ALL runs in the workspace over a time
window (e.g. last 7 / 30 days), with per-model and per-day breakdowns. This is the
spend dashboard that turns per-call `cost_usd` into "how much did we spend this
week, on which models?".
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.auth import get_db_with_rls, require_any_role
from app.services.cost import rollup

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("/summary")
async def usage_summary(
    days: int = Query(7, ge=1, le=365, description="Look-back window in days (e.g. 7 or 30)"),
    principal: dict = Depends(require_any_role),
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    Token + cost rollup over the last `days` days for the current workspace.
    Returns totals, per-model breakdown (flagged when cost is a self-hosted
    estimate), and a per-day spend series.

    Scoped EXPLICITLY to the caller's workspace (projects.workspace_id) rather
    than relying on RLS — the app may connect as a superuser for whom RLS is
    bypassed, which would otherwise aggregate spend across ALL workspaces.
    """
    ws = principal.get("workspace_id")
    rows = (await db.execute(text("""
        SELECT to_char(r.created_at, 'YYYY-MM-DD') AS day,
               mc.provider                          AS provider,
               mc.model_name                        AS model,
               er.input_tokens                      AS input_tokens,
               er.output_tokens                     AS output_tokens,
               er.cost_usd                          AS cost_usd
        FROM evaluation_results er
        JOIN evaluation_runs r        ON r.id  = er.run_id
        JOIN projects p               ON p.id  = r.project_id
        JOIN model_configurations mc  ON mc.id = r.model_config_id
        WHERE r.created_at >= NOW() - make_interval(days => :days)
          AND p.workspace_id = CAST(:ws AS uuid)
    """), {"days": days, "ws": str(ws)})).fetchall()

    records = [{
        "day": x.day, "provider": x.provider, "model": x.model,
        "input_tokens": x.input_tokens, "output_tokens": x.output_tokens,
        "cost_usd": float(x.cost_usd or 0.0),
    } for x in rows]

    summary = rollup(records)
    summary["window_days"] = days
    return summary
