"""Add screenshot_events table for disclosed, retention-bound screenshot verification."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0006_screenshot_verification"
down_revision = "0005_webcam_attention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "screenshot_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_uid", sa.String(120), nullable=False, unique=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("work_sessions.id"), nullable=True),
        sa.Column("trigger_type", sa.String(40), nullable=False, server_default="configurable_interval"),
        sa.Column("interval_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("sensitive_redaction_applied", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("retention_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("expires_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("summary_label", sa.String(200), nullable=False, server_default="Simulated disclosed workspace capture"),
        sa.Column("captured_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_screenshot_events_employee_id", "screenshot_events", ["employee_id"])


def downgrade() -> None:
    op.drop_table("screenshot_events")
