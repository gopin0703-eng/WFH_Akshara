"""Employee correction, evidence, and approval workflow endpoints."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...models.entities import (
    ApprovalDecision,
    ApprovalRequest,
    DailyReport,
    DemoRecord,
    Employee,
    Notification,
)
from ...productivity.engine import CATEGORIES, calculate_employee_day
from ...scheduler.jobs import generate_individual_report
from ...security.audit import record_audit
from ...security.rbac import assert_employee_in_scope, get_current_user, require_roles, visible_employee_ids

router = APIRouter(tags=["Approvals & Evidence"])

REQUEST_TYPES = {
    "Attendance correction",
    "Productive-time correction",
    "Missing work evidence",
    "Technical interruption",
    "Task completion review",
    "Break correction",
    "Schedule exception",
    "Leave request",
}


class ApprovalRequestIn(BaseModel):
    request_type: str
    target_date: str
    target_id: int | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    requested_category: str = "verified"
    explanation: str = Field(min_length=3, max_length=600)


class ApprovalDecisionIn(BaseModel):
    approved: bool
    remarks: str = Field(min_length=1, max_length=500)


class LegacyEvidenceIn(BaseModel):
    start: datetime
    end: datetime
    category: str
    description: str = Field(min_length=1, max_length=300)
    application: str = ""
    interactions: int = Field(default=0, ge=0, le=100000)


class LegacyReviewIn(BaseModel):
    approved: bool
    remarks: str = Field(min_length=1, max_length=500)
    quality: int = Field(default=0, ge=0, le=100)


def _serialize_request(db: Session, r: ApprovalRequest) -> dict:
    decisions = list(db.scalars(select(ApprovalDecision).where(ApprovalDecision.request_id == r.id).order_by(ApprovalDecision.id.desc())))
    emp = db.get(Employee, r.employee_id)
    return {
        "id": r.id,
        "employee_id": r.employee_id,
        "employee_name": emp.name if emp else "",
        "request_type": r.request_type,
        "target_date": r.target_date,
        "target_id": r.target_id,
        "start_time": r.start_time,
        "end_time": r.end_time,
        "requested_category": r.requested_category,
        "explanation": r.explanation,
        "status": r.status,
        "created_at": r.created_at,
        "decisions": [
            {"reviewer_id": d.reviewer_id, "decision": d.decision, "remarks": d.remarks, "created_at": d.created_at}
            for d in decisions
        ],
    }


@router.get("/approvals")
def list_approvals(
    status: str | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ids = visible_employee_ids(db, user)
    q = select(ApprovalRequest).where(ApprovalRequest.employee_id.in_(ids))
    if status:
        q = q.where(ApprovalRequest.status == status)
    rows = db.scalars(q.order_by(ApprovalRequest.id.desc()).limit(200))
    return [_serialize_request(db, r) for r in rows]


@router.post("/approvals", status_code=201)
def submit_approval_request(
    payload: ApprovalRequestIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.request_type not in REQUEST_TYPES:
        raise HTTPException(status_code=422, detail="Invalid request type")
    if payload.requested_category not in CATEGORIES[:-1]:
        raise HTTPException(status_code=422, detail="Invalid category")
    if payload.start_time and payload.end_time and payload.start_time >= payload.end_time:
        raise HTTPException(status_code=422, detail="start_time must be before end_time")

    ts = now_iso()
    s_iso = payload.start_time.astimezone(timezone.utc).isoformat() if payload.start_time else None
    e_iso = payload.end_time.astimezone(timezone.utc).isoformat() if payload.end_time else None

    req = ApprovalRequest(
        employee_id=user.id,
        request_type=payload.request_type,
        target_date=payload.target_date,
        target_id=payload.target_id,
        start_time=s_iso,
        end_time=e_iso,
        requested_category=payload.requested_category,
        explanation=payload.explanation,
        status="PENDING",
        created_at=ts,
        updated_at=ts,
    )
    db.add(req)
    db.flush()
    if user.manager_id:
        db.add(
            Notification(
                employee_id=user.manager_id,
                title="New Approval Request",
                message=f"{user.name} submitted a {payload.request_type} request for {payload.target_date}.",
                category="approval",
                link_path="/approvals",
                created_at=ts,
            )
        )
    record_audit(db, actor_id=user.id, action="approval_requested", entity_type="approval_request", entity_id=str(req.id))
    db.commit()
    return _serialize_request(db, req)


@router.post("/approvals/{request_id}/decision")
def decide_approval(
    request_id: int,
    payload: ApprovalDecisionIn,
    user: Employee = Depends(require_roles("MANAGER", "ADMIN")),
    db: Session = Depends(get_db),
):
    req = db.get(ApprovalRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Approval request not found")
    assert_employee_in_scope(db, user, req.employee_id)
    if req.employee_id == user.id:
        raise HTTPException(status_code=403, detail="Self-approval is prohibited by policy")
    if req.status != "PENDING":
        raise HTTPException(status_code=409, detail="Request already processed")

    ts = now_iso()
    decision_str = "APPROVED" if payload.approved else "REJECTED"
    req.status = decision_str
    req.updated_at = ts

    db.add(
        ApprovalDecision(
            request_id=req.id,
            reviewer_id=user.id,
            decision=decision_str,
            remarks=payload.remarks,
            created_at=ts,
        )
    )

    emp = db.get(Employee, req.employee_id)
    if payload.approved and emp:
        calculate_employee_day(db, emp, req.target_date, persist=True)
        existing_report = db.scalar(
            select(DailyReport).where(
                DailyReport.employee_id == emp.id,
                DailyReport.report_date == req.target_date,
                DailyReport.report_type == "INDIVIDUAL_PDF",
            )
        )
        if existing_report:
            generate_individual_report(
                db,
                emp,
                req.target_date,
                trigger_source="approval_recalculation",
                actor_id=user.id,
                force_regenerate=True,
            )

    db.add(
        Notification(
            employee_id=req.employee_id,
            title=f"Request {decision_str.title()}",
            message=f"Your {req.request_type} for {req.target_date} was {decision_str.lower()}: {payload.remarks}",
            category="approval",
            link_path="/approvals",
            created_at=ts,
        )
    )
    record_audit(
        db,
        actor_id=user.id,
        action="approval_decided",
        entity_type="approval_request",
        entity_id=str(req.id),
        details={"decision": decision_str, "remarks": payload.remarks},
    )
    db.commit()
    return _serialize_request(db, req)


# Legacy sandbox compatibility endpoints
@router.get("/records")
def legacy_records(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = visible_employee_ids(db, user)
    rows = db.scalars(select(DemoRecord).where(DemoRecord.employee_id.in_(ids)).order_by(DemoRecord.id.desc()))
    return [dict(id=r.id, employee_id=r.employee_id, kind=r.kind, created=r.created, **json.loads(r.payload)) for r in rows]


@router.post("/evidence")
def legacy_evidence(payload: LegacyEvidenceIn, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ("EMPLOYEE", "MANAGER"):
        raise HTTPException(status_code=403, detail="Employee only")
    if payload.category not in CATEGORIES[:-1] or payload.start.tzinfo is None or payload.end.tzinfo is None or not payload.start < payload.end <= datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="Invalid interval")
    d = payload.model_dump(mode="json")
    d.update(start=payload.start.astimezone(timezone.utc).isoformat(), end=payload.end.astimezone(timezone.utc).isoformat(), approval="pending", simulated=True)
    r = DemoRecord(employee_id=user.id, kind="evidence", payload=json.dumps(d), created=now_iso())
    db.add(r)
    db.commit()
    return dict(id=r.id, employee_id=r.employee_id, kind=r.kind, created=r.created, **d)


@router.post("/review/{rid}")
def legacy_review(
    rid: int,
    payload: LegacyReviewIn,
    user: Employee = Depends(require_roles("MANAGER", "ADMIN")),
    db: Session = Depends(get_db),
):
    from ...models.entities import Task, TaskReview

    r = db.get(DemoRecord, rid)
    if not r or r.kind not in ("task", "evidence"):
        t = db.get(Task, rid)
        if not t:
            raise HTTPException(status_code=404, detail="Not found")
        assert_employee_in_scope(db, user, t.employee_id)
        if t.employee_id == user.id:
            raise HTTPException(status_code=403, detail="No self approval")
        ts = now_iso()
        decision = "APPROVED" if payload.approved else "REWORK_REQUIRED"
        db.add(TaskReview(task_id=t.id, reviewer_id=user.id, decision=decision, quality_rating=payload.quality, remarks=payload.remarks, created_at=ts))
        t.quality_rating = payload.quality
        t.status = "COMPLETED" if payload.approved else "REWORK_REQUIRED"
        if payload.approved:
            t.progress = 100
            t.completed_at = ts
        t.updated_at = ts
        db.commit()
        return {"id": t.id, "status": t.status, "quality": t.quality_rating, "approval": "approved" if payload.approved else "rework"}
    assert_employee_in_scope(db, user, r.employee_id)
    if r.employee_id == user.id:
        raise HTTPException(status_code=403, detail="No self approval")
    d = json.loads(r.payload)
    d.update(approval="approved" if payload.approved else "rework", remarks=payload.remarks, quality=payload.quality, reviewed_by=user.id)
    r.payload = json.dumps(d)
    record_audit(db, actor_id=user.id, action="legacy_review", entity_type="demo_record", entity_id=str(rid))
    db.commit()
    return dict(id=r.id, employee_id=r.employee_id, kind=r.kind, created=r.created, **d)
