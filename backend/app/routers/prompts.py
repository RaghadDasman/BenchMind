import re
import uuid
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.middleware.auth import get_db_with_rls, require_member_or_above, require_any_role
from app.models import PromptTemplate, PromptStatus
from app.schemas import (
    Page, PromptCreate, PromptUpdate, PromptStatusUpdate,
    PromptResponse, PromptCompileRequest, PromptCompileResponse,
)
from app.core.exceptions import NotFoundError

router = APIRouter(prefix="/projects/{project_id}/prompts", tags=["prompts"])

_VAR_PATTERN = re.compile(r"\{\{(\w+)\}\}")


def _extract_variables(content: str) -> list[str]:
    return list(dict.fromkeys(_VAR_PATTERN.findall(content)))


def _compile_prompt(content: str, variables: dict[str, str]) -> tuple[str, list[str]]:
    required = _extract_variables(content)
    missing = [v for v in required if v not in variables]
    compiled = content
    for key, val in variables.items():
        compiled = compiled.replace(f"{{{{{key}}}}}", val)
    return compiled, missing


@router.post("/", response_model=PromptResponse, status_code=201,
             dependencies=[Depends(require_member_or_above)])
async def create_prompt(
    project_id: uuid.UUID,
    body: PromptCreate,
    db: AsyncSession = Depends(get_db_with_rls),
):
    variables = _extract_variables(body.content)
    prompt = PromptTemplate(
        project_id=project_id,
        name=body.name,
        content=body.content,
        variables=variables,
        version=1,
        commit_message=body.commit_message,
    )
    db.add(prompt)
    await db.commit()
    await db.refresh(prompt)
    return prompt


@router.get("/", response_model=Page[PromptResponse],
            dependencies=[Depends(require_any_role)])
async def list_prompts(
    project_id: uuid.UUID,
    name: str | None = None,
    page: int = 1,
    page_size: int = 20,
    db: AsyncSession = Depends(get_db_with_rls),
):
    q = select(PromptTemplate).where(PromptTemplate.project_id == project_id)
    if name:
        q = q.where(PromptTemplate.name == name)
    q = q.order_by(PromptTemplate.created_at.desc())

    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    items = (await db.scalars(q.offset((page - 1) * page_size).limit(page_size))).all()
    return Page(items=items, total=total, page=page, page_size=page_size, pages=-(-total // page_size))


@router.get("/{prompt_id}", response_model=PromptResponse,
            dependencies=[Depends(require_any_role)])
async def get_prompt(
    project_id: uuid.UUID,
    prompt_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    prompt = await db.scalar(
        select(PromptTemplate).where(
            PromptTemplate.id == prompt_id,
            PromptTemplate.project_id == project_id,
        )
    )
    if not prompt:
        raise NotFoundError("Prompt not found")
    return prompt


@router.post("/{prompt_id}/versions", response_model=PromptResponse, status_code=201,
             dependencies=[Depends(require_member_or_above)])
async def create_version(
    project_id: uuid.UUID,
    prompt_id: uuid.UUID,
    body: PromptUpdate,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """Saving an existing prompt creates a new version record, preserving history."""
    parent = await db.scalar(
        select(PromptTemplate).where(
            PromptTemplate.id == prompt_id,
            PromptTemplate.project_id == project_id,
        )
    )
    if not parent:
        raise NotFoundError("Prompt not found")

    max_version = await db.scalar(
        select(func.max(PromptTemplate.version)).where(
            PromptTemplate.project_id == project_id,
            PromptTemplate.name == parent.name,
        )
    ) or 0

    variables = _extract_variables(body.content)
    new_version = PromptTemplate(
        project_id=project_id,
        parent_id=prompt_id,
        name=parent.name,
        content=body.content,
        variables=variables,
        version=max_version + 1,
        commit_message=body.commit_message,
    )
    db.add(new_version)
    await db.commit()
    await db.refresh(new_version)
    return new_version


@router.patch("/{prompt_id}/status", response_model=PromptResponse,
              dependencies=[Depends(require_member_or_above)])
async def update_status(
    project_id: uuid.UUID,
    prompt_id: uuid.UUID,
    body: PromptStatusUpdate,
    db: AsyncSession = Depends(get_db_with_rls),
):
    prompt = await db.scalar(
        select(PromptTemplate).where(
            PromptTemplate.id == prompt_id,
            PromptTemplate.project_id == project_id,
        )
    )
    if not prompt:
        raise NotFoundError("Prompt not found")
    prompt.status = body.status
    await db.commit()
    await db.refresh(prompt)
    return prompt


@router.post("/{prompt_id}/compile", response_model=PromptCompileResponse,
             dependencies=[Depends(require_any_role)])
async def compile_prompt(
    project_id: uuid.UUID,
    prompt_id: uuid.UUID,
    body: PromptCompileRequest,
    db: AsyncSession = Depends(get_db_with_rls),
):
    prompt = await db.scalar(
        select(PromptTemplate).where(
            PromptTemplate.id == prompt_id,
            PromptTemplate.project_id == project_id,
        )
    )
    if not prompt:
        raise NotFoundError("Prompt not found")

    compiled, missing = _compile_prompt(prompt.content, body.variables)
    return PromptCompileResponse(compiled=compiled, missing_variables=missing)
