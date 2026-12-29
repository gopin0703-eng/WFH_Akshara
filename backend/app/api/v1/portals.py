"""Simulated business portals and normalized business-event endpoints."""
from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...integrations.portals import PORTAL_ADAPTERS, ConfigurableExternalPortalAdapter, get_portal_adapter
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
        {
            "name": name,
            "simulated": adapter.is_simulated,
            "mode": adapter.mode if isinstance(adapter, ConfigurableExternalPortalAdapter) else "simulated",
            "env_prefix": adapter.env_prefix if isinstance(adapter, ConfigurableExternalPortalAdapter) else None,
            "actions": getattr(adapter, "allowed_actions", []),
        }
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
    if portal_name == "Sale Point" and user.role in ("MANAGER", "MANAGEMENT", "ADMIN"):
        q = q.where(BusinessPortalRecord.portal_name.in_(["Sale Point", "Workbook"]))
    elif portal_name:
        q = q.where(BusinessPortalRecord.portal_name == portal_name)
    if user.role == "EMPLOYEE":
        # Client details in Workbook and external synced portals are restricted to Manager, Management, and Admin
        q = q.where(BusinessPortalRecord.portal_name != "Workbook")
    rows = db.scalars(q.order_by(BusinessPortalRecord.id.desc()).limit(200))
    return [
        {
            "id": r.id,
            "employee_id": r.employee_id,
            "portal_name": "Sale Point" if (portal_name == "Sale Point" and r.portal_name == "Workbook") else r.portal_name,
            "source_portal": r.portal_name,
            "record_type": r.record_type,
            "record_code": r.record_code,
            "title": r.title,
            "status": r.status,
            "customer_or_candidate": "" if user.role == "EMPLOYEE" else r.customer_or_candidate,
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
    sync_info = {"mode": "simulated", "forwarded": False}
    if isinstance(adapter, ConfigurableExternalPortalAdapter):
        sync_info = adapter.push_record({**payload.model_dump(), "employee_email": user.email, "external_id": ext_id})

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
        "simulated": sync_info.get("mode") != "live",
        "sync_mode": sync_info.get("mode"),
    }


@router.post("/portals/{portal_name}/sync")
def sync_external_portal(
    portal_name: str,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Pull and ingest records from the configured external API (Manager, Management, and Admin only)."""
    if user.role not in ("MANAGER", "MANAGEMENT", "ADMIN"):
        raise HTTPException(status_code=403, detail="External portal client sync is restricted to Manager, Management, and Admin roles")
    adapter = get_portal_adapter(portal_name)
    if not isinstance(adapter, ConfigurableExternalPortalAdapter):
        raise HTTPException(status_code=422, detail=f"{portal_name} does not have an external API adapter")

    pulled = adapter.pull_records(user.email)
    ingested = 0
    for item in pulled:
        ext_id = str(item.get("external_id") or item.get("reference") or uuid.uuid4())
        adapter.ingest(db=db, employee_id=user.id, external_id=ext_id, payload=item)
        ingested += 1
    db.commit()
    return {"portal": portal_name, "mode": adapter.mode, "synced_count": ingested}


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
