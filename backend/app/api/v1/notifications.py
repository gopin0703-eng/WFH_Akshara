"""In-application notifications, configurable alert routing rules, and alert evaluation."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso, now_utc
from ...models.entities import (
    ActivityEvent,
    BusinessPortalRecord,
    DailyReport,
    DesktopDevice,
    Employee,
    Notification,
    SystemSetting,
    Task,
    WorkSession,
)
from ...security.audit import record_audit
from ...security.rbac import get_current_user, require_roles

router = APIRouter(tags=["Notifications & Alerts"])

DEFAULT_ALERT_RULES = {
    "not_logged_in": ["MANAGER", "MANAGEMENT", "ADMIN"],
    "agent_disconnected": ["EMPLOYEE", "ADMIN"],
    "prolonged_inactivity": ["EMPLOYEE", "MANAGER"],
    "missing_daily_report": ["ADMIN", "MANAGEMENT"],
    "missed_deadline": ["EMPLOYEE", "MANAGER"],
    "missed_followup": ["EMPLOYEE", "MANAGER"],
    "incomplete_workbook": ["EMPLOYEE", "MANAGER"],
}


class AlertRulesIn(BaseModel):
    rules: dict[str, list[str]]


class EvaluateAlertsIn(BaseModel):
    target_date: str | None = None


def _get_rules(db: Session) -> dict[str, list[str]]:
    s = db.scalar(select(SystemSetting).where(SystemSetting.key == "alert_routing_rules"))
    if s:
        try:
            return json.loads(s.value_json)
        except Exception:
            pass
    return dict(DEFAULT_ALERT_RULES)


def _route_alert(
    db: Session,
    emp: Employee,
    admins: list[Employee],
    managements: list[Employee],
    rules: dict[str, list[str]],
    rule_key: str,
    title: str,
    message: str,
    link_path: str,
    ts: str,
) -> int:
    targets: set[int] = set()
    roles = rules.get(rule_key, ["ADMIN"])
    if "EMPLOYEE" in roles and rule_key != "not_logged_in":
        targets.add(emp.id)
    if "MANAGER" in roles and emp.manager_id:
        targets.add(emp.manager_id)
    if "MANAGEMENT" in roles:
        for mg in managements:
            targets.add(mg.id)
    if "ADMIN" in roles:
        for adm in admins:
            targets.add(adm.id)

    created = 0
    for tid in targets:
        db.add(
            Notification(
                employee_id=tid,
                title=title,
                message=message,
                category="alert",
                is_read=False,
                link_path=link_path,
                created_at=ts,
            )
        )
        created += 1
    return created


@router.get("/notifications")
def list_notifications(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Notification)
        .where(Notification.employee_id == user.id)
        .order_by(Notification.id.desc())
        .limit(100)
    )
    out = []
    for n in rows:
        if user.role == "EMPLOYEE" and n.title == "Employee Not Logged In":
            continue
        out.append(
            {
                "id": n.id,
                "title": n.title,
                "message": n.message,
                "category": n.category,
                "is_read": n.is_read,
                "link_path": n.link_path,
                "created_at": n.created_at,
            }
        )
    return out


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: int, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if not n or n.employee_id != user.id:
        raise HTTPException(status_code=404, detail="Notification not found")
    n.is_read = True
    db.commit()
    return {"status": "ok"}


@router.post("/notifications/read-all")
def mark_all_read(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    for n in db.scalars(select(Notification).where(Notification.employee_id == user.id, Notification.is_read == False)):  # noqa: E712
        n.is_read = True
    db.commit()
    return {"status": "ok"}


@router.get("/notifications/rules")
def get_alert_rules(user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT")), db: Session = Depends(get_db)):
    return {"rules": _get_rules(db)}


@router.post("/notifications/rules")
def save_alert_rules(
    payload: AlertRulesIn,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    ts = now_iso()
    cleaned = {
        k: [r for r in v if r in ("EMPLOYEE", "MANAGER", "ADMIN")]
        for k, v in payload.rules.items()
    }
    s = db.scalar(select(SystemSetting).where(SystemSetting.key == "alert_routing_rules"))
    if s:
        s.value_json = json.dumps(cleaned)
        s.updated_by = user.id
        s.updated_at = ts
    else:
        db.add(SystemSetting(key="alert_routing_rules", value_json=json.dumps(cleaned), description="Alert routing rules", updated_by=user.id, updated_at=ts))
    record_audit(db, actor_id=user.id, action="alert_rules_updated", entity_type="system_setting", entity_id="alert_routing_rules")
    db.commit()
    return {"rules": cleaned}


@router.post("/notifications/evaluate-alerts")
def evaluate_alerts(
    payload: EvaluateAlertsIn | None = None,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT")),
    db: Session = Depends(get_db),
):
    """Evaluate operational & productivity alert conditions and route notifications."""
    day = (payload.target_date if payload and payload.target_date else None) or str(now_utc().date())
    ts = now_iso()
    rules = _get_rules(db)
    employees = list(db.scalars(select(Employee).where(Employee.active == True, Employee.role == "EMPLOYEE")))  # noqa: E712
    admins = list(db.scalars(select(Employee).where(Employee.active == True, Employee.role == "ADMIN")))  # noqa: E712
    managements = list(db.scalars(select(Employee).where(Employee.active == True, Employee.role == "MANAGEMENT")))  # noqa: E712

    summary = {
        "not_logged_in": 0,
        "agent_disconnected": 0,
        "prolonged_inactivity": 0,
        "missing_daily_report": 0,
        "missed_deadline": 0,
        "missed_followup": 0,
        "incomplete_workbook": 0,
        "notifications_created": 0,
    }

    for emp in employees[:15]:
        has_session = db.scalar(
            select(WorkSession.id).where(WorkSession.employee_id == emp.id, WorkSession.started.like(f"{day}%"))
        )
        if not has_session:
            summary["not_logged_in"] += 1
            summary["notifications_created"] += _route_alert(
                db, emp, admins, managements, rules, "not_logged_in",
                "Employee Not Logged In",
                f"{emp.name} has no recorded work session on {day}.",
                "/attendance", ts,
            )

        disconnected = db.scalar(
            select(DesktopDevice.id).where(
                DesktopDevice.employee_id == emp.id,
                DesktopDevice.connectivity_status != "ONLINE",
            )
        )
        if disconnected:
            summary["agent_disconnected"] += 1
            summary["notifications_created"] += _route_alert(
                db, emp, admins, managements, rules, "agent_disconnected",
                "Monitoring Agent Disconnected",
                f"Desktop agent for {emp.name} is disconnected.",
                "/approvals", ts,
            )

        prolonged = db.scalar(
            select(ActivityEvent.id).where(
                ActivityEvent.employee_id == emp.id,
                ActivityEvent.start_time.like(f"{day}%"),
                ActivityEvent.continuous_inactivity_seconds >= 1800,
            )
        )
        if prolonged:
            summary["prolonged_inactivity"] += 1
            summary["notifications_created"] += _route_alert(
                db, emp, admins, managements, rules, "prolonged_inactivity",
                "Prolonged Unexplained Inactivity",
                f"{emp.name} recorded 30+ minutes of continuous inactivity on {day}. Please review or submit clarification.",
                "/approvals", ts,
            )

        has_report = db.scalar(
            select(DailyReport.id).where(DailyReport.employee_id == emp.id, DailyReport.report_date == day)
        )
        if not has_report:
            summary["missing_daily_report"] += 1
            summary["notifications_created"] += _route_alert(
                db, emp, admins, managements, rules, "missing_daily_report",
                "Missing Daily Report",
                f"Daily report for {emp.name} on {day} has not been generated yet.",
                "/reports", ts,
            )

        overdue = db.scalar(
            select(Task.id).where(
                Task.employee_id == emp.id,
                Task.due_date < day,
                Task.status.notin_(["COMPLETED", "CANCELLED"]),
            )
        )
        if overdue:
            summary["missed_deadline"] += 1
            summary["notifications_created"] += _route_alert(
                db, emp, admins, managements, rules, "missed_deadline",
                "Overdue Task / Missed Deadline",
                f"{emp.name} has pending task(s) past due date {day}.",
                "/tasks", ts,
            )

        incomplete_wb = db.scalar(
            select(BusinessPortalRecord.id).where(
                BusinessPortalRecord.employee_id == emp.id,
                BusinessPortalRecord.portal_name.in_(["Workbook", "Caller ID"]),
                BusinessPortalRecord.status.in_(["OPEN", "ERROR", "PENDING"]),
            )
        )
        if incomplete_wb:
            summary["incomplete_workbook"] += 1
            summary["notifications_created"] += _route_alert(
                db, emp, admins, managements, rules, "incomplete_workbook",
                "Incomplete Workbook / Follow-up Entry",
                f"{emp.name} has open or incomplete Workbook/Caller ID follow-ups.",
                "/portals", ts,
            )

    record_audit(db, actor_id=user.id, action="alerts_evaluated", entity_type="notifications", entity_id=day, details=summary)
    db.commit()
    return summary
