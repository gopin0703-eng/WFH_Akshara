"""Audit logs, system settings, and scheduler administration endpoints."""
from __future__ import annotations

import json
import os
import re
import time

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ...core.database import Base, get_db, now_iso
from ...core.security import hash_password
from ...models.entities import (
    ActivityAuthenticityEvent,
    ActivityEvent,
    ApprovalDecision,
    ApprovalRequest,
    Attendance,
    AuditLog,
    AuthenticityDispute,
    AuthorizationRecord,
    BreakSession,
    BusinessPortalRecord,
    DailyReport,
    Department,
    DesktopDevice,
    Employee,
    EmployeeRole,
    Notification,
    Permission,
    PresenceCheck,
    ProductivitySummary,
    RefreshToken,
    Role,
    RolePermission,
    SchedulerExecutionRecord,
    SystemSetting,
    Task,
    WorkSession,
)
from ...security.audit import record_audit
from ...security.rbac import require_roles

router = APIRouter(tags=["Admin, Audit & Settings"])


class SettingIn(BaseModel):
    key: str
    value: dict | list | str | int | float | bool
    description: str = ""


@router.get("/audit")
def list_audit_logs(
    limit: int = 150,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500)))
    return [
        {
            "id": a.id,
            "actor_id": a.actor_id,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "details": json.loads(a.details_json or "{}"),
            "ip_address": a.ip_address,
            "created_at": a.created_at,
        }
        for a in rows
    ]


@router.get("/settings")
def list_settings(user: Employee = Depends(require_roles("ADMIN")), db: Session = Depends(get_db)):
    rows = db.scalars(select(SystemSetting).order_by(SystemSetting.key))
    return [
        {
            "key": s.key,
            "value": json.loads(s.value_json or "{}"),
            "description": s.description,
            "updated_at": s.updated_at,
        }
        for s in rows
    ]


@router.post("/settings")
def upsert_setting(payload: SettingIn, user: Employee = Depends(require_roles("ADMIN")), db: Session = Depends(get_db)):
    s = db.scalar(select(SystemSetting).where(SystemSetting.key == payload.key))
    ts = now_iso()
    if s:
        s.value_json = json.dumps(payload.value)
        if payload.description:
            s.description = payload.description
        s.updated_by = user.id
        s.updated_at = ts
    else:
        s = SystemSetting(
            key=payload.key,
            value_json=json.dumps(payload.value),
            description=payload.description,
            updated_by=user.id,
            updated_at=ts,
        )
        db.add(s)
    record_audit(db, actor_id=user.id, action="setting_updated", entity_type="system_setting", entity_id=payload.key)
    db.commit()
    return {"key": s.key, "status": "saved"}


