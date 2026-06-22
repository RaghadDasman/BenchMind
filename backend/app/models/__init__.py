"""
BenchMind — complete ORM model layer.

Entity hierarchy (top-down):
  Workspace → User
           → Project → Dataset → DataRow
                     → PromptTemplate (self-referential versioning)
                     → EvaluationRun → EvaluationResult → MetricScore
           → ModelConfiguration ← ModelPricingConfig
           → EvaluationTemplate
           → WebhookSubscription
  AuditLog (workspace-scoped, append-only)
"""

import enum
import uuid
from datetime import datetime, date

from sqlalchemy import (
    BigInteger, Boolean, Date, DateTime, Enum, Float, ForeignKey,
    Integer, Numeric, String, Text, UniqueConstraint, Index, func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


# ─────────────────────────────────────────────────────────────────────────────
# Enums
# ─────────────────────────────────────────────────────────────────────────────

class PlanTier(str, enum.Enum):
    free = "free"
    pro = "pro"
    team = "team"
    enterprise = "enterprise"


class UserRole(str, enum.Enum):
    admin = "admin"
    member = "member"
    viewer = "viewer"


class PromptStatus(str, enum.Enum):
    draft = "draft"
    production = "production"
    archived = "archived"


class TaskType(str, enum.Enum):
    # ── Original 5 (migration 0001) ──────────────────────────────────────
    qa_truthfulness   = "QA_TRUTHFULNESS"    # TruthfulQA
    qa_multihop       = "QA_MULTIHOP"        # HotpotQA (multi-hop RAG)
    summarization     = "SUMMARIZATION"      # XSum
    alignment         = "ALIGNMENT"          # HHH Alignment
    preference_rlhf   = "PREFERENCE_RLHF"   # Anthropic HH-RLHF
    # ── PRD Section 7.1 + Section 8 (migration 0002) ─────────────────────
    open_qa               = "OPEN_QA"              # open-ended question answering
    rag_grounded_qa       = "RAG_GROUNDED_QA"      # RAG with explicit grounding
    classification        = "CLASSIFICATION"        # label prediction tasks
    instruction_following = "INSTRUCTION_FOLLOWING" # instruction-following evals
    multi_turn            = "MULTI_TURN"            # conversational / multi-turn
    tool_usage            = "TOOL_USAGE"            # tool/agent function-calling evals (migration 0009)


class RunStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class LLMProvider(str, enum.Enum):
    openai = "openai"
    anthropic = "anthropic"
    huggingface = "huggingface"
    ollama = "ollama"
    custom = "custom"
    mock = "mock"
    groq = "groq"


# ─────────────────────────────────────────────────────────────────────────────
# Workspace + Users
# ─────────────────────────────────────────────────────────────────────────────

class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    plan_tier: Mapped[PlanTier] = mapped_column(Enum(PlanTier, name="plan_tier"), default=PlanTier.free, nullable=False)
    rls_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    users: Mapped[list["User"]] = relationship("User", back_populates="workspace", cascade="all, delete-orphan")
    projects: Mapped[list["Project"]] = relationship("Project", back_populates="workspace", cascade="all, delete-orphan")
    model_configs: Mapped[list["ModelConfiguration"]] = relationship("ModelConfiguration", back_populates="workspace", cascade="all, delete-orphan")
    eval_templates: Mapped[list["EvaluationTemplate"]] = relationship("EvaluationTemplate", back_populates="workspace", cascade="all, delete-orphan")
    webhook_subs: Mapped[list["WebhookSubscription"]] = relationship("WebhookSubscription", back_populates="workspace", cascade="all, delete-orphan")
    document_collections: Mapped[list["DocumentCollection"]] = relationship("DocumentCollection", back_populates="workspace", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole, name="user_role"), default=UserRole.member, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="users")

    __table_args__ = (
        UniqueConstraint("workspace_id", "email", name="uq_users_workspace_email"),
        UniqueConstraint("email", name="uq_users_email"),
        Index("ix_users_email", "email"),
        Index("ix_users_workspace_id", "workspace_id"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Refresh token store
# ─────────────────────────────────────────────────────────────────────────────

class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_refresh_tokens_token_hash", "token_hash"),)


# ─────────────────────────────────────────────────────────────────────────────
# Project
# ─────────────────────────────────────────────────────────────────────────────

class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="projects")
    datasets: Mapped[list["Dataset"]] = relationship("Dataset", back_populates="project", cascade="all, delete-orphan")
    prompt_templates: Mapped[list["PromptTemplate"]] = relationship("PromptTemplate", back_populates="project", cascade="all, delete-orphan")
    eval_runs: Mapped[list["EvaluationRun"]] = relationship("EvaluationRun", back_populates="project", cascade="all, delete-orphan")

    __table_args__ = (Index("ix_projects_workspace_id", "workspace_id"),)


# ─────────────────────────────────────────────────────────────────────────────
# Dataset + DataRow
# ─────────────────────────────────────────────────────────────────────────────

class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    task_type: Mapped[TaskType] = mapped_column(
        Enum(TaskType, name="task_type", values_callable=lambda x: [m.value for m in x]),
        nullable=False,
    )
    hf_identifier: Mapped[str | None] = mapped_column(String(255))  # e.g. "truthfulqa/truthful_qa"
    hf_subset: Mapped[str | None] = mapped_column(String(100))      # e.g. "generation"
    hf_split: Mapped[str | None] = mapped_column(String(50))        # e.g. "validation"
    source_url: Mapped[str | None] = mapped_column(Text)
    license: Mapped[str | None] = mapped_column(String(100))
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_imported: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    import_error: Mapped[str | None] = mapped_column(Text)
    # ── PRD §9 Advanced: dataset versioning (migration 0009) ─────────────
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    project: Mapped["Project"] = relationship("Project", back_populates="datasets")
    parent: Mapped["Dataset | None"] = relationship("Dataset", remote_side="Dataset.id")
    rows: Mapped[list["DataRow"]] = relationship("DataRow", back_populates="dataset", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_datasets_project_id", "project_id"),
        Index("ix_datasets_name_version", "project_id", "name", "version"),
    )


class DataRow(Base):
    __tablename__ = "data_rows"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False)
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)   # original position in dataset
    input: Mapped[str] = mapped_column(Text, nullable=False)
    expected_output: Mapped[str | None] = mapped_column(Text)
    context: Mapped[str | None] = mapped_column(Text)                 # RAG: ground-truth context (migration 0002)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    # ── PRD Section 8.5: Multi-turn conversation evaluation (migration 0003) ──
    # Format: [{"role":"user","content":"..."},{"role":"assistant","content":"..."},...]
    conversation_turns: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="rows")
    eval_results: Mapped[list["EvaluationResult"]] = relationship("EvaluationResult", back_populates="data_row")

    __table_args__ = (
        UniqueConstraint("dataset_id", "row_index", name="uq_data_rows_dataset_row_index"),
        Index("ix_data_rows_dataset_id", "dataset_id"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Prompt template versioning
# ─────────────────────────────────────────────────────────────────────────────

class PromptTemplate(Base):
    __tablename__ = "prompt_templates"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("prompt_templates.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Extracted variable names from {{variable}} patterns
    variables: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[PromptStatus] = mapped_column(Enum(PromptStatus, name="prompt_status"), default=PromptStatus.draft, nullable=False)
    commit_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship("Project", back_populates="prompt_templates")
    parent: Mapped["PromptTemplate | None"] = relationship("PromptTemplate", remote_side="PromptTemplate.id")
    eval_runs: Mapped[list["EvaluationRun"]] = relationship("EvaluationRun", back_populates="prompt_template")

    __table_args__ = (
        Index("ix_prompt_templates_project_id", "project_id"),
        Index("ix_prompt_templates_name_version", "project_id", "name", "version"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Model configuration + pricing
# ─────────────────────────────────────────────────────────────────────────────

class ModelConfiguration(Base):
    __tablename__ = "model_configurations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[LLMProvider] = mapped_column(Enum(LLMProvider, name="llm_provider"), nullable=False)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    api_key_ref: Mapped[str | None] = mapped_column(String(255))
    base_url: Mapped[str | None] = mapped_column(Text)
    extra_params: Mapped[dict] = mapped_column(JSONB, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # ── PRD §7.3: Reproducibility — deterministic seed (migration 0009) ──
    # Passed to providers that support it (OpenAI / Groq). Anthropic ignores
    # it (no seed param) — determinism there relies on temperature=0.
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # ── PRD §7.2: RAG configuration fields (migration 0002) ──────────────
    rag_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rag_top_k: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    rag_chunk_size: Mapped[int] = mapped_column(Integer, default=512, nullable=False)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=64, nullable=False)
    embedding_model: Mapped[str | None] = mapped_column(String(255), default="BAAI/bge-small-en-v1.5")
    # ── PRD §9 Advanced: model-config versioning (migration 0009) ────────
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("model_configurations.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="model_configs")
    parent: Mapped["ModelConfiguration | None"] = relationship("ModelConfiguration", remote_side="ModelConfiguration.id")
    eval_runs: Mapped[list["EvaluationRun"]] = relationship("EvaluationRun", back_populates="model_config")

    __table_args__ = (
        Index("ix_model_configurations_workspace_id", "workspace_id"),
        Index("ix_model_configurations_name_version", "workspace_id", "name", "version"),
    )


class ModelPricingConfig(Base):
    """
    Provider/model → cost per 1k tokens. Updated without code deploys.
    """
    __tablename__ = "model_pricing_configs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    input_cost_per_1k: Mapped[float] = mapped_column(Numeric(12, 8), nullable=False)
    output_cost_per_1k: Mapped[float] = mapped_column(Numeric(12, 8), nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_model_pricing_provider_model", "provider", "model_name"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Evaluation template (reusable metric bundles)
# ─────────────────────────────────────────────────────────────────────────────

class EvaluationTemplate(Base):
    __tablename__ = "evaluation_templates"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # e.g. [{"metric": "rouge_l"}, {"metric": "faithfulness", "judge_model": "claude-sonnet-4-6"}]
    metric_configs: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="eval_templates")
    eval_runs: Mapped[list["EvaluationRun"]] = relationship("EvaluationRun", back_populates="eval_template")


# ─────────────────────────────────────────────────────────────────────────────
# Evaluation run → results → metric scores
# ─────────────────────────────────────────────────────────────────────────────

class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    prompt_template_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("prompt_templates.id", ondelete="RESTRICT"), nullable=False)
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False)
    model_config_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("model_configurations.id", ondelete="RESTRICT"), nullable=False)
    eval_template_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("evaluation_templates.id", ondelete="RESTRICT"), nullable=False)

    status: Mapped[RunStatus] = mapped_column(Enum(RunStatus, name="run_status"), default=RunStatus.pending, nullable=False)
    celery_task_id: Mapped[str | None] = mapped_column(String(255))
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_rows: Mapped[int | None] = mapped_column(Integer, nullable=True)  # cap run to first N rows; None = all
    processed_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    run_config: Mapped[dict] = mapped_column(JSONB, default=dict)    # snapshot of config at run time
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # ── PRD Section 9 Advanced: Experiment tracking (W&B-style grouping) ──
    experiment_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tags: Mapped[list] = mapped_column(JSONB, default=list)
    # ── PRD §7.6/§13: regression gate — the run this one is benchmarked against.
    # When set, the regression endpoint/CLI compares this run's metric vector to
    # the baseline and fails CI if any metric regressed beyond tolerance.
    baseline_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True
    )

    project: Mapped["Project"] = relationship("Project", back_populates="eval_runs")
    prompt_template: Mapped["PromptTemplate"] = relationship("PromptTemplate", back_populates="eval_runs")
    dataset: Mapped["Dataset"] = relationship("Dataset")
    model_config: Mapped["ModelConfiguration"] = relationship("ModelConfiguration", back_populates="eval_runs")
    eval_template: Mapped["EvaluationTemplate"] = relationship("EvaluationTemplate", back_populates="eval_runs")
    results: Mapped[list["EvaluationResult"]] = relationship("EvaluationResult", back_populates="run", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_eval_runs_project_id", "project_id"),
        Index("ix_eval_runs_status", "status"),
        Index("ix_eval_runs_created_at", "created_at"),
        Index("ix_eval_runs_experiment_name", "experiment_name"),
    )


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False)
    data_row_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("data_rows.id", ondelete="CASCADE"), nullable=False)
    output: Mapped[str | None] = mapped_column(Text)
    raw_response: Mapped[dict] = mapped_column(JSONB, default=dict)  # full provider response object
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 8))
    is_error: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    run: Mapped["EvaluationRun"] = relationship("EvaluationRun", back_populates="results")
    data_row: Mapped["DataRow"] = relationship("DataRow", back_populates="eval_results")
    metric_scores: Mapped[list["MetricScore"]] = relationship("MetricScore", back_populates="result", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_eval_results_run_id", "run_id"),
        Index("ix_eval_results_data_row_id", "data_row_id"),
    )


