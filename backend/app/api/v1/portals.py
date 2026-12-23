"""Simulated business portals and normalized business-event endpoints."""
from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...integrations.portals import PORTAL_ADAPTERS, get_portal_adapter
from ...models.entities import BusinessEvent, BusinessPortalRecord, Employee
from ...security.rbac import get_current_user, visible_employee_ids

router = APIRouter(tags=["Business Portals & Integrations"])


class PortalRecordIn(BaseModel):
    action: str = Field(min_length=1, max_length=100)
    reference: str = Field(min_length=1, max_length=100)
    title: str = ""
    customer_or_candidate: str = ""
    amount: float = 0.0
    duration_minutes: int = Field(default=0, ge=0, le=480)
    outcome: str = "completed"
    status: str = "COMPLETED"
    external_id: str | None = None


class MockEventIn(BaseModel):
    source: str
    external_id: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=250)


class LegacyPortalIn(BaseModel):
    source: str
    action: str = Field(min_length=1, max_length=100)
    reference: str = Field(min_length=1, max_length=100)
    outcome: str = ""
    duration_minutes: int = Field(default=0, ge=0, le=480)


@router.get("/portals/catalog")
def portal_catalog(user: Employee = Depends(get_current_user)):
    return [
        {"name": name, "simulated": adapter.is_simulated, "actions": getattr(adapter, "allowed_actions", [])}
        for name, adapter in PORTAL_ADAPTERS.items()
    ]


@router.get("/portals/records")
def list_portal_records(
    portal_name: str | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ids = visible_employee_ids(db, user)
    q = select(BusinessPortalRecord).where(BusinessPortalRecord.employee_id.in_(ids))
    if portal_name:
        q = q.where(BusinessPortalRecord.portal_name == portal_name)
    rows = db.scalars(q.order_by(BusinessPortalRecord.id.desc()).limit(200))
    return [
        {
            "id": r.id,
            "employee_id": r.employee_id,
            "portal_name": r.portal_name,
            "record_type": r.record_type,
            "record_code": r.record_code,
            "title": r.title,
            "status": r.status,
            "customer_or_candidate": r.customer_or_candidate,
            "amount": r.amount,
            "duration_minutes": r.duration_minutes,
            "created_at": r.created_at,
            "simulated": True,
        }
        for r in rows
    ]


@router.post("/portals/{portal_name}/records", status_code=201)
def create_portal_record(
    portal_name: str,
    payload: PortalRecordIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ("EMPLOYEE", "MANAGER"):
        raise HTTPException(status_code=403, detail="Only employees and managers record portal transactions")
    adapter = get_portal_adapter(portal_name)
    ext_id = payload.external_id or f"{portal_name.lower().replace(' ', '-')}-{uuid.uuid4()}"
    rec, ev = adapter.ingest(
        db=db,
        employee_id=user.id,
        external_id=ext_id,
        payload={
            **payload.model_dump(),
            "description": payload.title or f"{portal_name} {payload.action}: {payload.reference}",
        },
    )
    db.commit()
    return {
        "id": rec.id,
        "event_id": ev.id,
        "portal_name": rec.portal_name,
        "record_code": rec.record_code,
        "status": rec.status,
        "simulated": True,
    }


@router.get("/business-events")
def list_business_events(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = visible_employee_ids(db, user)
    rows = db.scalars(select(BusinessEvent).where(BusinessEvent.employee_id.in_(ids)).order_by(BusinessEvent.id.desc()).limit(200))
    return [
        {
            "id": ev.id,
            "employee_id": ev.employee_id,
            "source": ev.source,
            "external_id": ev.external_id,
            "event_type": ev.event_type,
            "business_record_id": ev.business_record_id,
            "description": ev.description,
            "outcome": ev.outcome,
            "verification_status": ev.verification_status,
            "occurred": ev.occurred,
        }
        for ev in rows
    ]


@router.post("/mock-events", status_code=201)
def create_mock_event(payload: MockEventIn, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ("EMPLOYEE", "MANAGER"):
        raise HTTPException(status_code=403, detail="Not permitted")
    if payload.source not in PORTAL_ADAPTERS:
        raise HTTPException(status_code=422, detail="Unknown mock source")
    if db.scalar(select(BusinessEvent).where(BusinessEvent.source == payload.source, BusinessEvent.external_id == payload.external_id)):
        raise HTTPException(status_code=409, detail="Duplicate event")
    adapter = get_portal_adapter(payload.source)
    adapter.ingest(db, user.id, payload.external_id, {"action": "", "reference": payload.external_id, "description": payload.description})
    db.commit()
    return {"status": "simulated event stored"}


@router.get("/mock-events")
def list_mock_events(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    return list_business_events(user, db)


@router.post("/portal", status_code=201)
def legacy_portal(payload: LegacyPortalIn, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ("EMPLOYEE", "MANAGER"):
        raise HTTPException(status_code=403, detail="Employee only")
    adapter = get_portal_adapter(payload.source)
    ext_id = f"legacy-{uuid.uuid4()}"
    rec, _ = adapter.ingest(
        db,
        user.id,
        ext_id,
        {
            "action": "",
            "record_type": payload.action,
            "reference": payload.reference,
            "outcome": payload.outcome or "completed",
            "duration_minutes": payload.duration_minutes,
            "description": f"{payload.source} {payload.action}: {payload.reference}",
        },
    )
    db.commit()
    return {"id": rec.id, "source": rec.portal_name, "reference": rec.record_code, "simulated": True}
