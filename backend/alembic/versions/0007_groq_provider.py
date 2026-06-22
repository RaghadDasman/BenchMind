"""
Migration 0007 - Add Groq as a supported LLM provider.

Groq offers a free tier (14,400 requests/day) with OpenAI-compatible API.
Used as the default LLM judge to avoid paid API costs.

Revision: 0007
Revises:  0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE llm_provider ADD VALUE IF NOT EXISTS 'groq'")


def downgrade() -> None:
    # PostgreSQL does not support removing a single enum value safely.
    pass
