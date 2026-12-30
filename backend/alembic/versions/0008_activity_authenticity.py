"""Add activity_authenticity_events, presence_checks, and authenticity_disputes tables."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0008_activity_authenticity"
down_revision = "0007_sop_announcements"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "activity_authenticity_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_uid", sa.String(length=120), nullable=False, unique=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("work_sessions.id"), nullable=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("desktop_devices.id"), nullable=True),
        sa.Column("window_start", sa.String(length=64), nullable=False),
        sa.Column("window_end", sa.String(length=64), nullable=False),
        sa.Column("source_mode", sa.String(length=30), nullable=False, server_default="browser_limited"),
        sa.Column("telemetry_complete", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("capability_status", sa.String(length=30), nullable=False, server_default="LIMITED_BROWSER"),
        sa.Column("classification", sa.String(length=30), nullable=False, server_default="ACTIVE"),
        sa.Column("anomaly_category", sa.String(length=60), nullable=False, server_default="NONE"),
        sa.Column("anomaly_flags_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("variety_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("mouse_move_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mouse_click_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scroll_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("keyboard_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("window_switch_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stuck_touch_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stationary_pointer_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("held_key_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("repetitive_pattern_flag", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("corroborated_portal", sa.String(length=60), nullable=True),
        sa.Column("explanation_status", sa.String(length=30), nullable=False, server_default="NONE"),
        sa.Column("is_offline_synced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.String(length=64), nullable=False, server_default=""),
    )
    op.create_index("ix_auth_events_emp_win", "activity_authenticity_events", ["employee_id", "window_start"])
    op.create_index("ix_auth_events_class", "activity_authenticity_events", ["classification"])

    op.create_table(
        "presence_checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("check_uid", sa.String(length=120), nullable=False, unique=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("work_sessions.id"), nullable=True),
        sa.Column("trigger_reason", sa.String(length=120), nullable=False, server_default="sustained_anomaly"),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="PENDING"),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="75"),
        sa.Column("prompted_at", sa.String(length=64), nullable=False),
        sa.Column("responded_at", sa.String(length=64), nullable=True),
        sa.Column("cooldown_until", sa.String(length=64), nullable=True),
        sa.Column("deferral_reason", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("button_x_pct", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("button_y_pct", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("created_at", sa.String(length=64), nullable=False, server_default=""),
    )
    op.create_index("ix_presence_emp_status", "presence_checks", ["employee_id", "status"])

    op.create_table(
        "authenticity_disputes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "authenticity_event_id",
            sa.Integer(),
            sa.ForeignKey("activity_authenticity_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason_category", sa.String(length=60), nullable=False, server_default="Reading"),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="PENDING"),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("review_remarks", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("reviewed_at", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_auth_disputes_emp_status", "authenticity_disputes", ["employee_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_auth_disputes_emp_status", table_name="authenticity_disputes")
    op.drop_table("authenticity_disputes")
    op.drop_index("ix_presence_emp_status", table_name="presence_checks")
    op.drop_table("presence_checks")
    op.drop_index("ix_auth_events_class", table_name="activity_authenticity_events")
    op.drop_index("ix_auth_events_emp_win", table_name="activity_authenticity_events")
    op.drop_table("activity_authenticity_events")
