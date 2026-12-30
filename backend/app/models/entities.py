"""Normalized enterprise SQLAlchemy 2.x ORM models."""
from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    head_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")


class RolePermission(Base):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "permission_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), index=True)
    permission_id: Mapped[int] = mapped_column(ForeignKey("permissions.id", ondelete="CASCADE"), index=True)


class WorkSchedule(Base):
    __tablename__ = "work_schedules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True)
    working_days: Mapped[str] = mapped_column(String(60), default="Mon,Tue,Wed,Thu,Fri")
    start_time: Mapped[str] = mapped_column(String(10), default="09:00")
    end_time: Mapped[str] = mapped_column(String(10), default="18:00")
    break_allowance_minutes: Mapped[int] = mapped_column(Integer, default=60)
    expected_net_minutes: Mapped[int] = mapped_column(Integer, default=480)
    grace_period_minutes: Mapped[int] = mapped_column(Integer, default=15)
    is_flexible: Mapped[bool] = mapped_column(Boolean, default=False)
    is_overnight: Mapped[bool] = mapped_column(Boolean, default=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_code: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(40), index=True)
    department: Mapped[str] = mapped_column(String(100), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True)
    designation: Mapped[str] = mapped_column(String(100), default="Associate")
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True, index=True)
    joining_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    work_schedule_id: Mapped[int | None] = mapped_column(ForeignKey("work_schedules.id"), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    created_at: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[str] = mapped_column(String(64), default="")


class EmployeeRole(Base):
    __tablename__ = "employee_roles"
    __table_args__ = (UniqueConstraint("employee_id", "role_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), index=True)


class ScheduleAssignment(Base):
    __tablename__ = "schedule_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    schedule_id: Mapped[int] = mapped_column(ForeignKey("work_schedules.id", ondelete="CASCADE"), index=True)
    effective_from: Mapped[str] = mapped_column(String(20))
    effective_to: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_temporary: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class Holiday(Base):
    __tablename__ = "holidays"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    holiday_date: Mapped[str] = mapped_column(String(20), index=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")


class LeaveRequest(Base):
    __tablename__ = "leave_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    leave_type: Mapped[str] = mapped_column(String(40), default="Casual")
    start_date: Mapped[str] = mapped_column(String(20))
    end_date: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True)
    reviewed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    remarks: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("employee_id", "work_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    work_date: Mapped[str] = mapped_column(String(20), index=True)
    check_in: Mapped[str | None] = mapped_column(String(64), nullable=True)
    check_out: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scheduled_minutes: Mapped[int] = mapped_column(Integer, default=480)
    actual_work_minutes: Mapped[int] = mapped_column(Integer, default=0)
    break_minutes: Mapped[int] = mapped_column(Integer, default=0)
    verified_productive_minutes: Mapped[int] = mapped_column(Integer, default=0)
    unverified_minutes: Mapped[int] = mapped_column(Integer, default=0)
    idle_minutes: Mapped[int] = mapped_column(Integer, default=0)
    late_arrival_minutes: Mapped[int] = mapped_column(Integer, default=0)
    early_departure_minutes: Mapped[int] = mapped_column(Integer, default=0)
    overtime_minutes: Mapped[int] = mapped_column(Integer, default=0)
    schedule_compliance_pct: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(30), default="PRESENT")
    finalized: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[str] = mapped_column(String(64), default="")


class WorkSession(Base):
    __tablename__ = "work_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    started: Mapped[str] = mapped_column(String(64))
    ended: Mapped[str | None] = mapped_column(String(64), nullable=True)
    schedule_id: Mapped[int | None] = mapped_column(ForeignKey("work_schedules.id"), nullable=True)
    device_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auto_closed: Mapped[bool] = mapped_column(Boolean, default=False)
    interrupted_minutes: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")


class BreakSession(Base):
    __tablename__ = "breaks"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("work_sessions.id"), index=True)
    started: Mapped[str] = mapped_column(String(64))
    ended: Mapped[str | None] = mapped_column(String(64), nullable=True)
    break_type: Mapped[str] = mapped_column(String(40), default="Scheduled")
    notes: Mapped[str] = mapped_column(Text, default="")


class DesktopDevice(Base):
    __tablename__ = "desktop_devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    device_uid: Mapped[str] = mapped_column(String(120), unique=True)
    hostname: Mapped[str] = mapped_column(String(120), default="")
    os_name: Mapped[str] = mapped_column(String(60), default="Windows")
    os_version: Mapped[str] = mapped_column(String(60), default="")
    agent_version: Mapped[str] = mapped_column(String(40), default="1.0.0")
    last_heartbeat: Mapped[str | None] = mapped_column(String(64), nullable=True)
    connectivity_status: Mapped[str] = mapped_column(String(30), default="OFFLINE")
    monitoring_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class ActivityEvent(Base):
    __tablename__ = "activity_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_uid: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("work_sessions.id"), nullable=True, index=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("desktop_devices.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), default="heartbeat")
    start_time: Mapped[str] = mapped_column(String(64), index=True)
    end_time: Mapped[str] = mapped_column(String(64))
    active_seconds: Mapped[int] = mapped_column(Integer, default=0)
    idle_seconds: Mapped[int] = mapped_column(Integer, default=0)
    continuous_inactivity_seconds: Mapped[int] = mapped_column(Integer, default=0)
    interaction_count: Mapped[int] = mapped_column(Integer, default=0)
    keyboard_count: Mapped[int] = mapped_column(Integer, default=0)
    mouse_move_count: Mapped[int] = mapped_column(Integer, default=0)
    mouse_click_count: Mapped[int] = mapped_column(Integer, default=0)
    scroll_count: Mapped[int] = mapped_column(Integer, default=0)
    last_interaction_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_offline_synced: Mapped[bool] = mapped_column(Boolean, default=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(30), default="RECORDED")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class WebcamAttentionEvent(Base):
    """Supporting-only presence/gaze signals; never stores video, identity, or emotion."""

    __tablename__ = "webcam_attention_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_uid: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("work_sessions.id"), nullable=True)
    face_present: Mapped[bool] = mapped_column(Boolean, default=True)
    face_visible: Mapped[bool] = mapped_column(Boolean, default=True)
    screen_facing_gaze: Mapped[bool] = mapped_column(Boolean, default=True)
    workstation_absent: Mapped[bool] = mapped_column(Boolean, default=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    supporting_indicator_only: Mapped[bool] = mapped_column(Boolean, default=True)
    recorded_at: Mapped[str] = mapped_column(String(64), default="")


class ScreenshotEvent(Base):
    """Disclosed, limited screenshot verification metadata with retention and redaction flags."""

    __tablename__ = "screenshot_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_uid: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("work_sessions.id"), nullable=True)
    trigger_type: Mapped[str] = mapped_column(String(40), default="configurable_interval")
    interval_minutes: Mapped[int] = mapped_column(Integer, default=30)
    sensitive_redaction_applied: Mapped[bool] = mapped_column(Boolean, default=True)
    retention_days: Mapped[int] = mapped_column(Integer, default=30)
    expires_at: Mapped[str] = mapped_column(String(64), default="")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    summary_label: Mapped[str] = mapped_column(String(200), default="Simulated disclosed workspace capture")
    captured_at: Mapped[str] = mapped_column(String(64), default="")


class SopAnnouncement(Base):
    """Indexed SOPs and Company Announcements for the AI Assistant."""

    __tablename__ = "sop_announcements"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), index=True)
    category: Mapped[str] = mapped_column(String(40), index=True)  # 'SOP' or 'Announcement'
    content: Mapped[str] = mapped_column(Text)
    tags: Mapped[str] = mapped_column(String(300), default="")
    link_path: Mapped[str] = mapped_column(String(200), default="")
    published_at: Mapped[str] = mapped_column(String(64), index=True)
    updated_at: Mapped[str] = mapped_column(String(64))