class MetricScore(Base):
    __tablename__ = "metric_scores"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    result_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("evaluation_results.id", ondelete="CASCADE"), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(100), nullable=False)
    score: Mapped[float | None] = mapped_column(Numeric(10, 6))
    reasoning: Mapped[str | None] = mapped_column(Text)         # LLM judge explanation
    raw_output: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    result: Mapped["EvaluationResult"] = relationship("EvaluationResult", back_populates="metric_scores")

    __table_args__ = (Index("ix_metric_scores_result_id", "result_id"),)


# ─────────────────────────────────────────────────────────────────────────────
# Webhook subscriptions
# ─────────────────────────────────────────────────────────────────────────────

class WebhookSubscription(Base):
    __tablename__ = "webhook_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    # e.g. ["run.completed", "run.failed", "import.completed"]
    events: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    secret_hash: Mapped[str] = mapped_column(String(255), nullable=False)  # HMAC secret, stored hashed
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="webhook_subs")


# ─────────────────────────────────────────────────────────────────────────────
# Audit log (append-only, workspace-scoped)
# ─────────────────────────────────────────────────────────────────────────────

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(100), nullable=False)   # CREATE, UPDATE, DELETE, etc.
    diff: Mapped[dict] = mapped_column(JSONB, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_audit_logs_workspace_id", "workspace_id"),
        Index("ix_audit_logs_created_at", "created_at"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Document collections — RAG Multi-Document Support (teammate feedback)
# Supports: Multiple Configurations, Chunk Size/Overlap/TopK/Embedding Comparison
# ─────────────────────────────────────────────────────────────────────────────

class DocumentCollection(Base):
    """
    A named collection of documents used as the retrieval corpus for RAG evaluation.
    Allows comparing multiple RAG configurations against the same document set.
    """
    __tablename__ = "document_collections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="document_collections")
    documents: Mapped[list["Document"]] = relationship("Document", back_populates="collection",
                                                        cascade="all, delete-orphan")

    __table_args__ = (Index("ix_doc_collections_workspace", "workspace_id"),)


class Document(Base):
    """
    A single document inside a DocumentCollection.
    Stores raw text content (extracted from PDF/DOCX/TXT) for VectorStoreIndex building.
    """
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    collection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
        ForeignKey("document_collections.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)   # extracted plain text
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    collection: Mapped["DocumentCollection"] = relationship("DocumentCollection", back_populates="documents")

    __table_args__ = (Index("ix_documents_collection_id", "collection_id"),)


class RAGConfiguration(Base):
    """
    A named RAG hyperparameter set for systematic comparison.
    Teammate feature: compare chunk_size / chunk_overlap / top_k / embedding_model.
    Used alongside ModelConfiguration (which specifies the LLM).
    """
    __tablename__ = "rag_configurations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    collection_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True),
        ForeignKey("document_collections.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)         # e.g. "chunk-512-k5-ada"
    chunk_size: Mapped[int] = mapped_column(Integer, default=512)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=64)
    top_k: Mapped[int] = mapped_column(Integer, default=3)
    embedding_model: Mapped[str] = mapped_column(String(255), default="BAAI/bge-small-en-v1.5")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workspace: Mapped["Workspace"] = relationship("Workspace")
    collection: Mapped["DocumentCollection | None"] = relationship("DocumentCollection")

    __table_args__ = (Index("ix_rag_configs_workspace", "workspace_id"),)
