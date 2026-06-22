"""
Migration 0004 — RAG Multi-Document Support
=============================================
Teammate feedback: Add DocumentCollection, Document, RAGConfiguration
to support: Multiple Documents, Chunk Size/Overlap/TopK/Embedding comparison

Revision: 0004
Revises:  0003
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision      = "0004"
down_revision = "0003"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.create_table(
        "document_collections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_doc_collections_workspace", "document_collections", ["workspace_id"])

    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("collection_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("document_collections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("char_count", sa.Integer, default=0),
        sa.Column("metadata", postgresql.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_documents_collection_id", "documents", ["collection_id"])

    op.create_table(
        "rag_configurations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("collection_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("document_collections.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("chunk_size", sa.Integer, server_default="512"),
        sa.Column("chunk_overlap", sa.Integer, server_default="64"),
        sa.Column("top_k", sa.Integer, server_default="3"),
        sa.Column("embedding_model", sa.String(255), server_default="BAAI/bge-small-en-v1.5"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_rag_configs_workspace", "rag_configurations", ["workspace_id"])


def downgrade() -> None:
    op.drop_table("rag_configurations")
    op.drop_table("documents")
    op.drop_table("document_collections")
