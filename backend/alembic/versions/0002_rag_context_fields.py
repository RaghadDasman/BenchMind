"""
Migration 0002 — RAG context fields + new task types + model RAG config
=========================================================================
GAP [D]: Add DataRow.context column (PRD Section 7.1 schema)
GAP [E]: Add ModelConfiguration RAG fields (PRD Section 7.2)
GAP [F]: Extend TaskType enum with 5 missing values
GAP [B]: Add experiment_name + tags to evaluation_runs

Revision: 0002
Revises:  0001
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision      = "0002"
down_revision = "0001"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── GAP [F]: Extend TaskType enum ─────────────────────────────────────
    op.execute("ALTER TYPE task_type ADD VALUE IF NOT EXISTS \'OPEN_QA\'")
    op.execute("ALTER TYPE task_type ADD VALUE IF NOT EXISTS \'RAG_GROUNDED_QA\'")
    op.execute("ALTER TYPE task_type ADD VALUE IF NOT EXISTS \'CLASSIFICATION\'")
    op.execute("ALTER TYPE task_type ADD VALUE IF NOT EXISTS \'INSTRUCTION_FOLLOWING\'")
    op.execute("ALTER TYPE task_type ADD VALUE IF NOT EXISTS \'MULTI_TURN\'")

    # ── GAP [D]: Add context column to data_rows ──────────────────────────
    # PRD Section 7.1 lists context as a first-class field for RAG tasks.
    op.add_column("data_rows",
        sa.Column("context", sa.Text, nullable=True,
                  comment="Retrieved or ground-truth context for RAG tasks")
    )

    # ── GAP [E]: Add RAG fields to model_configurations ───────────────────
    # PRD Section 7.2: rag_enabled, chunk_size, top_k, embedding_model
    op.add_column("model_configurations",
        sa.Column("rag_enabled", sa.Boolean, nullable=False,
                  server_default="false"))
    op.add_column("model_configurations",
        sa.Column("rag_top_k", sa.Integer, nullable=False,
                  server_default="3"))
    op.add_column("model_configurations",
        sa.Column("rag_chunk_size", sa.Integer, nullable=False,
                  server_default="512"))
    op.add_column("model_configurations",
        sa.Column("embedding_model", sa.String(255), nullable=True,
                  server_default="BAAI/bge-small-en-v1.5"))

    # ── GAP [B]: Add experiment tracking fields to evaluation_runs ────────
    op.add_column("evaluation_runs",
        sa.Column("experiment_name", sa.String(255), nullable=True))
    op.add_column("evaluation_runs",
        sa.Column("tags", postgresql.JSONB, nullable=False,
                  server_default="[]"))

    # Index for experiment grouping
    op.create_index(
        "ix_eval_runs_experiment_name",
        "evaluation_runs", ["experiment_name"]
    )


def downgrade() -> None:
    op.drop_index("ix_eval_runs_experiment_name", "evaluation_runs")
    for col in ["experiment_name", "tags"]:
        op.drop_column("evaluation_runs", col)
    for col in ["rag_enabled", "rag_top_k", "rag_chunk_size", "embedding_model"]:
        op.drop_column("model_configurations", col)
    op.drop_column("data_rows", "context")
    # Note: PostgreSQL does not support removing enum values in a transaction.
    # The 5 new TaskType values remain after downgrade (safe to ignore).
