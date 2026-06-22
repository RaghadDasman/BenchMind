"""
Migration 0006 - Add missing chunk_overlap column to model_configurations.

Revision: 0006
Revises:  0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_configurations",
        sa.Column("chunk_overlap", sa.Integer(), nullable=False, server_default="64"),
    )


def downgrade() -> None:
    op.drop_column("model_configurations", "chunk_overlap")
