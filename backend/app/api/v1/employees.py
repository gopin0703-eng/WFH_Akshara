"""Employee directory, CRUD, departments, and roles endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...core.security import hash_password
from ...models.entities import Department, Employee, Role, WorkSchedule
from ...security.audit import record_audit
from ...security.rbac import get_current_user, require_roles, visible_employees
from .auth import serialize_employee
from .admin import auto_sync_workbook_employees_if_due

router = APIRouter(tags=["Employees & Organization"])


class CreateEmployeeRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=12, max_length=128)
    department: str = Field(min_length=1, max_length=100)
    designation: str = Field(default="Associate", max_length=100)
    role: str = "EMPLOYEE"
    manager_id: int | None = None
    joining_date: str | None = None
    work_schedule_id: int | None = None
    timezone: str = "Asia/Kolkata"
    employee_code: str | None = None


class UpdateEmployeeRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    department: str | None = Field(default=None, min_length=1, max_length=100)
    designation: str | None = None
    role: str | None = None
    manager_id: int | None = None
    active: bool | None = None
    work_schedule_id: int | None = None
    timezone: str | None = None


class CreateDepartmentRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    code: str = Field(min_length=2, max_length=30)
    description: str = ""
    head_employee_id: int | None = None


@router.get("/employees")
def list_employees(
    search: str | None = None,
    department: str | None = None,
    role: str | None = None,
    active: bool | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role in ("ADMIN", "MANAGEMENT", "MANAGER"):
        auto_sync_workbook_employees_if_due(db, actor_id=user.id)
    rows = visible_employees(db, user)
    if search:
        s = search.lower()
        rows = [e for e in rows if s in e.name.lower() or s in e.email.lower() or (e.employee_code and s in e.employee_code.lower())]
    if department:
        rows = [e for e in rows if e.department.lower() == department.lower()]
    if role:
        rows = [e for e in rows if e.role == role]
    if active is not None:
        rows = [e for e in rows if e.active == active]
    return [serialize_employee(e) for e in rows[skip : skip + limit]]


@router.post("/employees", status_code=201)
def create_employee(
    payload: CreateEmployeeRequest,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    if payload.role not in ("EMPLOYEE", "MANAGER", "MANAGEMENT", "ADMIN"):
        raise HTTPException(status_code=422, detail="Invalid role")
    if payload.manager_id:
        mgr = db.get(Employee, payload.manager_id)
        if not mgr or mgr.role not in ("MANAGER", "ADMIN"):
            raise HTTPException(status_code=422, detail="Invalid reporting manager")
    if db.scalar(select(Employee).where(Employee.email == payload.email.lower())):
        raise HTTPException(status_code=409, detail="Email already exists")

    dept = db.scalar(select(Department).where(Department.name == payload.department))
    sched_id = payload.work_schedule_id
    if not sched_id:
        default_sched = db.scalar(select(WorkSchedule).where(WorkSchedule.is_default == True))  # noqa: E712
        sched_id = default_sched.id if default_sched else None

    ts = now_iso()
    emp = Employee(
        name=payload.name,
        email=payload.email.lower(),
        password=hash_password(payload.password),
        role=payload.role,
        department=payload.department,
        department_id=dept.id if dept else None,
        designation=payload.designation,
        manager_id=payload.manager_id,
        joining_date=payload.joining_date or ts[:10],
        active=True,
        work_schedule_id=sched_id,
        timezone=payload.timezone,
        created_at=ts,
        updated_at=ts,
    )
    db.add(emp)
    db.flush()
    emp.employee_code = payload.employee_code or f"AK-{emp.id:04d}"
    record_audit(db, actor_id=user.id, action="employee_created", entity_type="employee", entity_id=str(emp.id), details={"email": emp.email, "role": emp.role})
    db.commit()
    return serialize_employee(emp)


@router.patch("/employees/{employee_id}")
def update_employee(
    employee_id: int,
    payload: UpdateEmployeeRequest,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    target = db.get(Employee, employee_id)
    if not target:
        raise HTTPException(status_code=404, detail="Employee not found")
    if employee_id == user.id and payload.active is False:
        raise HTTPException(status_code=403, detail="Cannot deactivate your own admin account")

    if payload.name is not None:
        target.name = payload.name
    if payload.department is not None:
        target.department = payload.department
        dept = db.scalar(select(Department).where(Department.name == payload.department))
        target.department_id = dept.id if dept else target.department_id
    if payload.designation is not None:
        target.designation = payload.designation
    if payload.role is not None:
        if payload.role not in ("EMPLOYEE", "MANAGER", "MANAGEMENT", "ADMIN"):
            raise HTTPException(status_code=422, detail="Invalid role")
        target.role = payload.role
    if payload.manager_id is not None:
        mgr = db.get(Employee, payload.manager_id)
        if not mgr or mgr.role not in ("MANAGER", "ADMIN"):
            raise HTTPException(status_code=422, detail="Invalid reporting manager")
        target.manager_id = payload.manager_id
    if payload.active is not None:
        target.active = payload.active
    if payload.work_schedule_id is not None:
        target.work_schedule_id = payload.work_schedule_id
    if payload.timezone is not None:
        target.timezone = payload.timezone

    target.updated_at = now_iso()
    record_audit(db, actor_id=user.id, action="employee_updated", entity_type="employee", entity_id=str(target.id), details=payload.model_dump(exclude_none=True))
    db.commit()
    return serialize_employee(target)


@router.get("/departments")
def list_departments(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    depts = list(db.scalars(select(Department).order_by(Department.name)))
    return [
        {
            "id": d.id,
            "name": d.name,
            "code": d.code,
            "description": d.description,
            "head_employee_id": d.head_employee_id,
            "created_at": d.created_at,
        }
        for d in depts
    ]


@router.post("/departments", status_code=201)
def create_department(
    payload: CreateDepartmentRequest,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    if db.scalar(select(Department).where((Department.name == payload.name) | (Department.code == payload.code))):
        raise HTTPException(status_code=409, detail="Department name or code already exists")
    dept = Department(**payload.model_dump(), created_at=now_iso())
    db.add(dept)
    db.flush()
    record_audit(db, actor_id=user.id, action="department_created", entity_type="department", entity_id=str(dept.id))
    db.commit()
    return {"id": dept.id, "name": dept.name, "code": dept.code, "description": dept.description, "head_employee_id": dept.head_employee_id}


@router.get("/roles")
def list_roles(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    roles = list(db.scalars(select(Role).order_by(Role.id)))
    return [{"id": r.id, "name": r.name, "description": r.description} for r in roles]