class ApplicationUsage(Base):
    __tablename__ = "application_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_uid: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("work_sessions.id"), nullable=True)
    app_name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(60), default="business_app")
    start_time: Mapped[str] = mapped_column(String(64))
    end_time: Mapped[str] = mapped_column(String(64))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class WebsiteCategoryEvent(Base):
    __tablename__ = "website_category_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_uid: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("work_sessions.id"), nullable=True)
    domain: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(60), default="Unclassified")
    start_time: Mapped[str] = mapped_column(String(64))
    end_time: Mapped[str] = mapped_column(String(64))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class BusinessPortalRecord(Base):
    __tablename__ = "business_portal_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    portal_name: Mapped[str] = mapped_column(String(60), index=True)
    record_type: Mapped[str] = mapped_column(String(60))
    record_code: Mapped[str] = mapped_column(String(100), index=True)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(40), default="OPEN")
    customer_or_candidate: Mapped[str] = mapped_column(String(150), default="")
    amount: Mapped[float] = mapped_column(Float, default=0.0)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=0)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[str] = mapped_column(String(64), default="")


class BusinessEvent(Base):
    __tablename__ = "business_events"
    __table_args__ = (UniqueConstraint("source", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    source: Mapped[str] = mapped_column(String(60), index=True)
    external_id: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    occurred: Mapped[str] = mapped_column(String(64))
    event_type: Mapped[str] = mapped_column(String(60), default="transaction")
    business_record_id: Mapped[str] = mapped_column(String(120), default="")
    start_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    end_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    outcome: Mapped[str] = mapped_column(String(120), default="completed")
    quality_indicator: Mapped[float | None] = mapped_column(Float, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(30), default="VERIFIED")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="ACTIVE")
    start_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    end_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class Sprint(Base):
    __tablename__ = "sprints"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    goal: Mapped[str] = mapped_column(Text, default="")
    start_date: Mapped[str] = mapped_column(String(20))
    end_date: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), default="ACTIVE")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"), nullable=True, index=True)
    sprint_id: Mapped[int | None] = mapped_column(ForeignKey("sprints.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(20), default="Medium")
    status: Mapped[str] = mapped_column(String(30), default="TODO", index=True)
    due_date: Mapped[str] = mapped_column(String(20), index=True)
    estimated_hours: Mapped[float] = mapped_column(Float, default=2.0)
    actual_hours: Mapped[float] = mapped_column(Float, default=0.0)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    deliverable: Mapped[str] = mapped_column(Text, default="")
    quality_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rework_count: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    completed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[str] = mapped_column(String(64), default="")


class Subtask(Base):
    __tablename__ = "subtasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    is_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class TaskReview(Base):
    __tablename__ = "task_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    decision: Mapped[str] = mapped_column(String(30))
    quality_rating: Mapped[int] = mapped_column(Integer, default=0)
    remarks: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class ProductivityInterval(Base):
    __tablename__ = "productivity_intervals"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    work_date: Mapped[str] = mapped_column(String(20), index=True)
    start_time: Mapped[str] = mapped_column(String(64))
    end_time: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(40))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    source_type: Mapped[str] = mapped_column(String(40), default="session")
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    explanation: Mapped[str] = mapped_column(Text, default="")
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class ProductivitySummary(Base):
    __tablename__ = "productivity_summaries"
    __table_args__ = (UniqueConstraint("employee_id", "work_date", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    work_date: Mapped[str] = mapped_column(String(20), index=True)
    verified_productive_seconds: Mapped[int] = mapped_column(Integer, default=0)
    active_business_app_seconds: Mapped[int] = mapped_column(Integer, default=0)
    client_engagement_seconds: Mapped[int] = mapped_column(Integer, default=0)
    task_execution_seconds: Mapped[int] = mapped_column(Integer, default=0)
    indirect_productive_seconds: Mapped[int] = mapped_column(Integer, default=0)
    unverified_seconds: Mapped[int] = mapped_column(Integer, default=0)
    idle_seconds: Mapped[int] = mapped_column(Integer, default=0)
    approved_break_seconds: Mapped[int] = mapped_column(Integer, default=0)
    net_working_seconds: Mapped[int] = mapped_column(Integer, default=0)
    scheduled_seconds: Mapped[int] = mapped_column(Integer, default=28800)
    schedule_compliance_pct: Mapped[float] = mapped_column(Float, default=0.0)
    productivity_pct: Mapped[float] = mapped_column(Float, default=0.0)
    contribution_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_breakdown_json: Mapped[str] = mapped_column(Text, default="{}")
    deterministic_observation: Mapped[str] = mapped_column(Text, default="")
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class ScoringPolicy(Base):
    __tablename__ = "scoring_policies"

    id: Mapped[int] = mapped_column(primary_key=True)
    role_category: Mapped[str] = mapped_column(String(60), unique=True)
    task_weight: Mapped[float] = mapped_column(Float, default=30.0)
    quality_weight: Mapped[float] = mapped_column(Float, default=20.0)
    erp_crm_weight: Mapped[float] = mapped_column(Float, default=15.0)
    client_weight: Mapped[float] = mapped_column(Float, default=15.0)
    compliance_weight: Mapped[float] = mapped_column(Float, default=10.0)
    activity_weight: Mapped[float] = mapped_column(Float, default=10.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(64), default="")


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    request_type: Mapped[str] = mapped_column(String(60), index=True)
    target_date: Mapped[str] = mapped_column(String(20), index=True)
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    end_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    requested_category: Mapped[str] = mapped_column(String(40), default="verified")
    explanation: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[str] = mapped_column(String(64), default="")


class ApprovalDecision(Base):
    __tablename__ = "approval_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("approval_requests.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    decision: Mapped[str] = mapped_column(String(20))
    remarks: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class DailyReport(Base):
    __tablename__ = "daily_reports"
    __table_args__ = (UniqueConstraint("employee_id", "report_date", "report_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True, index=True)
    report_date: Mapped[str] = mapped_column(String(20), index=True)
    report_type: Mapped[str] = mapped_column(String(40), default="INDIVIDUAL_PDF")
    file_path: Mapped[str] = mapped_column(String(400), default="")
    status: Mapped[str] = mapped_column(String(30), default="GENERATED")
    summary_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class ReportVersion(Base):
    __tablename__ = "report_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("daily_reports.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    generated_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True)
    trigger_source: Mapped[str] = mapped_column(String(40), default="scheduler")
    file_path: Mapped[str] = mapped_column(String(400), default="")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    message: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40), default="info")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    link_path: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[str] = mapped_column(String(64), default="")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[str] = mapped_column(String(60), default="")
    details_json: Mapped[str] = mapped_column(Text, default="{}")
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[str] = mapped_column(String(64), default="", index=True)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    expires_at: Mapped[str] = mapped_column(String(64))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    replaced_by_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class SystemSetting(Base):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True)
    value_json: Mapped[str] = mapped_column(Text, default="{}")
    description: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(64), default="")


