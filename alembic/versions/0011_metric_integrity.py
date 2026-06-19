"""Metric-integrity guards (AI-engineering, not security): prevent duplicate /
out-of-range scores from silently corrupting reported aggregates.

An evaluation platform must guarantee ONE score per (row, metric) and that every
score is in the valid [0,1] domain. The schema did not enforce either, so a
re-evaluated row or a buggy evaluator could double-count or push a mean out of
range. These DB-level constraints make that impossible.

Verified before creation: 0 duplicate results, 0 duplicate scores, 0 out-of-range
scores in the live DB.

Revision ID: 0011
Revises: 0010
"""
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # one result per (run, data row)
    op.create_unique_constraint(
        "uq_eval_results_run_row", "evaluation_results", ["run_id", "data_row_id"])
    # one score per (result, metric)
    op.create_unique_constraint(
        "uq_metric_scores_result_metric", "metric_scores", ["result_id", "metric_name"])
    # score domain: NULL (not-evaluable) or within [0,1]
    op.create_check_constraint(
        "ck_metric_scores_score_range", "metric_scores",
        "score IS NULL OR (score >= 0 AND score <= 1)")


def downgrade() -> None:
    op.drop_constraint("ck_metric_scores_score_range", "metric_scores", type_="check")
    op.drop_constraint("uq_metric_scores_result_metric", "metric_scores", type_="unique")
    op.drop_constraint("uq_eval_results_run_row", "evaluation_results", type_="unique")
