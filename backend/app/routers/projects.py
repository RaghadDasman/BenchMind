import uuid
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.middleware.auth import get_db_with_rls, require_member_or_above, require_any_role, require_admin
from app.models import Project
from app.schemas import ProjectCreate, ProjectUpdate, ProjectResponse, Page
from app.core.exceptions import NotFoundError

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("/", response_model=ProjectResponse, status_code=201,
             dependencies=[Depends(require_member_or_above)])
async def create_project(body: ProjectCreate, db: AsyncSession = Depends(get_db_with_rls),
                         token=Depends(require_member_or_above)):
    project = Project(
        workspace_id=token["workspace_id"],
        name=body.name,
        description=body.description,
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


@router.get("/", response_model=Page[ProjectResponse], dependencies=[Depends(require_any_role)])
async def list_projects(page: int = 1, page_size: int = 20,
                        db: AsyncSession = Depends(get_db_with_rls),
                        token=Depends(require_any_role)):
    import uuid as _uuid
    workspace_id = _uuid.UUID(token["workspace_id"])
    q = select(Project).where(Project.workspace_id == workspace_id).order_by(Project.created_at.desc())
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    items = (await db.scalars(q.offset((page - 1) * page_size).limit(page_size))).all()
    return Page(items=items, total=total, page=page, page_size=page_size, pages=-(-total // page_size))


@router.get("/{project_id}", response_model=ProjectResponse, dependencies=[Depends(require_any_role)])
async def get_project(project_id: uuid.UUID, db: AsyncSession = Depends(get_db_with_rls)):
    p = await db.get(Project, project_id)
    if not p:
        raise NotFoundError("Project not found")
    return p


@router.patch("/{project_id}", response_model=ProjectResponse, dependencies=[Depends(require_member_or_above)])
async def update_project(project_id: uuid.UUID, body: ProjectUpdate,
                         db: AsyncSession = Depends(get_db_with_rls)):
    p = await db.get(Project, project_id)
    if not p:
        raise NotFoundError("Project not found")
    if body.name is not None:
        p.name = body.name
    if body.description is not None:
        p.description = body.description
    await db.commit()
    await db.refresh(p)
    return p


@router.delete("/{project_id}", status_code=204, dependencies=[Depends(require_admin)])
async def delete_project(project_id: uuid.UUID, db: AsyncSession = Depends(get_db_with_rls)):
    p = await db.get(Project, project_id)
    if not p:
        raise NotFoundError("Project not found")
    await db.delete(p)
    await db.commit()
