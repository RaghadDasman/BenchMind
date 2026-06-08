"""
WebSocket endpoint for real-time evaluation run progress.

Streams a JSON payload every 2 seconds until the run reaches
a terminal state (completed | failed | cancelled).

Client usage:
  const ws = new WebSocket(`ws://localhost:8000/api/v1/projects/${pid}/runs/${runId}/ws?token=<jwt>`);
  ws.onmessage = ({ data }) => { const update = JSON.parse(data); ... };
"""

import asyncio
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy import select

from app.config import get_settings
from app.core.security import decode_access_token
from app.models import EvaluationRun, RunStatus

router = APIRouter(prefix="/projects/{project_id}/runs", tags=["websocket"])
settings = get_settings()

TERMINAL_STATES = {RunStatus.completed, RunStatus.failed, RunStatus.cancelled}


@router.websocket("/{run_id}/ws")
async def run_progress_ws(
    websocket: WebSocket,
    project_id: uuid.UUID,
    run_id: uuid.UUID,
):
    """
    Stream live progress for an evaluation run.
    JWT token must be passed as ?token=<access_token> query param.
    """
    # Authenticate via query param (WebSocket can't use headers)
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=4001, reason="Missing token")
        return
    try:
        decode_access_token(token)
    except ValueError:
        await websocket.close(code=4003, reason="Invalid token")
        return

    await websocket.accept()

    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    try:
        while True:
            async with Session() as db:
                run: EvaluationRun | None = await db.get(EvaluationRun, run_id)

            if not run:
                await websocket.send_json({"error": "Run not found"})
                break

            progress_pct = (
                round(run.processed_rows / run.total_rows * 100, 1)
                if run.total_rows else 0.0
            )

            payload = {
                "run_id": str(run.id),
                "status": run.status.value,
                "total_rows": run.total_rows,
                "processed_rows": run.processed_rows,
                "failed_rows": run.failed_rows,
                "progress_pct": progress_pct,
                "started_at": run.started_at.isoformat() if run.started_at else None,
                "completed_at": run.completed_at.isoformat() if run.completed_at else None,
                "error_message": run.error_message,
            }
            await websocket.send_json(payload)

            if run.status in TERMINAL_STATES:
                break

            await asyncio.sleep(2)

    except WebSocketDisconnect:
        pass
    except Exception as exc:
        try:
            await websocket.send_json({"error": str(exc)})
        except Exception:
            pass
    finally:
        await engine.dispose()
        try:
            await websocket.close()
        except Exception:
            pass
