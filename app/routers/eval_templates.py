import uuid
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.middleware.auth import get_db_with_rls, require_member_or_above, require_any_role
from app.models import EvaluationTemplate
from app.schemas import EvalTemplateCreate, EvalTemplateResponse, Page
from app.core.exceptions import NotFoundError

router = APIRouter(prefix="/eval-templates", tags=["eval-templates"])


@router.post("/", response_model=EvalTemplateResponse, status_code=201,
             dependencies=[Depends(require_member_or_above)])
async def create_eval_template(body: EvalTemplateCreate, db: AsyncSession = Depends(get_db_with_rls),
                                token=Depends(require_member_or_above)):
    import uuid as _uuid
    tmpl = EvaluationTemplate(
        workspace_id=_uuid.UUID(token["workspace_id"]),
        name=body.name,
        description=body.description,
        metric_configs=body.metric_configs,
    )
    db.add(tmpl)
    await db.commit()
    await db.refresh(tmpl)
    return tmpl


@router.get("/", response_model=Page[EvalTemplateResponse], dependencies=[Depends(require_any_role)])
async def list_eval_templates(page: int = 1, page_size: int = 20,
                               db: AsyncSession = Depends(get_db_with_rls),
                               token=Depends(require_any_role)):
    import uuid as _uuid
    workspace_id = _uuid.UUID(token["workspace_id"])
    q = select(EvaluationTemplate).where(EvaluationTemplate.workspace_id == workspace_id)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    items = (await db.scalars(q.offset((page - 1) * page_size).limit(page_size))).all()
    return Page(items=items, total=total, page=page, page_size=page_size, pages=-(-total // page_size))


@router.get("/{template_id}", response_model=EvalTemplateResponse, dependencies=[Depends(require_any_role)])
async def get_eval_template(template_id: uuid.UUID, db: AsyncSession = Depends(get_db_with_rls)):
    t = await db.get(EvaluationTemplate, template_id)
    if not t:
        raise NotFoundError("Evaluation template not found")
    return t
