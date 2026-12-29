"""Add knowledge_documents table for SOPs and announcements chatbot."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0007_knowledge_documents"
down_revision = "0006_screenshot_verification"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(40), nullable=False, server_default="SOP"),
        sa.Column("source_type", sa.String(30), nullable=False, server_default="markdown"),
        sa.Column("source_name", sa.String(200), nullable=False, server_default="Manual Entry"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("tags", sa.String(250), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("published_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("uploaded_by", sa.Integer(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("updated_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_knowledge_documents_title", "knowledge_documents", ["title"])
    op.create_index("ix_knowledge_documents_category", "knowledge_documents", ["category"])
    op.create_index("ix_knowledge_documents_is_active", "knowledge_documents", ["is_active"])
    op.create_index("ix_knowledge_documents_published_at", "knowledge_documents", ["published_at"])


def downgrade() -> None:
    op.drop_table("knowledge_documents")
