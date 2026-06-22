"""
Migration 0012 - Add baseline_run_id to evaluation_runs (regression gate).

A run may declare a BASELINE run it is benchmarked against (PRD §7.6 optimization
loop / §13 experimental design). The regression endpoint + CLI compare the new
run's aggregate metric vector to the baseline and fail when any metric regressed
beyond tolerance. Self-referential FK; ON DELETE SET NULL so deleting a baseline
doesn't cascade-delete its candidates.

Revision: 0012
Revises:  0011
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "evaluation_runs",
        sa.Column("baseline_run_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_eval_runs_baseline_run_id",
        "evaluation_runs", "evaluation_runs",
        ["baseline_run_id"], ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_eval_runs_baseline_run_id", "evaluation_runs", type_="foreignkey")
    op.drop_column("evaluation_runs", "baseline_run_id")
