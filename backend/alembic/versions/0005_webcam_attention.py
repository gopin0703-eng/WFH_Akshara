"""Add webcam_attention_events table for optional supporting presence signals."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0005_webcam_attention"
down_revision = "0004_activity_telemetry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "webcam_attention_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_uid", sa.String(120), nullable=False, unique=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("work_sessions.id"), nullable=True),
        sa.Column("face_present", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("face_visible", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("screen_facing_gaze", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("workstation_absent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("supporting_indicator_only", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("recorded_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_webcam_attention_employee_id", "webcam_attention_events", ["employee_id"])


def downgrade() -> None:
    op.drop_table("webcam_attention_events")
