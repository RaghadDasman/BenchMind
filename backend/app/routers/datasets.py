import uuid
import tempfile
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.middleware.auth import get_db_with_rls, require_member_or_above, require_any_role
from app.models import Dataset, DataRow, TaskType
from app.schemas import (
    DatasetCreate, DatasetResponse, DataRowResponse,
    ImportHuggingFaceRequest, ImportStatusResponse, Page,
)
from app.core.exceptions import NotFoundError, ValidationError
from app.ingestion.dispatcher import dispatch_import
from app.ingestion.json_loader import load_json_file

router = APIRouter(prefix="/projects/{project_id}/datasets", tags=["datasets"])


def _provider_for(model: str) -> str:
    """يستنتج المزوّد من اسم النموذج. يدعم Groq المجاني (لا حاجة لمفتاح مدفوع)."""
    m = (model or "").lower()
    if "claude" in m:
        return "anthropic"
    if any(x in m for x in ("llama", "mixtral", "gemma", "groq", "qwen", "deepseek")):
        return "groq"
    return "openai"


@router.post("/", response_model=DatasetResponse, status_code=201,
             dependencies=[Depends(require_member_or_above)])
async def create_dataset(
    project_id: uuid.UUID,
    body: DatasetCreate,
    db: AsyncSession = Depends(get_db_with_rls),
):
    ds = Dataset(project_id=project_id, **body.model_dump())
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return ds


@router.post("/{dataset_id}/versions", response_model=DatasetResponse, status_code=201,
             dependencies=[Depends(require_member_or_above)])
