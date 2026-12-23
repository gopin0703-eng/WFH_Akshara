"""Audit logs, system settings, and scheduler administration endpoints."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...models.entities import AuditLog, Employee, SchedulerExecutionRecord, SystemSetting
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
