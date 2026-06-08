import uuid
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.middleware.auth import get_db_with_rls, require_member_or_above, require_any_role
from app.models import ModelConfiguration, EvaluationTemplate
from app.schemas import (
    ModelConfigCreate, ModelConfigResponse,
    EvalTemplateCreate, EvalTemplateResponse, Page,
)
from app.core.exceptions import NotFoundError

# ── Model configurations ──────────────────────────────────────────────────

router = APIRouter(prefix="/model-configs", tags=["model-configs"])


@router.post("/", response_model=ModelConfigResponse, status_code=201,
             dependencies=[Depends(require_member_or_above)])
async def create_model_config(body: ModelConfigCreate, db: AsyncSession = Depends(get_db_with_rls),
                               token=Depends(require_member_or_above)):
    import uuid as _uuid
    cfg = ModelConfiguration(
        workspace_id=_uuid.UUID(token["workspace_id"]),
        **body.model_dump(),
    )
    db.add(cfg)
    await db.commit()
    await db.refresh(cfg)
    return cfg


@router.get("/", response_model=Page[ModelConfigResponse], dependencies=[Depends(require_any_role)])
async def list_model_configs(page: int = 1, page_size: int = 20,
                              db: AsyncSession = Depends(get_db_with_rls),
                              token=Depends(require_any_role)):
    import uuid as _uuid
    workspace_id = _uuid.UUID(token["workspace_id"])
    q = select(ModelConfiguration).where(ModelConfiguration.workspace_id == workspace_id)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    items = (await db.scalars(q.offset((page - 1) * page_size).limit(page_size))).all()
    return Page(items=items, total=total, page=page, page_size=page_size, pages=-(-total // page_size))
