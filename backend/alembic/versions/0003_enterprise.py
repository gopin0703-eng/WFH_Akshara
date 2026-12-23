"""Enterprise schema migration adding normalized HR, schedule, attendance, activity, task, productivity, reporting, and security tables."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_enterprise"
down_revision = "0002_demo"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("code", sa.String(30), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("head_employee_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(40), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "permissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(80), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "role_permissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("permission_id", sa.Integer(), sa.ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False),
        sa.UniqueConstraint("role_id", "permission_id"),
    )
    op.create_index("ix_role_permissions_role_id", "role_permissions", ["role_id"])

    op.create_table(
        "work_schedules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("working_days", sa.String(60), nullable=False, server_default="Mon,Tue,Wed,Thu,Fri"),
        sa.Column("start_time", sa.String(10), nullable=False, server_default="09:00"),
        sa.Column("end_time", sa.String(10), nullable=False, server_default="18:00"),
        sa.Column("break_allowance_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("expected_net_minutes", sa.Integer(), nullable=False, server_default="480"),
        sa.Column("grace_period_minutes", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("is_flexible", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_overnight", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )

    with op.batch_alter_table("employees") as batch_op:
        batch_op.add_column(sa.Column("employee_code", sa.String(40), nullable=True))
        batch_op.add_column(sa.Column("department_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("designation", sa.String(100), nullable=False, server_default="Associate"))
        batch_op.add_column(sa.Column("joining_date", sa.String(20), nullable=True))
        batch_op.add_column(sa.Column("work_schedule_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"))
        batch_op.add_column(sa.Column("created_at", sa.String(64), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("updated_at", sa.String(64), nullable=False, server_default=""))
    op.create_index("ix_employees_employee_code", "employees", ["employee_code"], unique=True)
    op.create_index("ix_employees_role", "employees", ["role"])
    op.create_index("ix_employees_department", "employees", ["department"])

    op.create_table(
        "employee_roles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False),
        sa.UniqueConstraint("employee_id", "role_id"),
    )
    op.create_table(
        "schedule_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("schedule_id", sa.Integer(), sa.ForeignKey("work_schedules.id", ondelete="CASCADE"), nullable=False),
        sa.Column("effective_from", sa.String(20), nullable=False),
        sa.Column("effective_to", sa.String(20), nullable=True),
        sa.Column("is_temporary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_schedule_assignments_employee_id", "schedule_assignments", ["employee_id"])

    op.create_table(
        "holidays",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("holiday_date", sa.String(20), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.create_index("ix_holidays_date", "holidays", ["holiday_date"])

    op.create_table(
        "leave_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("leave_type", sa.String(40), nullable=False, server_default="Casual"),
        sa.Column("start_date", sa.String(20), nullable=False),
        sa.Column("end_date", sa.String(20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("reviewed_at", sa.String(64), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_leave_requests_employee_id", "leave_requests", ["employee_id"])

    op.create_table(
        "attendance",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("work_date", sa.String(20), nullable=False),
        sa.Column("check_in", sa.String(64), nullable=True),
        sa.Column("check_out", sa.String(64), nullable=True),
        sa.Column("scheduled_minutes", sa.Integer(), nullable=False, server_default="480"),
        sa.Column("actual_work_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("break_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("verified_productive_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unverified_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("idle_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("late_arrival_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("early_departure_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("overtime_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("schedule_compliance_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(30), nullable=False, server_default="PRESENT"),
        sa.Column("finalized", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("updated_at", sa.String(64), nullable=False, server_default=""),
        sa.UniqueConstraint("employee_id", "work_date"),
    )
    op.create_index("ix_attendance_employee_id", "attendance", ["employee_id"])
    op.create_index("ix_attendance_work_date", "attendance", ["work_date"])

    with op.batch_alter_table("work_sessions") as batch_op:
        batch_op.add_column(sa.Column("schedule_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("device_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("auto_closed", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("interrupted_minutes", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("notes", sa.Text(), nullable=False, server_default=""))

    with op.batch_alter_table("breaks") as batch_op:
        batch_op.add_column(sa.Column("break_type", sa.String(40), nullable=False, server_default="Scheduled"))
        batch_op.add_column(sa.Column("notes", sa.Text(), nullable=False, server_default=""))

    op.create_table(
        "desktop_devices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("device_uid", sa.String(120), nullable=False, unique=True),
        sa.Column("hostname", sa.String(120), nullable=False, server_default=""),
        sa.Column("os_name", sa.String(60), nullable=False, server_default="Windows"),
        sa.Column("os_version", sa.String(60), nullable=False, server_default=""),
        sa.Column("agent_version", sa.String(40), nullable=False, server_default="1.0.0"),
        sa.Column("last_heartbeat", sa.String(64), nullable=True),
        sa.Column("connectivity_status", sa.String(30), nullable=False, server_default="OFFLINE"),
        sa.Column("monitoring_authorized", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_desktop_devices_employee_id", "desktop_devices", ["employee_id"])

    op.create_table(
        "activity_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_uid", sa.String(120), nullable=False, unique=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("work_sessions.id"), nullable=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("desktop_devices.id"), nullable=True),
        sa.Column("event_type", sa.String(40), nullable=False, server_default="heartbeat"),
        sa.Column("start_time", sa.String(64), nullable=False),
        sa.Column("end_time", sa.String(64), nullable=False),
        sa.Column("active_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("idle_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("interaction_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_offline_synced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status", sa.String(30), nullable=False, server_default="RECORDED"),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_activity_events_employee_id", "activity_events", ["employee_id"])
    op.create_index("ix_activity_events_start_time", "activity_events", ["start_time"])

    op.create_table(
        "application_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_uid", sa.String(120), nullable=False, unique=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("work_sessions.id"), nullable=True),
        sa.Column("app_name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(60), nullable=False, server_default="business_app"),
        sa.Column("start_time", sa.String(64), nullable=False),
        sa.Column("end_time", sa.String(64), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_application_usage_employee_id", "application_usage", ["employee_id"])

    op.create_table(
        "website_category_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_uid", sa.String(120), nullable=False, unique=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("work_sessions.id"), nullable=True),
        sa.Column("domain", sa.String(200), nullable=False),
        sa.Column("category", sa.String(60), nullable=False, server_default="Unclassified"),
        sa.Column("start_time", sa.String(64), nullable=False),
        sa.Column("end_time", sa.String(64), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_website_category_events_employee_id", "website_category_events", ["employee_id"])

    op.create_table(
        "business_portal_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("portal_name", sa.String(60), nullable=False),
        sa.Column("record_type", sa.String(60), nullable=False),
        sa.Column("record_code", sa.String(100), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="OPEN"),
        sa.Column("customer_or_candidate", sa.String(150), nullable=False, server_default=""),
        sa.Column("amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metadata_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("updated_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_business_portal_records_employee_id", "business_portal_records", ["employee_id"])
    op.create_index("ix_business_portal_records_portal_name", "business_portal_records", ["portal_name"])

    with op.batch_alter_table("business_events") as batch_op:
        batch_op.add_column(sa.Column("event_type", sa.String(60), nullable=False, server_default="transaction"))
        batch_op.add_column(sa.Column("business_record_id", sa.String(120), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("start_time", sa.String(64), nullable=True))
        batch_op.add_column(sa.Column("end_time", sa.String(64), nullable=True))
        batch_op.add_column(sa.Column("outcome", sa.String(120), nullable=False, server_default="completed"))
        batch_op.add_column(sa.Column("quality_indicator", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("verification_status", sa.String(30), nullable=False, server_default="VERIFIED"))
        batch_op.add_column(sa.Column("metadata_json", sa.Text(), nullable=False, server_default="{}"))
        batch_op.add_column(sa.Column("created_at", sa.String(64), nullable=False, server_default=""))

    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(30), nullable=False, server_default="ACTIVE"),
        sa.Column("start_date", sa.String(20), nullable=True),
        sa.Column("end_date", sa.String(20), nullable=True),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_table(
        "sprints",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False, server_default=""),
        sa.Column("start_date", sa.String(20), nullable=False),
        sa.Column("end_date", sa.String(20), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_sprints_project_id", "sprints", ["project_id"])

    op.create_table(
        "tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("assigned_by", sa.Integer(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("sprint_id", sa.Integer(), sa.ForeignKey("sprints.id"), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("priority", sa.String(20), nullable=False, server_default="Medium"),
        sa.Column("status", sa.String(30), nullable=False, server_default="TODO"),
        sa.Column("due_date", sa.String(20), nullable=False),
        sa.Column("estimated_hours", sa.Float(), nullable=False, server_default="2.0"),
        sa.Column("actual_hours", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deliverable", sa.Text(), nullable=False, server_default=""),
        sa.Column("quality_rating", sa.Integer(), nullable=True),
        sa.Column("rework_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.String(64), nullable=True),
        sa.Column("completed_at", sa.String(64), nullable=True),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("updated_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_tasks_employee_id", "tasks", ["employee_id"])
    op.create_index("ix_tasks_status", "tasks", ["status"])

    op.create_table(
        "subtasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("is_completed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("completed_at", sa.String(64), nullable=True),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_subtasks_task_id", "subtasks", ["task_id"])

    op.create_table(
        "task_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("decision", sa.String(30), nullable=False),
        sa.Column("quality_rating", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("remarks", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )

    op.create_table(
        "productivity_intervals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("work_date", sa.String(20), nullable=False),
        sa.Column("start_time", sa.String(64), nullable=False),
        sa.Column("end_time", sa.String(64), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_type", sa.String(40), nullable=False, server_default="session"),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_productivity_intervals_emp_date", "productivity_intervals", ["employee_id", "work_date"])

    op.create_table(
        "productivity_summaries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("work_date", sa.String(20), nullable=False),
        sa.Column("verified_productive_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("active_business_app_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("client_engagement_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("task_execution_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("indirect_productive_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unverified_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("idle_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("approved_break_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("net_working_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scheduled_seconds", sa.Integer(), nullable=False, server_default="28800"),
        sa.Column("schedule_compliance_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("productivity_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("contribution_score", sa.Float(), nullable=True),
        sa.Column("score_breakdown_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("deterministic_observation", sa.Text(), nullable=False, server_default=""),
        sa.Column("ai_summary", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
        sa.UniqueConstraint("employee_id", "work_date", "version"),
    )
    op.create_index("ix_productivity_summaries_emp_date", "productivity_summaries", ["employee_id", "work_date"])

    op.create_table(
        "scoring_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role_category", sa.String(60), nullable=False, unique=True),
        sa.Column("task_weight", sa.Float(), nullable=False, server_default="30"),
        sa.Column("quality_weight", sa.Float(), nullable=False, server_default="20"),
        sa.Column("erp_crm_weight", sa.Float(), nullable=False, server_default="15"),
        sa.Column("client_weight", sa.Float(), nullable=False, server_default="15"),
        sa.Column("compliance_weight", sa.Float(), nullable=False, server_default="10"),
        sa.Column("activity_weight", sa.Float(), nullable=False, server_default="10"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("updated_at", sa.String(64), nullable=False, server_default=""),
    )

    op.create_table(
        "approval_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_type", sa.String(60), nullable=False),
        sa.Column("target_date", sa.String(20), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=True),
        sa.Column("start_time", sa.String(64), nullable=True),
        sa.Column("end_time", sa.String(64), nullable=True),
        sa.Column("requested_category", sa.String(40), nullable=False, server_default="verified"),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("updated_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_approval_requests_employee_id", "approval_requests", ["employee_id"])
    op.create_index("ix_approval_requests_status", "approval_requests", ["status"])

    op.create_table(
        "approval_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Integer(), sa.ForeignKey("approval_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("remarks", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )

    op.create_table(
        "daily_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("report_date", sa.String(20), nullable=False),
        sa.Column("report_type", sa.String(40), nullable=False, server_default="INDIVIDUAL_PDF"),
        sa.Column("file_path", sa.String(400), nullable=False, server_default=""),
        sa.Column("status", sa.String(30), nullable=False, server_default="GENERATED"),
        sa.Column("summary_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
        sa.UniqueConstraint("employee_id", "report_date", "report_type"),
    )
    op.create_index("ix_daily_reports_date", "daily_reports", ["report_date"])

    op.create_table(
        "report_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("report_id", sa.Integer(), sa.ForeignKey("daily_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("generated_by", sa.Integer(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("trigger_source", sa.String(40), nullable=False, server_default="scheduler"),
        sa.Column("file_path", sa.String(400), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("category", sa.String(40), nullable=False, server_default="info"),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("link_path", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_notifications_employee_id", "notifications", ["employee_id"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("entity_type", sa.String(60), nullable=False),
        sa.Column("entity_id", sa.String(60), nullable=False, server_default=""),
        sa.Column("details_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("ip_address", sa.String(64), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("expires_at", sa.String(64), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("replaced_by_hash", sa.String(128), nullable=True),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )
    op.create_index("ix_refresh_tokens_employee_id", "refresh_tokens", ["employee_id"])

    op.create_table(
        "system_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(80), nullable=False, unique=True),
        sa.Column("value_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("updated_at", sa.String(64), nullable=False, server_default=""),
    )

    op.create_table(
        "privacy_notices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.String(30), nullable=False, unique=True),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("effective_date", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.String(64), nullable=False, server_default=""),
    )

    op.create_table(
        "authorization_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("feature_name", sa.String(60), nullable=False),
        sa.Column("authorized", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notice_version", sa.String(30), nullable=False, server_default="1.0"),
        sa.Column("consented_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("revoked_at", sa.String(64), nullable=True),
    )
    op.create_index("ix_authorization_records_employee_id", "authorization_records", ["employee_id"])

    op.create_table(
        "scheduler_execution_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_name", sa.String(80), nullable=False),
        sa.Column("run_date", sa.String(20), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="RUNNING"),
        sa.Column("records_processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.String(64), nullable=False, server_default=""),
        sa.Column("finished_at", sa.String(64), nullable=True),
    )
    op.create_index("ix_scheduler_execution_job_date", "scheduler_execution_records", ["job_name", "run_date"])


def downgrade() -> None:
    tables = [
        "scheduler_execution_records",
        "authorization_records",
        "privacy_notices",
        "system_settings",
        "refresh_tokens",
        "audit_logs",
        "notifications",
        "report_versions",
        "daily_reports",
        "approval_decisions",
        "approval_requests",
        "scoring_policies",
        "productivity_summaries",
        "productivity_intervals",
        "task_reviews",
        "subtasks",
        "tasks",
        "sprints",
        "projects",
        "business_portal_records",
        "website_category_events",
        "application_usage",
        "activity_events",
        "desktop_devices",
        "attendance",
        "leave_requests",
        "holidays",
        "schedule_assignments",
        "employee_roles",
        "work_schedules",
        "role_permissions",
        "permissions",
        "roles",
        "departments",
    ]
    for t in tables:
        op.drop_table(t)
