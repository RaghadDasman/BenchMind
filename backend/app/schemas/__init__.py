"""
All request/response Pydantic schemas for the BenchMind API.
"""

import uuid
from datetime import datetime
from typing import Any

from pydantic import AliasChoices, BaseModel, EmailStr, Field, field_validator

from app.models import (
    LLMProvider, PlanTier, PromptStatus, RunStatus, TaskType, UserRole,
)


# ─────────────────────────────────────────────────────────────────────────────
# Base
# ─────────────────────────────────────────────────────────────────────────────

class TimestampMixin(BaseModel):
    created_at: datetime
    updated_at: datetime | None = None


# ─────────────────────────────────────────────────────────────────────────────
# Auth
# ─────────────────────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    workspace_name: str = Field(min_length=1, max_length=255)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class RefreshRequest(BaseModel):
    refresh_token: str


# ─────────────────────────────────────────────────────────────────────────────
# Workspace
# ─────────────────────────────────────────────────────────────────────────────

class WorkspaceResponse(TimestampMixin):
    id: uuid.UUID
    name: str
    slug: str
    plan_tier: PlanTier

    model_config = {"from_attributes": True}


# ─────────────────────────────────────────────────────────────────────────────
# Project
# ─────────────────────────────────────────────────────────────────────────────

class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = None


class ProjectResponse(TimestampMixin):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None

    model_config = {"from_attributes": True}


# ─────────────────────────────────────────────────────────────────────────────
# Dataset
# ─────────────────────────────────────────────────────────────────────────────

class DatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    task_type: TaskType
    hf_identifier: str | None = None
    hf_subset: str | None = None
    hf_split: str | None = None
    source_url: str | None = None
    license: str | None = None


class DatasetResponse(TimestampMixin):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str | None
    task_type: TaskType
    hf_identifier: str | None
    hf_subset: str | None
    hf_split: str | None
    row_count: int
    is_imported: bool
    import_error: str | None
    parent_id: uuid.UUID | None = None
    version: int = 1

    model_config = {"from_attributes": True}


class DataRowResponse(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    row_index: int
    input: str
    expected_output: str | None
    metadata_: dict = Field(
        default_factory=dict,
        validation_alias=AliasChoices("metadata_", "metadata"),
        serialization_alias="metadata",
    )

    model_config = {"from_attributes": True, "populate_by_name": True}


class ImportHuggingFaceRequest(BaseModel):
    hf_identifier: str = Field(examples=["truthfulqa/truthful_qa"])
    subset: str | None = None
    split: str = "validation"
    max_rows: int | None = Field(None, ge=1, le=200_000)


class ImportStatusResponse(BaseModel):
    dataset_id: uuid.UUID
    status: str
    rows_imported: int
    total_rows: int | None
    error: str | None


# ─────────────────────────────────────────────────────────────────────────────
# Prompt template
# ─────────────────────────────────────────────────────────────────────────────

class PromptCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    commit_message: str | None = None


class PromptUpdate(BaseModel):
    content: str = Field(min_length=1)
    commit_message: str | None = None


class PromptStatusUpdate(BaseModel):
    status: PromptStatus


class PromptResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    content: str
    variables: list[str]
    version: int
    status: PromptStatus
    commit_message: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class PromptCompileRequest(BaseModel):
    variables: dict[str, str]


class PromptCompileResponse(BaseModel):
    compiled: str
    missing_variables: list[str]


# ─────────────────────────────────────────────────────────────────────────────
# Model configuration
# ─────────────────────────────────────────────────────────────────────────────

class ModelConfigCreate(BaseModel):
    model_config = {"protected_namespaces": ()}

    name: str = Field(min_length=1, max_length=255)
    provider: LLMProvider
    model_name: str = Field(min_length=1, max_length=255)
    api_key_ref: str | None = None
    base_url: str | None = None
    extra_params: dict = Field(default_factory=dict)
    seed: int | None = Field(default=None, description="Deterministic seed (OpenAI/Groq). Anthropic ignores it.")


class ModelConfigResponse(BaseModel):
    model_config = {"from_attributes": True, "protected_namespaces": ()}

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    provider: LLMProvider
    model_name: str
    base_url: str | None
    extra_params: dict
    is_active: bool
    seed: int | None = None
    parent_id: uuid.UUID | None = None
    version: int = 1
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# Evaluation template
# ─────────────────────────────────────────────────────────────────────────────

class EvalTemplateCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    metric_configs: list[dict[str, Any]]


class EvalTemplateResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None
    metric_configs: list[dict[str, Any]]
    created_at: datetime

    model_config = {"from_attributes": True}


# ─────────────────────────────────────────────────────────────────────────────
# Evaluation run
# ─────────────────────────────────────────────────────────────────────────────

class RunCreate(BaseModel):
    model_config = {"protected_namespaces": ()}

    prompt_template_id: uuid.UUID
    dataset_id: uuid.UUID
    model_config_id: uuid.UUID
    eval_template_id: uuid.UUID
    max_rows: int | None = Field(None, ge=1, le=200_000)  # cap run to first N rows; None = all


class RunResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    prompt_template_id: uuid.UUID
    dataset_id: uuid.UUID
    model_config_id: uuid.UUID
    eval_template_id: uuid.UUID
    status: RunStatus
    celery_task_id: str | None
    total_rows: int
    max_rows: int | None
    processed_rows: int
    failed_rows: int
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class RunProgressResponse(BaseModel):
    run_id: uuid.UUID
    status: RunStatus
    progress_pct: float
    processed_rows: int
    total_rows: int
    failed_rows: int
    estimated_seconds_remaining: int | None


# ─────────────────────────────────────────────────────────────────────────────
# Analytics
# ─────────────────────────────────────────────────────────────────────────────

class MetricSummary(BaseModel):
    metric_name: str
    mean: float
    median: float
    p95: float
    min: float
    max: float
    count: int


class RunAnalytics(BaseModel):
    run_id: uuid.UUID
    total_cost_usd: float
    mean_latency_ms: float
    p95_latency_ms: float
    error_rate: float
    metric_summaries: list[MetricSummary]


class ComparativeAnalytics(BaseModel):
    project_id: uuid.UUID
    runs: list[RunAnalytics]


# ─────────────────────────────────────────────────────────────────────────────
# Pagination wrapper
# ─────────────────────────────────────────────────────────────────────────────

class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int