class PrivacyNotice(Base):
    __tablename__ = "privacy_notices"

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(30), unique=True)
    title: Mapped[str] = mapped_column(String(150))
    content: Mapped[str] = mapped_column(Text)
    effective_date: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class AuthorizationRecord(Base):
    __tablename__ = "authorization_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    feature_name: Mapped[str] = mapped_column(String(60))
    authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    notice_version: Mapped[str] = mapped_column(String(30), default="1.0")
    consented_at: Mapped[str] = mapped_column(String(64), default="")
    revoked_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class SchedulerExecutionRecord(Base):
    __tablename__ = "scheduler_execution_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_name: Mapped[str] = mapped_column(String(80), index=True)
    run_date: Mapped[str] = mapped_column(String(20), index=True)
    status: Mapped[str] = mapped_column(String(30), default="RUNNING")
    records_processed: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[str] = mapped_column(String(64), default="")
    finished_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class KnowledgeDocument(Base):
    """Uploaded or curated SOPs and company announcements for the Knowledge Assistant."""

    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), index=True)
    category: Mapped[str] = mapped_column(String(40), default="SOP", index=True)
    source_type: Mapped[str] = mapped_column(String(30), default="markdown")
    source_name: Mapped[str] = mapped_column(String(200), default="Manual Entry")
    content: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[str] = mapped_column(String(250), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    published_at: Mapped[str] = mapped_column(String(64), default="", index=True)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[str] = mapped_column(String(64), default="")


class ActivityAuthenticityEvent(Base):
    """Minute-level aggregate activity authenticity telemetry and derived classification."""

    __tablename__ = "activity_authenticity_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_uid: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("work_sessions.id"), nullable=True, index=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("desktop_devices.id"), nullable=True)
    window_start: Mapped[str] = mapped_column(String(64), index=True)
    window_end: Mapped[str] = mapped_column(String(64))
    source_mode: Mapped[str] = mapped_column(String(30), default="browser_limited")  # 'electron' | 'browser_limited'
    telemetry_complete: Mapped[bool] = mapped_column(Boolean, default=True)
    capability_status: Mapped[str] = mapped_column(String(30), default="LIMITED_BROWSER")  # 'AVAILABLE' | 'LIMITED_BROWSER' | 'UNAVAILABLE'
    classification: Mapped[str] = mapped_column(String(30), default="ACTIVE", index=True)  # 'ACTIVE' | 'IDLE' | 'SUSPICIOUS' | 'UNVERIFIED'
    anomaly_category: Mapped[str] = mapped_column(String(60), default="NONE", index=True)
    anomaly_flags_json: Mapped[str] = mapped_column(Text, default="[]")
    variety_score: Mapped[float] = mapped_column(Float, default=0.0)
    mouse_move_count: Mapped[int] = mapped_column(Integer, default=0)
    mouse_click_count: Mapped[int] = mapped_column(Integer, default=0)
    scroll_count: Mapped[int] = mapped_column(Integer, default=0)
    keyboard_count: Mapped[int] = mapped_column(Integer, default=0)
    window_switch_count: Mapped[int] = mapped_column(Integer, default=0)
    stuck_touch_seconds: Mapped[int] = mapped_column(Integer, default=0)
    stationary_pointer_seconds: Mapped[int] = mapped_column(Integer, default=0)
    held_key_seconds: Mapped[int] = mapped_column(Integer, default=0)
    repetitive_pattern_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    corroborated_portal: Mapped[str | None] = mapped_column(String(60), nullable=True)
    explanation_status: Mapped[str] = mapped_column(String(30), default="NONE")  # 'NONE' | 'REQUESTED' | 'DISPUTED' | 'APPROVED' | 'REJECTED'
    is_offline_synced: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class PresenceCheck(Base):
    """Adaptive 'Are you there?' presence verification log."""

    __tablename__ = "presence_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    check_uid: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("work_sessions.id"), nullable=True, index=True)
    trigger_reason: Mapped[str] = mapped_column(String(120), default="sustained_anomaly")
    status: Mapped[str] = mapped_column(String(40), default="PENDING", index=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=75)
    prompted_at: Mapped[str] = mapped_column(String(64), index=True)
    responded_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cooldown_until: Mapped[str | None] = mapped_column(String(64), nullable=True)
    deferral_reason: Mapped[str] = mapped_column(String(120), default="")
    button_x_pct: Mapped[int] = mapped_column(Integer, default=50)
    button_y_pct: Mapped[int] = mapped_column(Integer, default=50)
    created_at: Mapped[str] = mapped_column(String(64), default="")


class AuthenticityDispute(Base):
    """Employee anomaly explanation, dispute, and authorized human review."""

    __tablename__ = "authenticity_disputes"

    id: Mapped[int] = mapped_column(primary_key=True)
    authenticity_event_id: Mapped[int] = mapped_column(
        ForeignKey("activity_authenticity_events.id", ondelete="CASCADE"), index=True
    )
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    reason_category: Mapped[str] = mapped_column(String(60), default="Reading")
    explanation: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="PENDING", index=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"), nullable=True)
    review_remarks: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(64), default="")
    reviewed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class DemoRecord(Base):
    """Legacy sandbox record table preserved for backward compatibility."""

    __tablename__ = "demo_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[str] = mapped_column(Text)
    created: Mapped[str] = mapped_column(String(64))
