"""initial schema

Revision ID: 0001
Revises:
Create Date: 2025-05-31
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from datetime import date

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── workspaces ────────────────────────────────────────────────────────
    op.create_table(
        "workspaces",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(100), unique=True, nullable=False),
        sa.Column("plan_tier", sa.Enum("free", "pro", "team", "enterprise", name="plan_tier", create_type=True), nullable=False, server_default="free"),
        sa.Column("rls_enabled", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # ── users ─────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("role", sa.Enum("admin", "member", "viewer", name="user_role", create_type=True), nullable=False, server_default="member"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_unique_constraint("uq_users_workspace_email", "users", ["workspace_id", "email"])
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_workspace_id", "users", ["workspace_id"])

    # ── refresh_tokens ────────────────────────────────────────────────────
    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(255), unique=True, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"])

    # ── projects ──────────────────────────────────────────────────────────
    op.create_table(
        "projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_projects_workspace_id", "projects", ["workspace_id"])

    # ── datasets ──────────────────────────────────────────────────────────
    op.create_table(
        "datasets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("task_type", sa.Enum("QA_TRUTHFULNESS", "QA_MULTIHOP", "SUMMARIZATION", "ALIGNMENT", "PREFERENCE_RLHF", name="task_type", create_type=True), nullable=False),
        sa.Column("hf_identifier", sa.String(255)),
        sa.Column("hf_subset", sa.String(100)),
        sa.Column("hf_split", sa.String(50)),
        sa.Column("source_url", sa.Text),
        sa.Column("license", sa.String(100)),
        sa.Column("row_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("is_imported", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("import_error", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_datasets_project_id", "datasets", ["project_id"])

    # ── data_rows ─────────────────────────────────────────────────────────
    op.create_table(
        "data_rows",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("row_index", sa.Integer, nullable=False),
        sa.Column("input", sa.Text, nullable=False),
        sa.Column("expected_output", sa.Text),
        sa.Column("metadata", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_unique_constraint("uq_data_rows_dataset_row_index", "data_rows", ["dataset_id", "row_index"])
    op.create_index("ix_data_rows_dataset_id", "data_rows", ["dataset_id"])

    # ── prompt_templates ──────────────────────────────────────────────────
    op.create_table(
        "prompt_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("prompt_templates.id", ondelete="SET NULL")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("variables", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("status", sa.Enum("draft", "production", "archived", name="prompt_status", create_type=True), nullable=False, server_default="draft"),
        sa.Column("commit_message", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_prompt_templates_project_id", "prompt_templates", ["project_id"])
    op.create_index("ix_prompt_templates_name_version", "prompt_templates", ["project_id", "name", "version"])

    # ── model_configurations ──────────────────────────────────────────────
    op.create_table(
        "model_configurations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("provider", sa.Enum("openai", "anthropic", "huggingface", "ollama", "custom", name="llm_provider", create_type=True), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("api_key_ref", sa.String(255)),
        sa.Column("base_url", sa.Text),
        sa.Column("extra_params", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_model_configurations_workspace_id", "model_configurations", ["workspace_id"])

    # ── model_pricing_configs ─────────────────────────────────────────────
    op.create_table(
        "model_pricing_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("provider", sa.String(100), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("input_cost_per_1k", sa.Numeric(12, 8), nullable=False),
        sa.Column("output_cost_per_1k", sa.Numeric(12, 8), nullable=False),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("valid_to", sa.Date),
        sa.Column("notes", sa.Text),
    )
    op.create_index("ix_model_pricing_provider_model", "model_pricing_configs", ["provider", "model_name"])

    # ── evaluation_templates ──────────────────────────────────────────────
    op.create_table(
        "evaluation_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("metric_configs", postgresql.JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # ── evaluation_runs ───────────────────────────────────────────────────
    op.create_table(
        "evaluation_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("prompt_template_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("prompt_templates.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("model_config_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("model_configurations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("eval_template_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("evaluation_templates.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.Enum("pending", "processing", "completed", "failed", "cancelled", name="run_status", create_type=True), nullable=False, server_default="pending"),
        sa.Column("celery_task_id", sa.String(255)),
        sa.Column("total_rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("processed_rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("failed_rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("run_config", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("error_message", sa.Text),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_eval_runs_project_id", "evaluation_runs", ["project_id"])
    op.create_index("ix_eval_runs_status", "evaluation_runs", ["status"])
    op.create_index("ix_eval_runs_created_at", "evaluation_runs", ["created_at"])

    # ── evaluation_results ────────────────────────────────────────────────
    op.create_table(
        "evaluation_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("data_row_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("data_rows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("output", sa.Text),
        sa.Column("raw_response", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("latency_ms", sa.Integer),
        sa.Column("input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer),
        sa.Column("cost_usd", sa.Numeric(12, 8)),
        sa.Column("is_error", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("error_message", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_eval_results_run_id", "evaluation_results", ["run_id"])
    op.create_index("ix_eval_results_data_row_id", "evaluation_results", ["data_row_id"])

    # ── metric_scores ─────────────────────────────────────────────────────
    op.create_table(
        "metric_scores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("result_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("evaluation_results.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metric_name", sa.String(100), nullable=False),
        sa.Column("score", sa.Numeric(10, 6)),
        sa.Column("reasoning", sa.Text),
        sa.Column("raw_output", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_metric_scores_result_id", "metric_scores", ["result_id"])

    # ── webhook_subscriptions ─────────────────────────────────────────────
    op.create_table(
        "webhook_subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("events", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("secret_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # ── audit_logs ────────────────────────────────────────────────────────
    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True)),
        sa.Column("entity_type", sa.String(100), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True)),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("diff", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("ip_address", sa.String(50)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_audit_logs_workspace_id", "audit_logs", ["workspace_id"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    # ── RLS policies (workspace isolation) ────────────────────────────────
    rls_tables = ["projects", "datasets", "data_rows", "prompt_templates",
                  "model_configurations", "evaluation_templates", "evaluation_runs",
                  "evaluation_results", "metric_scores", "webhook_subscriptions"]

    for table in rls_tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY workspace_isolation ON {table} "
            f"USING (workspace_id = current_setting('app.workspace_id', true)::uuid)"
        ) if table in ["projects", "model_configurations", "evaluation_templates", "webhook_subscriptions"] else None

    # Tables joined via project_id or run_id don't have direct workspace_id columns
    # — their isolation is enforced via FK cascade from the parent table + application layer

    # ── Pricing seed data ─────────────────────────────────────────────────
    op.execute("""
        INSERT INTO model_pricing_configs (id, provider, model_name, input_cost_per_1k, output_cost_per_1k, valid_from, notes)
        VALUES
          (gen_random_uuid(), 'openai',     'gpt-4o',                      0.005,    0.015,   '2024-05-13', 'GPT-4o GA pricing'),
          (gen_random_uuid(), 'openai',     'gpt-4o-mini',                 0.00015,  0.0006,  '2024-07-18', 'GPT-4o mini GA pricing'),
          (gen_random_uuid(), 'openai',     'gpt-3.5-turbo',               0.0005,   0.0015,  '2024-01-01', 'GPT-3.5 Turbo pricing'),
          (gen_random_uuid(), 'anthropic',  'claude-opus-4-6',             0.015,    0.075,   '2025-01-01', 'Claude Opus 4.6'),
          (gen_random_uuid(), 'anthropic',  'claude-sonnet-4-6',           0.003,    0.015,   '2025-01-01', 'Claude Sonnet 4.6'),
          (gen_random_uuid(), 'anthropic',  'claude-haiku-4-5-20251001',   0.00025,  0.00125, '2025-01-01', 'Claude Haiku 4.5')
    """)


def downgrade() -> None:
    tables = [
        "audit_logs", "webhook_subscriptions", "metric_scores",
        "evaluation_results", "evaluation_runs", "evaluation_templates",
        "model_pricing_configs", "model_configurations", "prompt_templates",
        "data_rows", "datasets", "projects", "refresh_tokens", "users", "workspaces",
    ]
    for t in tables:
        op.drop_table(t)

    for enum in ["plan_tier", "user_role", "prompt_status", "task_type", "run_status", "llm_provider"]:
        op.execute(f"DROP TYPE IF EXISTS {enum}")
