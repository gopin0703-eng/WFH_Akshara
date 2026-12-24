"""Audit logs, system settings, and scheduler administration endpoints."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...models.entities import (
    AuditLog,
    Employee,
    Permission,
    Role,
    RolePermission,
    SchedulerExecutionRecord,
    SystemSetting,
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
