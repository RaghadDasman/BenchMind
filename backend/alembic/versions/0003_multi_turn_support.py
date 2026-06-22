"""
Migration 0003 — Multi-turn conversation support
=================================================
PRD Section 8.5: Multi-turn conversation evaluation

Adds conversation_turns JSONB column to data_rows.
Format: [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}, ...]

Revision: 0003
Revises:  0002
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision      = "0003"
down_revision = "0002"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.add_column(
        "data_rows",
        sa.Column(
            "conversation_turns",
            postgresql.JSONB,
            nullable=True,
            comment="Multi-turn conversation history: [{role, content}, ...]. "
                    "When set, the pipeline uses this instead of input/expected_output."
        )
    )


def downgrade() -> None:
    op.drop_column("data_rows", "conversation_turns")
