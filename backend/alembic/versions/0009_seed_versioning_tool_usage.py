"""0009 — reproducibility seed, dataset/model versioning, tool_usage task type

Adds (PRD §7.3 + §9 Advanced + §8.7):
  * model_configurations.seed             — deterministic seed (OpenAI/Groq)
  * model_configurations.parent_id+version — config versioning (mirror prompts)
  * datasets.parent_id+version             — dataset versioning (mirror prompts)
  * task_type enum value TOOL_USAGE        — tool/agent evaluation task

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── New task_type enum value (must be its own committed statement) ──
    op.execute("ALTER TYPE task_type ADD VALUE IF NOT EXISTS 'TOOL_USAGE'")

    # ── Reproducibility seed ──
    op.add_column("model_configurations", sa.Column("seed", sa.Integer(), nullable=True))

    # ── Model configuration versioning ──
    op.add_column("model_configurations",
                  sa.Column("parent_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("model_configurations",
                  sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.create_foreign_key(
        "fk_model_configurations_parent_id", "model_configurations",
        "model_configurations", ["parent_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(
        "ix_model_configurations_name_version", "model_configurations",
        ["workspace_id", "name", "version"],
    )

    # ── Dataset versioning ──
    op.add_column("datasets",
                  sa.Column("parent_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("datasets",
                  sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.create_foreign_key(
        "fk_datasets_parent_id", "datasets",
        "datasets", ["parent_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(
        "ix_datasets_name_version", "datasets", ["project_id", "name", "version"],
    )


def downgrade() -> None:
    op.drop_index("ix_datasets_name_version", table_name="datasets")
    op.drop_constraint("fk_datasets_parent_id", "datasets", type_="foreignkey")
    op.drop_column("datasets", "version")
    op.drop_column("datasets", "parent_id")

    op.drop_index("ix_model_configurations_name_version", table_name="model_configurations")
    op.drop_constraint("fk_model_configurations_parent_id", "model_configurations", type_="foreignkey")
    op.drop_column("model_configurations", "version")
    op.drop_column("model_configurations", "parent_id")
    op.drop_column("model_configurations", "seed")
    # NOTE: PostgreSQL cannot DROP an enum value; TOOL_USAGE is left in place.
