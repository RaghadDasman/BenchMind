"""
Migration 0008 - Add max_rows column to evaluation_runs.

Lets a run be capped to the first N rows of its dataset (None = all rows).
The evaluation task reads run.max_rows; the column was missing, causing
AttributeError at run time.

Revision: 0008
Revises:  0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "evaluation_runs",
        sa.Column("max_rows", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("evaluation_runs", "max_rows")
