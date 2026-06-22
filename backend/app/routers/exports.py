import uuid
from fastapi import APIRouter, Depends
from fastapi.responses import Response

from app.middleware.auth import get_db_with_rls, require_any_role
from app.services.xlsx_export import build_run_xlsx
from app.services.pdf_report import build_run_pdf
from app.core.exceptions import NotFoundError
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import EvaluationRun
from sqlalchemy import select

router = APIRouter(prefix="/projects/{project_id}/runs", tags=["exports"])


@router.get("/{run_id}/export/xlsx",
            response_class=Response,
            dependencies=[Depends(require_any_role)])
async def export_xlsx(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    run = await db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.project_id == project_id,
        )
    )
    if not run:
        raise NotFoundError("Run not found")

    xlsx_bytes = await build_run_xlsx(db, run_id)
    filename = f"benchmind_run_{str(run_id)[:8]}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{run_id}/export/pdf",
            response_class=Response,
            dependencies=[Depends(require_any_role)])
async def export_pdf(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    run = await db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.project_id == project_id,
        )
    )
    if not run:
        raise NotFoundError("Run not found")

    pdf_bytes = await build_run_pdf(db, run_id)
    filename = f"benchmind_report_{str(run_id)[:8]}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
