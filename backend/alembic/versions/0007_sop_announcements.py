"""Add sop_announcements table for SOP & Announcements Assistant."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0007_sop_announcements"
down_revision = "0007_knowledge_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sop_announcements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("tags", sa.String(300), nullable=False, server_default=""),
        sa.Column("link_path", sa.String(200), nullable=False, server_default=""),
        sa.Column("published_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
    )
    op.create_index("ix_sop_announcements_category", "sop_announcements", ["category"])
    op.create_index("ix_sop_announcements_published_at", "sop_announcements", ["published_at"])


def downgrade() -> None:
    op.drop_table("sop_announcements")
