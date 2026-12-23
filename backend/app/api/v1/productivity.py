"""Productivity summaries, intervals, role-specific scoring policies, and analytics."""
from __future__ import annotations

from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso, now_utc
from ...models.entities import Employee, ProductivityInterval, ScoringPolicy
from ...productivity.analytics import generate_optional_llm_summary
from ...productivity.engine import calculate_employee_day
from ...security.audit import record_audit
from ...security.rbac import assert_employee_in_scope, get_current_user, require_roles, visible_employees

router = APIRouter(tags=["Productivity & Analytics"])


class ScoringPolicyIn(BaseModel):
    role_category: str = Field(min_length=2, max_length=60)
    task_weight: float = Field(ge=0, le=100)
    quality_weight: float = Field(ge=0, le=100)
    erp_crm_weight: float = Field(ge=0, le=100)
    client_weight: float = Field(ge=0, le=100)
    compliance_weight: float = Field(ge=0, le=100)
    activity_weight: float = Field(ge=0, le=100)


@router.get("/productivity/policies")
def list_policies(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ScoringPolicy).order_by(ScoringPolicy.role_category))
    return [
        {
            "id": p.id,
            "role_category": p.role_category,
            "task_weight": p.task_weight,
            "quality_weight": p.quality_weight,
            "erp_crm_weight": p.erp_crm_weight,
            "client_weight": p.client_weight,
            "compliance_weight": p.compliance_weight,
            "activity_weight": p.activity_weight,
            "is_active": p.is_active,
        }
        for p in rows
    ]


@router.post("/productivity/policies")
def upsert_policy(
    payload: ScoringPolicyIn,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    total = (
        payload.task_weight
        + payload.quality_weight
        + payload.erp_crm_weight
        + payload.client_weight
        + payload.compliance_weight
        + payload.activity_weight
    )
    if abs(total - 100.0) > 0.01:
        raise HTTPException(status_code=422, detail=f"Scoring weights must sum to 100% (got {total}%)")

    pol = db.scalar(select(ScoringPolicy).where(ScoringPolicy.role_category == payload.role_category))
    ts = now_iso()
    if pol:
        for k, v in payload.model_dump().items():
            setattr(pol, k, v)
        pol.updated_by = user.id
        pol.updated_at = ts
    else:
        pol = ScoringPolicy(**payload.model_dump(), is_active=True, updated_by=user.id, updated_at=ts)
        db.add(pol)
    record_audit(db, actor_id=user.id, action="scoring_policy_updated", entity_type="scoring_policy", entity_id=payload.role_category)
    db.commit()
    return {"status": "saved", "role_category": pol.role_category}


@router.get("/productivity/intervals")
def get_intervals(
    employee_id: int | None = None,
    day: date | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target_id = employee_id or user.id
    assert_employee_in_scope(db, user, target_id)
    target_day = str(day or now_utc().date())
    rows = list(
        db.scalars(
            select(ProductivityInterval)
            .where(
                ProductivityInterval.employee_id == target_id,
                ProductivityInterval.work_date == target_day,
            )
            .order_by(ProductivityInterval.start_time)
        )
    )
    if not rows:
        emp = db.get(Employee, target_id)
        if emp:
            res = calculate_employee_day(db, emp, target_day, persist=False)
            return res["intervals"]
    return [
        {
            "start_time": r.start_time,
            "end_time": r.end_time,
            "category": r.category,
            "duration_seconds": r.duration_seconds,
            "explanation": r.explanation,
        }
        for r in rows
    ]


@router.get("/analytics")
def analytics(
    day: date | None = None,
    department: str | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target_day = str(day or now_utc().date())
    people = [p for p in visible_employees(db, user) if p.role in ("EMPLOYEE", "MANAGER")]
    if department:
        people = [p for p in people if p.department.lower() == department.lower()]
    return [calculate_employee_day(db, p, target_day, persist=False) for p in people]


@router.post("/analytics/ai-summary")
def ai_summary(
    employee_id: int | None = None,
    day: date | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target_id = employee_id or user.id
    assert_employee_in_scope(db, user, target_id)
    emp = db.get(Employee, target_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    target_day = str(day or now_utc().date())
    metrics = calculate_employee_day(db, emp, target_day, persist=False)
    return generate_optional_llm_summary(metrics)
