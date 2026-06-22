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


@router.post("/{config_id}/versions", response_model=ModelConfigResponse, status_code=201,
             dependencies=[Depends(require_member_or_above)])
async def create_model_config_version(
    config_id: uuid.UUID,
    body: ModelConfigCreate,
    db: AsyncSession = Depends(get_db_with_rls),
    token=Depends(require_member_or_above),
):
    """PRD §9 — immutable model-config versioning (mirrors prompt versioning)."""
    parent = await db.get(ModelConfiguration, config_id)
    if not parent:
        raise NotFoundError("Model configuration not found")

    max_version = await db.scalar(
        select(func.max(ModelConfiguration.version)).where(
            ModelConfiguration.workspace_id == parent.workspace_id,
            ModelConfiguration.name == parent.name,
        )
    ) or 0

    # strip any keys we set explicitly to avoid a duplicate-kwarg TypeError
    data = body.model_dump()
    for k in ("workspace_id", "parent_id", "version"):
        data.pop(k, None)
    new_version = ModelConfiguration(
        workspace_id=parent.workspace_id,
        parent_id=config_id,
        version=max_version + 1,
        **data,
    )
    db.add(new_version)
    await db.commit()
    await db.refresh(new_version)
    return new_version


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