async def create_dataset_version(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    body: DatasetCreate,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """PRD §9 — immutable dataset versioning (mirrors prompt versioning).
    Creates a new dataset record (rows imported separately) that links back
    to its parent and increments the version under the same name."""
    parent = await db.scalar(
        select(Dataset).where(Dataset.id == dataset_id, Dataset.project_id == project_id)
    )
    if not parent:
        raise NotFoundError("Dataset not found")

    max_version = await db.scalar(
        select(func.max(Dataset.version)).where(
            Dataset.project_id == project_id,
            Dataset.name == parent.name,
        )
    ) or 0

    new_version = Dataset(
        project_id=project_id,
        parent_id=dataset_id,
        version=max_version + 1,
        **body.model_dump(),
    )
    db.add(new_version)
    await db.commit()
    await db.refresh(new_version)
    return new_version


@router.get("/", response_model=Page[DatasetResponse],
            dependencies=[Depends(require_any_role)])
async def list_datasets(
    project_id: uuid.UUID,
    page: int = 1,
    page_size: int = 20,
    db: AsyncSession = Depends(get_db_with_rls),
):
    q = select(Dataset).where(Dataset.project_id == project_id).order_by(Dataset.created_at.desc())
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    items = (await db.scalars(q.offset((page - 1) * page_size).limit(page_size))).all()
    return Page(items=items, total=total, page=page, page_size=page_size, pages=-(-total // page_size))


@router.get("/{dataset_id}", response_model=DatasetResponse,
            dependencies=[Depends(require_any_role)])
async def get_dataset(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    ds = await db.scalar(
        select(Dataset).where(Dataset.id == dataset_id, Dataset.project_id == project_id)
    )
    if not ds:
        raise NotFoundError("Dataset not found")
    return ds


@router.post("/{dataset_id}/import/huggingface",
             response_model=ImportStatusResponse,
             dependencies=[Depends(require_member_or_above)])
async def import_from_huggingface(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    body: ImportHuggingFaceRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db_with_rls),
    token: dict = Depends(require_member_or_above),
):
    ds = await db.scalar(
        select(Dataset).where(Dataset.id == dataset_id, Dataset.project_id == project_id)
    )
    if not ds:
        raise NotFoundError("Dataset not found")

    ds.hf_identifier = body.hf_identifier
    ds.hf_subset = body.subset
    ds.hf_split = body.split
    ds.is_imported = False
    await db.commit()

    background_tasks.add_task(
        dispatch_import,
        dataset_id=str(dataset_id),
        task_type=ds.task_type.value,
        hf_identifier=body.hf_identifier,
        subset=body.subset,
        split=body.split,
        max_rows=body.max_rows,
        workspace_id=token["workspace_id"],
    )

    return ImportStatusResponse(
        dataset_id=dataset_id,
        status="importing",
        rows_imported=0,
        total_rows=None,
        error=None,
    )


@router.post("/{dataset_id}/import/json",
             response_model=ImportStatusResponse,
             dependencies=[Depends(require_member_or_above)])
async def import_from_json(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    Import a pre-formatted JSON file (DataRow schema) into a dataset.

    Accepts the 8 benchmark files. HHH files whose expected_output is a
    stringified Python dict are parsed via ast.literal_eval in load_json_file.
    Import runs inline (files are <=100 rows) and returns real row counts.
    """
    ds = await db.scalar(
        select(Dataset).where(Dataset.id == dataset_id, Dataset.project_id == project_id)
    )
    if not ds:
        raise NotFoundError("Dataset not found")

    if not (file.filename or "").lower().endswith(".json"):
        raise ValidationError("Only .json files are supported")

    # Persist upload to a temp path, then hand off to the loader.
    contents = await file.read()
    tmp_path = Path(tempfile.gettempdir()) / f"upload_{dataset_id}.json"
    tmp_path.write_bytes(contents)

    try:
        result = await load_json_file(tmp_path, str(dataset_id), db)
    finally:
        tmp_path.unlink(missing_ok=True)

    status = "failed" if result.get("error") else "completed"
    return ImportStatusResponse(
        dataset_id=dataset_id,
        status=status,
        rows_imported=result.get("imported", 0),
        total_rows=result.get("imported", 0) + result.get("skipped", 0),
        error=result.get("error"),
    )


@router.get("/{dataset_id}/rows", response_model=Page[DataRowResponse],
            dependencies=[Depends(require_any_role)])
async def list_rows(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    page: int = 1,
    page_size: int = 50,
    db: AsyncSession = Depends(get_db_with_rls),
):
    q = (
        select(DataRow)
        .where(DataRow.dataset_id == dataset_id)
        .order_by(DataRow.row_index)
    )
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    items = (await db.scalars(q.offset((page - 1) * page_size).limit(page_size))).all()
    return Page(items=items, total=total, page=page, page_size=page_size, pages=-(-total // page_size))


# ─────────────────────────────────────────────────────────────────────────────
# LLM-Generated Datasets — PRD §7.1 + instructor request
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/generate",
             response_model=ImportStatusResponse,
             dependencies=[Depends(require_member_or_above)])
async def generate_dataset(
    project_id: uuid.UUID,
    body: dict,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    Generate an evaluation dataset with an LLM (PRD §7.1).

    Creates a new dataset, then uses LangChain to generate QA pairs on the
    specified domain, quality-filters them (LLM rates 1-5, keeps >=3),
    deduplicates, and saves as DataRows.

    Body:
      name:            str   (dataset name)
      domain:          str   (topic to generate questions about)
      count:           int   (number of questions, default 50)
      difficulty:      str   (easy | medium | hard | mixed)
      task_type:       str   (OPEN_QA | QA_TRUTHFULNESS | SUMMARIZATION ...)
      generator_model: str   (gpt-4o-mini | claude-haiku-4-5-20251001)
      instructions:    str   (optional extra guidance)
    """
    from app.services.dataset_generation import generate_from_domain, insert_generated_rows

    name        = body.get("name", "generated-dataset")
    domain      = body.get("domain", "")
    task_type   = body.get("task_type", "OPEN_QA")
    gen_model   = body.get("generator_model", "llama-3.3-70b-versatile")
    # نحترم المزوّد المختار من الواجهة، وإلا نستنتجه من اسم النموذج (يدعم Groq المجاني)
    provider    = body.get("provider") or _provider_for(gen_model)

    if not domain:
        raise ValidationError("domain is required for dataset generation")

    # Create the dataset record
    ds = Dataset(
        id=uuid.uuid4(),
        project_id=project_id,
        name=name,
        task_type=TaskType(task_type),
        description=f"LLM-generated dataset on: {domain}",
    )
    db.add(ds)
    await db.flush()

    # Generate the QA pairs
    result = await generate_from_domain(
        domain=domain,
        count=int(body.get("count", 50)),
        difficulty=body.get("difficulty", "mixed"),
        task_type=task_type,
        generator_model=gen_model,
        provider=provider,
        instructions=body.get("instructions", ""),
    )

    if result.get("error"):
        await db.rollback()
        return ImportStatusResponse(
            dataset_id=ds.id, status="failed",
            rows_imported=0, total_rows=0, error=result["error"],
        )

    inserted = await insert_generated_rows(result["rows"], str(ds.id), db)

    return ImportStatusResponse(
        dataset_id=ds.id,
        status="completed",
        rows_imported=inserted,
        total_rows=result.get("rows_generated", inserted),
        error=None,
    )


@router.post("/generate-from-docs",
             response_model=ImportStatusResponse,
             dependencies=[Depends(require_member_or_above)])
async def generate_dataset_from_docs(
    project_id: uuid.UUID,
    files: list[UploadFile] = File(...),
    name: str = "generated-rag-dataset",
    questions_per_doc: int = 15,
    generator_model: str = "llama-3.3-70b-versatile",
    db: AsyncSession = Depends(get_db_with_rls),
    task_type: str = "RAG_GROUNDED_QA",
):
    """
    Generate a grounded RAG evaluation dataset from uploaded documents (PRD §7.1).

    Each document produces questions_per_doc QA pairs answerable from that document.
    All pairs include the supporting context — ready for RAG evaluation.
    """
    from app.services.dataset_generation import generate_from_documents, insert_generated_rows

    provider = _provider_for(generator_model)

    # Read uploaded documents
    documents = []

    for f in files:
        raw = await f.read()
        filename = f.filename or "document"

        if filename.lower().endswith(".pdf"):
            import io
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            pages = []

            for page in reader.pages:
                text = page.extract_text() or ""
                if text.strip():
                    pages.append(text)

            content = "\n\n".join(pages)

        else:
            content = raw.decode("utf-8", errors="ignore")

        documents.append({
            "filename": filename,
            "content": content,
        })
        
    if not documents:
        raise ValidationError("At least one document is required")

    # Create dataset
    ds = Dataset(
        id=uuid.uuid4(),
        project_id=project_id,
        name=name,
        task_type=TaskType(task_type),
        description=f"RAG dataset generated from {len(documents)} document(s)",
    )
    db.add(ds)
    await db.flush()

    # Generate grounded QA pairs
    result = await generate_from_documents(
        documents=documents,
        questions_per_doc=questions_per_doc,
        generator_model=generator_model,
        provider=provider,
    )

    if result.get("error") or not result.get("rows"):
        await db.rollback()
        return ImportStatusResponse(
            dataset_id=ds.id,
            status="failed",
            rows_imported=0,
            total_rows=0,
            error=result.get("error") or (
                "No rows generated from documents. The generator may be rate-limited, "
                "timed out, or unable to extract text from the uploaded files."
            ),
        )

    inserted = await insert_generated_rows(result["rows"], str(ds.id), db)

    return ImportStatusResponse(
        dataset_id=ds.id,
        status="completed",
        rows_imported=inserted,
        total_rows=result.get("rows_generated", inserted),
        error=None,
    )
