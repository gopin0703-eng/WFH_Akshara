"""Attendance lifecycle, work sessions, breaks, and live dashboard endpoint."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, lock_employee, now_iso
from ...models.entities import Attendance, BreakSession, Employee, WorkSchedule, WorkSession
from ...productivity.engine import calculate_employee_day
from ...security.audit import record_audit
from ...security.rbac import get_current_user, visible_employees

router = APIRouter(tags=["Attendance & Work Sessions"])


def _open_work(db: Session, emp_id: int) -> WorkSession | None:
    return db.scalar(select(WorkSession).where(WorkSession.employee_id == emp_id, WorkSession.ended.is_(None)))


def _open_break(db: Session, session_id: int) -> BreakSession | None:
    return db.scalar(select(BreakSession).where(BreakSession.session_id == session_id, BreakSession.ended.is_(None)))


def _secs(a: str, b: str) -> int:
    return max(0, int((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()))


@router.post("/sessions/{action}")
def session_action(action: str, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ("EMPLOYEE", "MANAGER"):
        raise HTTPException(status_code=403, detail="Work sessions unavailable for this role")

    eid = user.id
    db.rollback()
    lock_employee(db, eid)
    user = db.get(Employee, eid)
    ws = _open_work(db, eid)
    ts = now_iso()

    if action == "start" and not ws:
        ws = WorkSession(employee_id=eid, started=ts, ended=None, schedule_id=user.work_schedule_id)
        db.add(ws)
        db.flush()
        record_audit(db, actor_id=eid, action="session_started", entity_type="work_session", entity_id=str(ws.id))
    elif action == "end" and ws:
        br = _open_break(db, ws.id)
        if br:
            br.ended = ts
        ws.ended = ts
        calculate_employee_day(db, user, ts[:10], persist=True)
        record_audit(db, actor_id=eid, action="session_ended", entity_type="work_session", entity_id=str(ws.id))
    elif action == "break" and ws and not _open_break(db, ws.id):
        br = BreakSession(session_id=ws.id, started=ts, ended=None, break_type="Scheduled")
        db.add(br)
        record_audit(db, actor_id=eid, action="break_started", entity_type="work_session", entity_id=str(ws.id))
    elif action == "resume" and ws and (br := _open_break(db, ws.id)):
        br.ended = ts
        record_audit(db, actor_id=eid, action="break_ended", entity_type="work_session", entity_id=str(ws.id))
    else:
        raise HTTPException(status_code=409, detail="Invalid session transition")

    db.commit()
    return {"status": "ok", "action": action, "timestamp": ts}


@router.get("/attendance")
def list_attendance(
    day: str | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    people = visible_employees(db, user)
    ids = [p.id for p in people]
    q = select(Attendance).where(Attendance.employee_id.in_(ids))
    if day:
        q = q.where(Attendance.work_date == day)
    rows = list(db.scalars(q.order_by(Attendance.work_date.desc(), Attendance.employee_id)))
    return [
        {
            "id": a.id,
            "employee_id": a.employee_id,
            "work_date": a.work_date,
            "check_in": a.check_in,
            "check_out": a.check_out,
            "scheduled_minutes": a.scheduled_minutes,
            "actual_work_minutes": a.actual_work_minutes,
            "break_minutes": a.break_minutes,
            "verified_productive_minutes": a.verified_productive_minutes,
            "unverified_minutes": a.unverified_minutes,
            "idle_minutes": a.idle_minutes,
            "late_arrival_minutes": a.late_arrival_minutes,
            "early_departure_minutes": a.early_departure_minutes,
            "overtime_minutes": a.overtime_minutes,
            "schedule_compliance_pct": a.schedule_compliance_pct,
            "status": a.status,
            "finalized": a.finalized,
        }
        for a in rows
    ]


@router.get("/dashboard")
def dashboard(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    people = visible_employees(db, user)
    ids = [p.id for p in people]
    ts = now_iso()
    day = ts[:10]
    start = f"{day}T00:00:00+00:00"

    session_rows = []
    for ws in db.scalars(select(WorkSession).where(WorkSession.employee_id.in_(ids)).order_by(WorkSession.id.desc())):
        end = ws.ended or ts
        if end <= start:
            continue
        a = max(start, ws.started)
        total = _secs(a, end)
        breaks = sum(
            _secs(max(a, br.started), min(end, br.ended or ts))
            for br in db.scalars(select(BreakSession).where(BreakSession.session_id == ws.id))
        )
        session_rows.append(
            {
                "id": ws.id,
                "employee_id": ws.employee_id,
                "started": ws.started,
                "ended": ws.ended,
                "seconds": total,
                "break_seconds": breaks,
                "unverified_seconds": max(0, total - breaks),
                "auto_closed": ws.auto_closed,
            }
        )

    ws_self = _open_work(db, user.id)
    status = "break" if ws_self and _open_break(db, ws_self.id) else "working" if ws_self else "stopped"

    own_summary = calculate_employee_day(db, user, day, persist=False) if user.role in ("EMPLOYEE", "MANAGER") else None
    schedule = db.get(WorkSchedule, user.work_schedule_id) if user.work_schedule_id else None

    return {
        "date": day,
        "people": [
            {
                "id": p.id,
                "employee_code": p.employee_code,
                "name": p.name,
                "email": p.email,
                "role": p.role,
                "department": p.department,
                "designation": p.designation,
                "manager_id": p.manager_id,
                "active": p.active,
                "timezone": p.timezone,
            }
            for p in people
        ],
        "sessions": session_rows,
        "status": status,
        "verified_seconds": own_summary["verified"] if own_summary else 0,
        "unverified_seconds": sum(x["unverified_seconds"] for x in session_rows) if not own_summary else own_summary["unverified_seconds"],
        "break_seconds": sum(x["break_seconds"] for x in session_rows) if not own_summary else own_summary["break_seconds"],
        "idle_seconds": own_summary["idle_seconds"] if own_summary else 0,
        "active_app_seconds": own_summary["seconds"]["business_app"] if own_summary else 0,
        "monitoring": status == "working",
        "schedule": {
            "name": schedule.name,
            "start_time": schedule.start_time,
            "end_time": schedule.end_time,
            "timezone": schedule.timezone,
            "expected_net_minutes": schedule.expected_net_minutes,
            "break_allowance_minutes": schedule.break_allowance_minutes,
        }
        if schedule
        else None,
    }