@router.get("/scheduler/status")
def scheduler_status(user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT")), db: Session = Depends(get_db)):
    rows = db.scalars(select(SchedulerExecutionRecord).order_by(SchedulerExecutionRecord.id.desc()).limit(30))
    return [
        {
            "id": r.id,
            "job_name": r.job_name,
            "run_date": r.run_date,
            "status": r.status,
            "records_processed": r.records_processed,
            "error_message": r.error_message,
            "started_at": r.started_at,
            "finished_at": r.finished_at,
        }
        for r in rows
    ]


class ApprovedAppsIn(BaseModel):
    apps: list[str]


class ReportScheduleIn(BaseModel):
    hour: int = Field(ge=0, le=23)
    minute: int = Field(ge=0, le=59)
    timezone: str = "Asia/Kolkata"


class RolePermissionsIn(BaseModel):
    permissions: list[str]


DEFAULT_APPROVED_APPS = [
    "Akshara ERP",
    "Workbook",
    "Caller ID",
    "Sale Point",
    "Employee Portal",
    "Sprint Board",
    "HRMS",
    "ATS",
    "VS Code",
    "Google Workspace",
]

DEFAULT_ROLE_PERMS = {
    "EMPLOYEE": ["session:manage", "task:update", "portal:record", "approval:request", "report:view_own"],
    "MANAGER": ["session:manage", "task:assign", "task:review", "approval:decide_team", "report:view_team"],
    "MANAGEMENT": ["analytics:view_org", "report:export_org", "audit:view", "privacy:timer_config"],
    "ADMIN": ["employee:crud", "schedule:crud", "policy:crud", "approval:decide_all", "audit:view", "settings:manage"],
}


@router.get("/admin/approved-apps")
def get_approved_apps(user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT", "MANAGER", "EMPLOYEE")), db: Session = Depends(get_db)):
    s = db.scalar(select(SystemSetting).where(SystemSetting.key == "approved_applications"))
    apps = json.loads(s.value_json) if s else DEFAULT_APPROVED_APPS
    return {"apps": apps}


@router.post("/admin/approved-apps")
def set_approved_apps(payload: ApprovedAppsIn, user: Employee = Depends(require_roles("ADMIN")), db: Session = Depends(get_db)):
    ts = now_iso()
    cleaned = [a.strip() for a in payload.apps if a.strip()]
    s = db.scalar(select(SystemSetting).where(SystemSetting.key == "approved_applications"))
    if s:
        s.value_json = json.dumps(cleaned)
        s.updated_by = user.id
        s.updated_at = ts
    else:
        db.add(SystemSetting(key="approved_applications", value_json=json.dumps(cleaned), description="Approved business applications", updated_by=user.id, updated_at=ts))
    record_audit(db, actor_id=user.id, action="approved_apps_updated", entity_type="system_setting", entity_id="approved_applications", details={"count": len(cleaned)})
    db.commit()
    return {"apps": cleaned}


@router.get("/admin/report-schedule")
def get_report_schedule(user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT")), db: Session = Depends(get_db)):
    s = db.scalar(select(SystemSetting).where(SystemSetting.key == "report_schedule_ist"))
    return json.loads(s.value_json) if s else {"hour": 18, "minute": 5, "timezone": "Asia/Kolkata"}


@router.post("/admin/report-schedule")
def set_report_schedule(payload: ReportScheduleIn, user: Employee = Depends(require_roles("ADMIN")), db: Session = Depends(get_db)):
    ts = now_iso()
    val = payload.model_dump()
    s = db.scalar(select(SystemSetting).where(SystemSetting.key == "report_schedule_ist"))
    if s:
        s.value_json = json.dumps(val)
        s.updated_by = user.id
        s.updated_at = ts
    else:
        db.add(SystemSetting(key="report_schedule_ist", value_json=json.dumps(val), description="Daily report generation schedule", updated_by=user.id, updated_at=ts))
    record_audit(db, actor_id=user.id, action="report_schedule_updated", entity_type="system_setting", entity_id="report_schedule_ist", details=val)
    db.commit()
    return val


@router.get("/roles/permissions")
def get_role_permissions(user: Employee = Depends(require_roles("ADMIN")), db: Session = Depends(get_db)):
    roles = list(db.scalars(select(Role).order_by(Role.id)))
    out = {}
    for r in roles:
        perms = list(
            db.scalars(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == r.id)
            )
        )
        out[r.name] = perms if perms else DEFAULT_ROLE_PERMS.get(r.name, [])
    return out


@router.post("/roles/{role_name}/permissions")
def set_role_permissions(role_name: str, payload: RolePermissionsIn, user: Employee = Depends(require_roles("ADMIN")), db: Session = Depends(get_db)):
    role = db.scalar(select(Role).where(Role.name == role_name.upper()))
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    for code in payload.permissions:
        c = code.strip()
        if not c:
            continue
        perm = db.scalar(select(Permission).where(Permission.code == c))
        if not perm:
            perm = Permission(code=c, description=c)
            db.add(perm)
            db.flush()
        db.add(RolePermission(role_id=role.id, permission_id=perm.id))
    record_audit(db, actor_id=user.id, action="role_permissions_updated", entity_type="role", entity_id=role.name, details={"permissions": payload.permissions})
    db.commit()
    return {"role": role.name, "permissions": payload.permissions}


class WorkbookSyncIn(BaseModel):
    initial_password: str = Field(default="AksharaTemp!2026", min_length=8, max_length=128)
    include_local_accounts: bool = False


class CleanupDemoIn(BaseModel):
    confirm_delete_demo: bool = False
    keep_admin_email: str | None = "admin@akshara.example"


_AUTO_SYNC_STATE = {"next_allowed_at": 0.0}


def auto_sync_workbook_employees_if_due(db: Session, actor_id: int | None = None) -> None:
    """Silently auto-sync employees from Workbook API at most once every 15 minutes."""
    now = time.monotonic()
    if now < _AUTO_SYNC_STATE["next_allowed_at"]:
        return
    api_url = (os.getenv("WORKBOOK_API_URL") or "").strip().rstrip("/")
    api_key = (os.getenv("WORKBOOK_API_KEY") or "").strip()
    if not api_url or not api_key or "dummy.akshara.local" in api_url or api_key.startswith("dummy-"):
        return
    _AUTO_SYNC_STATE["next_allowed_at"] = now + 900.0
    try:
        _run_workbook_employee_sync(db, api_url, api_key, actor_id=actor_id, timeout=5.0)
    except Exception:
        # Back off 2 minutes if Workbook is temporarily sleeping/unreachable
        _AUTO_SYNC_STATE["next_allowed_at"] = now + 120.0


def _run_workbook_employee_sync(
    db: Session,
    api_url: str,
    api_key: str,
    actor_id: int | None = None,
    initial_password: str = "AksharaTemp!2026",
    include_local_accounts: bool = False,
    timeout: float = 15.0,
) -> dict:
    target_url = api_url if api_url.endswith("/teams") else f"{api_url}/teams"
    resp = httpx.get(target_url, headers={"X-API-Key": api_key}, timeout=timeout)
    resp.raise_for_status()
    body = resp.json()
    teams = body.get("data") if isinstance(body, dict) else body
    if not isinstance(teams, list):
        raise ValueError("Unexpected Workbook API response format.")

    default_pw_hash = hash_password(os.getenv("WORKBOOK_SYNC_INITIAL_PASSWORD") or initial_password)
    ts = now_iso()

    created_count = 0
    updated_count = 0
    departments_synced = 0
    seen_emails: set[str] = set()

    for team in teams:
        if not isinstance(team, dict):
            continue
        dept_name = str(team.get("department") or team.get("name") or "General").strip()[:100]
        raw_code = str(team.get("code") or re.sub(r"[^A-Za-z0-9]", "", dept_name)[:8] or "GEN").upper()[:30]
        dept = db.scalar(select(Department).where(Department.name == dept_name))
        if not dept:
            code_exists = db.scalar(select(Department).where(Department.code == raw_code))
            dept_code = f"{raw_code[:24]}-{departments_synced + 1}" if code_exists else raw_code
            dept = Department(name=dept_name, code=dept_code, description=str(team.get("description") or "")[:300], created_at=ts)
            db.add(dept)
            db.flush()
            departments_synced += 1

        members = team.get("members") or []
        leader_id: int | None = None
        team_member_ids: list[int] = []

        for m in members:
            if not isinstance(m, dict):
                continue
            u = m.get("user")
            if not isinstance(u, dict):
                continue
            email = str(u.get("email") or "").strip().lower()
            name = str(u.get("name") or "").strip()[:120]
            if not email or not name:
                continue
            if not include_local_accounts and email.endswith(".local"):
                continue

            sys_role = str(u.get("systemRole") or "").upper()
            team_role = str(m.get("teamRole") or "Member").strip()
            if sys_role == "ADMIN":
                mapped_role = "ADMIN"
            elif sys_role == "MANAGEMENT":
                mapped_role = "MANAGEMENT"
            elif sys_role == "MANAGER" or team_role.lower() == "leader":
                mapped_role = "MANAGER"
            else:
                mapped_role = "EMPLOYEE"

            is_active = str(u.get("status") or "ACTIVE").upper() == "ACTIVE"
            joined = str(m.get("joinedAt") or "")[:10] or None
            designation = str(u.get("title") or team_role or "Associate")[:100]

            emp = db.scalar(select(Employee).where(Employee.email == email))
            if not emp:
                emp = Employee(
                    name=name,
                    email=email,
                    password=default_pw_hash,
                    role=mapped_role,
                    department=dept.name,
                    department_id=dept.id,
                    designation=designation,
                    joining_date=joined,
                    active=is_active,
                    timezone="Asia/Kolkata",
                    created_at=ts,
                    updated_at=ts,
                )
                db.add(emp)
                db.flush()
                emp.employee_code = emp.employee_code or f"AK-{emp.id:04d}"
                created_count += 1
            else:
                emp.name = name
                emp.department = dept.name
                emp.department_id = dept.id
                emp.designation = designation
                emp.role = mapped_role
                emp.active = is_active
                if joined and not emp.joining_date:
                    emp.joining_date = joined
                emp.updated_at = ts
                if email not in seen_emails:
                    updated_count += 1

            seen_emails.add(email)
            if team_role.lower() == "leader" and leader_id is None:
                leader_id = emp.id
            elif mapped_role != "ADMIN":
                team_member_ids.append(emp.id)

        if leader_id:
            for mid in team_member_ids:
                if mid != leader_id:
                    m_emp = db.get(Employee, mid)
                    if m_emp and not m_emp.manager_id:
                        m_emp.manager_id = leader_id

    if actor_id is not None:
        record_audit(
            db,
            actor_id=actor_id,
            action="workbook_employees_synced",
            entity_type="employee",
            entity_id="workbook",
            details={"created": created_count, "updated": updated_count, "departments": departments_synced},
        )
    db.commit()
    return {
        "status": "synced",
        "created": created_count,
        "updated": updated_count,
        "departments_created": departments_synced,
        "total_synced": len(seen_emails),
    }


@router.post("/admin/sync-employees-from-workbook")
def sync_employees_from_workbook(
    payload: WorkbookSyncIn | None = None,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    """Sync real departments, teams, roles, and employees from the configured Workbook API."""
    api_url = (os.getenv("WORKBOOK_API_URL") or "").strip().rstrip("/")
    api_key = (os.getenv("WORKBOOK_API_KEY") or "").strip()
    if not api_url or not api_key:
        raise HTTPException(
            status_code=503,
            detail="WORKBOOK_API_URL and WORKBOOK_API_KEY must be configured on the backend server.",
        )
    req = payload or WorkbookSyncIn()
    try:
        return _run_workbook_employee_sync(
            db,
            api_url,
            api_key,
            actor_id=user.id,
            initial_password=req.initial_password,
            include_local_accounts=req.include_local_accounts,
        )
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Workbook API error ({exc.response.status_code})") from exc
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Workbook API unreachable: {exc}") from exc


@router.post("/admin/cleanup-demo-employees")
def cleanup_demo_employees(
    payload: CleanupDemoIn,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    """Safely delete fictional *.example demo employees and their demo records after verification."""
    if not payload.confirm_delete_demo:
        raise HTTPException(status_code=400, detail="Set confirm_delete_demo=true to confirm removal of fictional demo accounts.")

    keep_email = (payload.keep_admin_email or "").strip().lower()
    if not keep_email:
        real_admin = db.scalar(
            select(Employee).where(
                Employee.active == True,  # noqa: E712
                Employee.role == "ADMIN",
                ~Employee.email.endswith(".example"),
            )
        )
        if not real_admin:
            raise HTTPException(
                status_code=400,
                detail="Cannot delete admin@akshara.example until at least one real active ADMIN account exists.",
            )

    q = select(Employee).where(Employee.email.endswith(".example"))
    if keep_email:
        q = q.where(Employee.email != keep_email)
    demo_emps = list(db.scalars(q))
    demo_ids = [e.id for e in demo_emps]
    if not demo_ids:
        return {"status": "nothing_to_delete", "deleted_employees": 0}

    # Clear manager self-references first
    for emp in db.scalars(select(Employee).where(Employee.manager_id.in_(demo_ids))):
        emp.manager_id = None
    db.flush()

    # Delete child rows of parent tables owned by demo employees
    session_ids = list(db.scalars(select(WorkSession.id).where(WorkSession.employee_id.in_(demo_ids))))
    if session_ids:
        db.execute(delete(BreakSession).where(BreakSession.session_id.in_(session_ids)))

    req_ids = list(db.scalars(select(ApprovalRequest.id).where(ApprovalRequest.employee_id.in_(demo_ids))))
    if req_ids:
        db.execute(delete(ApprovalDecision).where(ApprovalDecision.request_id.in_(req_ids)))

    task_ids = list(db.scalars(select(Task.id).where(Task.employee_id.in_(demo_ids))))
    if task_ids:
        for child_name in ("subtasks", "task_reviews"):
            if child_name in Base.metadata.tables:
                t_tbl = Base.metadata.tables[child_name]
                if "task_id" in t_tbl.c:
                    db.execute(t_tbl.delete().where(t_tbl.c.task_id.in_(task_ids)))

    report_ids = list(db.scalars(select(DailyReport.id).where(DailyReport.employee_id.in_(demo_ids))))
    if report_ids and "report_versions" in Base.metadata.tables:
        rv_tbl = Base.metadata.tables["report_versions"]
        if "report_id" in rv_tbl.c:
            db.execute(rv_tbl.delete().where(rv_tbl.c.report_id.in_(report_ids)))

    # Clean every table in Base.metadata that references employees.id (children before parents)
    for table in reversed(Base.metadata.sorted_tables):
        if table.name == "employees":
            continue
        emp_fk_cols = [fk.parent for fk in table.foreign_keys if fk.target_fullname == "employees.id"]
        if not emp_fk_cols:
            continue
        for col in emp_fk_cols:
            if col.nullable and col.name != "employee_id":
                db.execute(table.update().where(col.in_(demo_ids)).values({col.name: None}))
        for col in emp_fk_cols:
            if not col.nullable or col.name == "employee_id":
                db.execute(table.delete().where(col.in_(demo_ids)))

    db.execute(delete(Employee).where(Employee.id.in_(demo_ids)))
    record_audit(
        db,
        actor_id=user.id,
        action="demo_employees_cleaned_up",
        entity_type="employee",
        entity_id="demo_cleanup",
        details={"deleted_count": len(demo_ids), "kept_admin": keep_email or None},
    )
    db.commit()
    return {"status": "cleaned", "deleted_employees": len(demo_ids), "kept_admin": keep_email or None}
