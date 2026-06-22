"""
Migration 0005 - Mock provider and global user email uniqueness.

Revision: 0005
Revises:  0004
"""

from alembic import op


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE llm_provider ADD VALUE IF NOT EXISTS 'mock'")
    op.create_unique_constraint("uq_users_email", "users", ["email"])


def downgrade() -> None:
    op.drop_constraint("uq_users_email", "users", type_="unique")
    # PostgreSQL does not support removing a single enum value safely.
