"""Work schedules, schedule assignments, holidays, and leave requests."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...models.entities import Employee, Holiday, LeaveRequest, ScheduleAssignment, WorkSchedule
from ...security.audit import record_audit
from ...security.rbac import assert_employee_in_scope, get_current_user, require_roles, visible_employee_ids

router = APIRouter(tags=["Work Schedules & Leave"])


class ScheduleIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    department_id: int | None = None
    working_days: str = "Mon,Tue,Wed,Thu,Fri"
    start_time: str = "09:00"
    end_time: str = "18:00"
    break_allowance_minutes: int = Field(default=60, ge=0, le=240)
    expected_net_minutes: int = Field(default=480, ge=60, le=960)
    grace_period_minutes: int = Field(default=15, ge=0, le=120)
    is_flexible: bool = False
    is_overnight: bool = False
    timezone: str = "Asia/Kolkata"
    is_default: bool = False


class ScheduleAssignIn(BaseModel):
    employee_id: int
    schedule_id: int
    effective_from: str
    effective_to: str | None = None
    is_temporary: bool = False
    reason: str = ""


class HolidayIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    holiday_date: str
    is_public: bool = True
    department_id: int | None = None
    description: str = ""


class LeaveIn(BaseModel):
    leave_type: str = "Casual"
    start_date: str
    end_date: str
    reason: str = Field(min_length=3, max_length=500)


class LeaveReviewIn(BaseModel):
    approved: bool
    remarks: str = ""


def _sched_dict(s: WorkSchedule) -> dict:
    return {
        "id": s.id,
        "name": s.name,
        "department_id": s.department_id,
        "working_days": s.working_days,
        "start_time": s.start_time,
        "end_time": s.end_time,
        "break_allowance_minutes": s.break_allowance_minutes,
        "expected_net_minutes": s.expected_net_minutes,
        "grace_period_minutes": s.grace_period_minutes,
        "is_flexible": s.is_flexible,
        "is_overnight": s.is_overnight,
        "timezone": s.timezone,
        "is_default": s.is_default,
    }


@router.get("/schedules")
def list_schedules(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    return [_sched_dict(s) for s in db.scalars(select(WorkSchedule).order_by(WorkSchedule.id))]


@router.post("/schedules", status_code=201)
def create_schedule(
    payload: ScheduleIn,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    if db.scalar(select(WorkSchedule).where(WorkSchedule.name == payload.name)):
        raise HTTPException(status_code=409, detail="Schedule name already exists")
    if payload.is_default:
        for existing in db.scalars(select(WorkSchedule).where(WorkSchedule.is_default == True)):  # noqa: E712
            existing.is_default = False
    sched = WorkSchedule(**payload.model_dump(), created_at=now_iso())
    db.add(sched)
    db.flush()
    record_audit(db, actor_id=user.id, action="schedule_created", entity_type="work_schedule", entity_id=str(sched.id))
    db.commit()
    return _sched_dict(sched)


@router.post("/schedules/assign", status_code=201)
def assign_schedule(
    payload: ScheduleAssignIn,
    user: Employee = Depends(require_roles("ADMIN", "MANAGER")),
    db: Session = Depends(get_db),
):
    assert_employee_in_scope(db, user, payload.employee_id)
    emp = db.get(Employee, payload.employee_id)
    sched = db.get(WorkSchedule, payload.schedule_id)
    if not emp or not sched:
        raise HTTPException(status_code=404, detail="Employee or schedule not found")
    emp.work_schedule_id = sched.id
    emp.timezone = sched.timezone
    assign = ScheduleAssignment(**payload.model_dump(), created_at=now_iso())
    db.add(assign)
    record_audit(db, actor_id=user.id, action="schedule_assigned", entity_type="employee", entity_id=str(emp.id), details={"schedule_id": sched.id})
    db.commit()
    return {"status": "assigned", "employee_id": emp.id, "schedule_id": sched.id}


@router.get("/holidays")
def list_holidays(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        {
            "id": h.id,
            "name": h.name,
            "holiday_date": h.holiday_date,
            "is_public": h.is_public,
            "department_id": h.department_id,
            "description": h.description,
        }
        for h in db.scalars(select(Holiday).order_by(Holiday.holiday_date))
    ]


@router.post("/holidays", status_code=201)
def create_holiday(
    payload: HolidayIn,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    h = Holiday(**payload.model_dump())
    db.add(h)
    db.flush()
    record_audit(db, actor_id=user.id, action="holiday_created", entity_type="holiday", entity_id=str(h.id))
    db.commit()
    return {"id": h.id, "name": h.name, "holiday_date": h.holiday_date, "is_public": h.is_public}


@router.get("/leaves")
def list_leaves(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = visible_employee_ids(db, user)
    rows = db.scalars(select(LeaveRequest).where(LeaveRequest.employee_id.in_(ids)).order_by(LeaveRequest.id.desc()))
    return [
        {
            "id": lr.id,
            "employee_id": lr.employee_id,
            "leave_type": lr.leave_type,
            "start_date": lr.start_date,
            "end_date": lr.end_date,
            "reason": lr.reason,
            "status": lr.status,
            "reviewed_by": lr.reviewed_by,
            "remarks": lr.remarks,
            "created_at": lr.created_at,
        }
        for lr in rows
    ]


@router.post("/leaves", status_code=201)
def create_leave(payload: LeaveIn, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    lr = LeaveRequest(employee_id=user.id, **payload.model_dump(), status="PENDING", created_at=now_iso())
    db.add(lr)
    db.flush()
    record_audit(db, actor_id=user.id, action="leave_requested", entity_type="leave_request", entity_id=str(lr.id))
    db.commit()
    return {"id": lr.id, "status": lr.status}


@router.post("/leaves/{leave_id}/review")
def review_leave(
    leave_id: int,
    payload: LeaveReviewIn,
    user: Employee = Depends(require_roles("MANAGER", "ADMIN")),
    db: Session = Depends(get_db),
):
    lr = db.get(LeaveRequest, leave_id)
    if not lr:
        raise HTTPException(status_code=404, detail="Leave request not found")
    assert_employee_in_scope(db, user, lr.employee_id)
    if lr.employee_id == user.id:
        raise HTTPException(status_code=403, detail="Cannot self-approve leave request")
    lr.status = "APPROVED" if payload.approved else "REJECTED"
    lr.reviewed_by = user.id
    lr.reviewed_at = now_iso()
    lr.remarks = payload.remarks
    record_audit(db, actor_id=user.id, action="leave_reviewed", entity_type="leave_request", entity_id=str(lr.id), details={"status": lr.status})
    db.commit()
    return {"id": lr.id, "status": lr.status}
